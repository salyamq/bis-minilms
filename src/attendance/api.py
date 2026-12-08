import json
from functools import wraps

from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404
from django.utils.translation import gettext as _
from django.views.csrf import csrf_failure as default_csrf_failure

from .academics import EXAM_FIELDS, grading_limits, lesson_limit, room_availability, scheduled_lessons
from .forms import RoomAvailabilityForm
from .models import AttendanceRecord, Enrollment, Grade, Lesson
from .workspace import account


def error(message, status):
    return JsonResponse({"error": message}, status=status)


def csrf_failure(request, reason=""):
    if request.path_info.startswith("/api/"):
        return error(_("CSRF verification failed."), 403)
    return default_csrf_failure(request, reason=reason)


def endpoint(method):
    def decorate(view):
        @wraps(view)
        def dispatch(request, *args, **kwargs):
            if request.method != method:
                response = error(_("Method not allowed."), 405)
                response["Allow"] = method
                return response
            if not request.user.is_authenticated:
                return error(_("Sign in to use the API."), 401)
            try:
                person, role = account(request.user)
                return view(request, person, role, *args, **kwargs)
            except PermissionDenied:
                return error(_("Access denied"), 403)
            except Http404:
                return error(_("Resource not found."), 404)
        return dispatch
    return decorate


@endpoint("GET")
def schedule(request, person, role):
    entries = scheduled_lessons(person, role)
    return JsonResponse({"results": [{
        "lesson_id": entry.lesson_id, "course_id": entry.lesson.course_id,
        "course": entry.lesson.course.course_title, "topic": entry.lesson.topic, "room": entry.lesson.room,
        "date": entry.lesson.lesson_date, "starts_at": entry.starts_at, "ends_at": entry.ends_at,
    } for entry in entries], "time_zone": "Asia/Almaty"})


@endpoint("GET")
def rooms(request, person, role):
    form = RoomAvailabilityForm(request.GET)
    if not form.is_valid():
        return error(_("Enter a valid date and time."), 400)
    day, at = form.cleaned_data["date"], form.cleaned_data["time"]
    return JsonResponse({"date": day, "time": at.isoformat(), "time_zone": "Asia/Almaty",
                         "results": room_availability(day, at)})


def lesson_records(person, role, model, field):
    filters = {"lesson__course__teacher": person} if role == "teacher" else {"enrollment__student": person}
    return list(model.objects.filter(**filters).order_by("lesson_id", "enrollment_id").values(
        "lesson_id", "enrollment_id", field,
    ))


@endpoint("GET")
def grades(request, person, role):
    return JsonResponse({"results": lesson_records(person, role, Grade, "score")})


@endpoint("GET")
def attendance(request, person, role):
    return JsonResponse({"results": lesson_records(person, role, AttendanceRecord, "status")})


def update_record(request, person, role, lesson_id, enrollment_id, model, field):
    if role != "teacher":
        raise PermissionDenied
    if request.content_type != "application/json":
        return error(_("Send a JSON request."), 415)
    try:
        payload = json.loads(request.body)
    except (ValueError, RecursionError):
        return error(_("Invalid JSON."), 400)
    if not isinstance(payload, dict) or set(payload) != {field}:
        return error(_("Send only the %(field)s field.") % {"field": field}, 400)
    value = payload[field]
    if field == "score" and value is not None and (type(value) is not int or not 0 <= value <= 100):
        return error(_("Enter a whole number from 0 to 100, or null to clear the score."), 400)
    if field == "status" and value is not None and value not in AttendanceRecord.Status.values:
        return error(_("Invalid attendance status."), 400)
    with transaction.atomic():
        lesson = get_object_or_404(Lesson.objects.select_for_update(), pk=lesson_id, course__teacher=person)
        enrollment = get_object_or_404(
            Enrollment.objects.select_for_update(), pk=enrollment_id, course=lesson.course,
            enrollment_status=Enrollment.Status.ACTIVE,
        )
        if field == "score":
            limit = lesson_limit(lesson, grading_limits(lesson.course))
            if value is not None and value > limit:
                return error(_("Enter a whole number from 0 to %(max)s, or null to clear the score.") % {"max": limit}, 400)
            exam_field = EXAM_FIELDS.get(lesson.kind)
            if exam_field:
                # Midterm and endterm points are stored on the enrollment.
                setattr(enrollment, f"{exam_field}_score", value)
                enrollment.save(update_fields=[f"{exam_field}_score"])
                return JsonResponse({"lesson_id": lesson_id, "enrollment_id": enrollment_id, field: value})
        records = model.objects.filter(enrollment=enrollment, lesson=lesson)
        if value is None:
            records.delete()
        elif not records.filter(**{field: value}).exists():
            records.update_or_create(enrollment=enrollment, lesson=lesson, defaults={field: value})
    return JsonResponse({"lesson_id": lesson_id, "enrollment_id": enrollment_id, field: value})


@endpoint("PATCH")
def update_grade(request, person, role, lesson_id, enrollment_id):
    return update_record(request, person, role, lesson_id, enrollment_id, Grade, "score")


@endpoint("PATCH")
def update_attendance(request, person, role, lesson_id, enrollment_id):
    return update_record(request, person, role, lesson_id, enrollment_id, AttendanceRecord, "status")
