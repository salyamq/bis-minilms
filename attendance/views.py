from collections import Counter
from datetime import timedelta
from hashlib import sha256

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q
from django.http import Http404, HttpResponseBadRequest, HttpResponseNotAllowed
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.utils.translation import gettext as _
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from .academics import (MANUAL_GRADE_LABELS, absence_summary, attendance_totals, course_points, room_availability,
                        scheduled_lessons, student_transcript, weekly_timetable)
from .forms import (CheckInWindowForm, GradeRosterForm, GradingPlanForm, LessonForm, RoomAvailabilityForm,
                    SemesterGradeRosterForm)
from .models import AttendanceRecord, Course, Enrollment, Grade, Lesson, Student, Teacher, VideoLecture


def account(user):
    teacher = Teacher.objects.filter(user=user).first()
    if teacher:
        return teacher, "teacher"
    student = Student.objects.filter(user=user).first()
    if student:
        return student, "student"
    raise PermissionDenied(_("This account has no student or teacher profile."))


def statistics(statuses):
    counts = Counter(statuses)
    return {
        "total": sum(counts.values()),
        "present": counts["Present"], "absent": counts["Absent"],
        "late": counts["Late"], "unmarked": counts[""],
    }


def workspace_context(person, role, section, course=None, lesson=None):
    titles = {
        "dashboard": _("Dashboard"), "attendance": _("Attendance"), "check_in": _("Check-in"),
        "grades": _("Grades"), "journal": _("Journal"), "schedule": _("Schedule"), "rooms": _("Room availability"),
        "transcript": _("Transcript"), "profile": _("Profile"),
        "videos": _("Video lessons"), "assignments": _("Assignments"),
        "resources": _("Course materials"), "settings": _("Settings"),
    }
    if role == "student":
        titles.update(attendance=_("My attendance"), journal=_("My journal"))
    courses = (Course.objects.filter(teacher=person) if role == "teacher" else
               Course.objects.filter(enrollments__student=person))
    navigation = []
    for name, icon in (
        ("dashboard", "panel"), ("videos", "book"), ("assignments", "check"), ("resources", "book"),
        ("schedule", "clock"), ("attendance", "grid"), ("check_in", "clock"),
        ("grades", "check"), ("journal", "book"), ("transcript", "book"), ("profile", "users"), ("settings", "panel"),
    ):
        if (name == "grades" and role != "teacher") or (name == "transcript" and role != "student"):
            continue
        route = {"attendance": "lesson_attendance", "check_in": "lesson_check_in", "grades": "lesson_grades"}.get(name)
        href = reverse(name)
        if lesson is not None and route is not None:
            href = reverse(route, args=[lesson.pk])
        elif course is not None and name in ("attendance", "check_in", "grades", "journal", "videos", "assignments", "resources"):
            href += f"?course={course.pk}"
        navigation.append({"name": name, "label": titles[name], "icon": icon, "href": href})
    return {
        "person": person, "role": role, "section": section, "page_title": titles[section], "navigation": navigation,
        "courses": courses, "course": course, "lesson": lesson,
        "lessons": course.lessons.all() if course is not None and role == "teacher" else [],
    }


def query_id(request, key):
    value = request.GET.get(key)
    if not value:
        return None
    try:
        result = int(value)
    except (ValueError, TypeError):
        raise Http404(_("Invalid selection."))
    if result < 1 or result > 2147483647:
        raise Http404(_("Invalid selection."))
    return result


def teacher_module(request, person, section):
    context = workspace_context(person, "teacher", section)
    course_id = query_id(request, "course")
    course = get_object_or_404(context["courses"], pk=course_id) if course_id else context["courses"].first()
    if course is not None:
        lesson_id = query_id(request, "lesson")
        lesson = get_object_or_404(course.lessons, pk=lesson_id) if lesson_id else course.lessons.first()
        if lesson is not None:
            return redirect({"check_in": "lesson_check_in", "grades": "lesson_grades"}[section], lesson_id=lesson.pk)
    context = workspace_context(person, "teacher", section, course)
    return render(request, f"{section}.html", context)


def student_context(request, person, section):
    enrollments = list(Enrollment.objects.filter(student=person).select_related("course__teacher"))
    course_id = query_id(request, "course")
    selected = None
    if course_id:
        selected = get_object_or_404(Course.objects.filter(enrollments__student=person), pk=course_id)
        enrollments = [e for e in enrollments if e.course_id == selected.pk]
    enrollment_by_course = {e.course_id: e for e in enrollments}
    marks = {(a.enrollment_id, a.lesson_id): a for a in AttendanceRecord.objects.filter(enrollment__in=enrollments)}
    rows = []
    windows = []
    for lesson in Lesson.objects.filter(course_id__in=enrollment_by_course).select_related("course"):
        enrollment = enrollment_by_course[lesson.course_id]
        mark = marks.get((enrollment.pk, lesson.pk))
        state = lesson.check_in_state
        row = {"lesson": lesson, "status": mark.status if mark else "", "label": mark.get_status_display() if mark else _("Unmarked")}
        rows.append(row)
        if enrollment.enrollment_status == Enrollment.Status.ACTIVE and state != "closed":
            windows.append({**row, "state": state, "can_check_in": not mark and state == "open"})
    context = workspace_context(person, "student", section, selected)
    context.update({
        "rows": rows, "windows": windows, "server_now": timezone.now(),
        "stats": statistics(row["status"] for row in rows),
    })
    return context


@require_GET
def welcome(request):
    if request.user.is_authenticated:
        return redirect("dashboard")
    return render(request, "welcome.html")


@login_required
@require_GET
def dashboard(request):
    person, role = account(request.user)
    context = workspace_context(person, role, "dashboard")
    now = timezone.localtime()
    upcoming = scheduled_lessons(person, role).filter(
        Q(lesson__lesson_date__gt=now.date()) | Q(lesson__lesson_date=now.date(), ends_at__gt=now.time()),
    )
    context["upcoming"] = upcoming[:4]
    from .models import AccountSettings, Assignment
    context['notifications'] = request.user.lms_notifications.filter(read_at=None)[:10]
    preferences = AccountSettings.objects.filter(user=request.user).first()
    if role == 'student' and (preferences is None or preferences.notify_deadlines):
        context['deadlines'] = Assignment.objects.filter(
            course__enrollments__student=person, course__enrollments__enrollment_status=Enrollment.Status.ACTIVE,
            due_at__gte=timezone.now(), due_at__lte=timezone.now() + timedelta(days=7),
        ).exclude(submissions__enrollment__student=person).select_related('course')[:10]
    if role == "student":
        enrollments = list(attendance_totals(Enrollment.objects.filter(student=person)
                           .exclude(enrollment_status=Enrollment.Status.WITHDRAWN)
                           .select_related("course__grading_plan")).order_by("course__course_code"))
        progress = course_points(enrollments)
        context["course_cards"] = [
            {"enrollment": enrollment, "points": progress.get(enrollment.pk),
             "absence": absence_summary(enrollment.absent, enrollment.marked)}
            for enrollment in enrollments
        ]
    return render(request, "dashboard.html", context)


@login_required
@require_GET
def schedule(request):
    person, role = account(request.user)
    context = workspace_context(person, role, "schedule")
    today = timezone.localdate()
    try:
        selected_date = parse_date(request.GET["week"]) if "week" in request.GET else today
    except ValueError:
        selected_date = None
    # Leave room for navigation at both ends of Python's supported date range.
    if selected_date is None or not 2 <= selected_date.year <= 9998:
        raise Http404(_("Invalid date."))
    week_start = selected_date - timedelta(days=selected_date.weekday())
    week_end = week_start + timedelta(days=6)
    entries = scheduled_lessons(person, role).filter(lesson__lesson_date__range=(week_start, week_end))
    context.update(weekly_timetable(entries, week_start, today))
    context.update(
        week_start=week_start, week_end=week_end,
        previous_week=week_start - timedelta(days=7), next_week=week_start + timedelta(days=7),
        today=today,
    )
    return render(request, "schedule.html", context)


@login_required
@require_GET
def rooms(request):
    person, role = account(request.user)
    context = workspace_context(person, role, "rooms")
    now = timezone.localtime()
    form = RoomAvailabilityForm(request.GET if request.GET else {"date": now.date(), "time": now.strftime("%H:%M")})
    if not form.is_valid():
        return render(request, "rooms.html", {**context, "form": form}, status=400)
    availability = room_availability(form.cleaned_data["date"], form.cleaned_data["time"])
    context.update(form=form, availability=availability,
                   free_count=sum(not room["occupied"] for room in availability),
                   occupied_count=sum(room["occupied"] for room in availability))
    return render(request, "rooms.html", context)


@login_required
@require_GET
def profile(request):
    person, role = account(request.user)
    return render(request, "profile.html", workspace_context(person, role, "profile"))


@login_required
@require_GET
def transcript(request):
    person, role = account(request.user)
    if role != "student":
        raise PermissionDenied
    context = workspace_context(person, role, "transcript")
    context["semesters"], context["gpa"] = student_transcript(person)
    return render(request, "transcript.html", context)


@login_required
@require_http_methods(["GET", "POST"])
def attendance(request):
    person, role = account(request.user)
    if role == "student":
        if request.method == "POST":
            return HttpResponseNotAllowed(["GET"])
        return render(request, "student.html", student_context(request, person, "attendance"))

    context = workspace_context(person, role, "attendance")
    course_id = query_id(request, "course")
    lesson_id = query_id(request, "lesson")
    course = get_object_or_404(context["courses"], pk=course_id) if course_id else context["courses"].first()
    if lesson_id is not None:
        if request.method != "GET" or course is None:
            raise Http404
        lesson = get_object_or_404(course.lessons, pk=lesson_id)
        return redirect("lesson_attendance", lesson_id=lesson.pk)

    today = timezone.localdate()
    try:
        selected_date = parse_date(request.GET["date"]) if "date" in request.GET else today
    except ValueError:
        selected_date = None
    if selected_date is None:
        raise Http404(_("Invalid date."))
    if course is None:
        if request.method == "POST":
            raise Http404
        return render(request, "teacher.html", context)

    context = workspace_context(person, role, "attendance", course)
    lessons = course.lessons.filter(lesson_date=selected_date)
    context.update(attendance_date=selected_date, lessons=course.lessons.all())
    if request.method == "POST":
        if selected_date != today:
            return HttpResponseBadRequest(_("A new attendance lesson can only be added for today."))
        form = LessonForm(request.POST)
        if not form.is_valid():
            context["lesson_form"] = form
            return render(request, "teacher.html", context, status=400)
        with transaction.atomic():
            locked_course = get_object_or_404(Course.objects.select_for_update(), pk=course.pk, teacher=person)
            lesson = locked_course.lessons.filter(lesson_date=today).first()
            if lesson is None:
                lesson = form.save(commit=False)
                lesson.course, lesson.lesson_date = locked_course, today
                lesson.save()
        return redirect("lesson_attendance", lesson_id=lesson.pk)

    lesson = lessons.first()
    if lesson is not None:
        return redirect("lesson_attendance", lesson_id=lesson.pk)
    if selected_date == today:
        context["lesson_form"] = LessonForm()
    return render(request, "teacher.html", context)


@login_required
@require_GET
def check_in(request):
    person, role = account(request.user)
    if role == "teacher":
        return teacher_module(request, person, "check_in")
    return render(request, "student_check_in.html", student_context(request, person, "check_in"))


@login_required
@require_GET
def grades(request):
    person, role = account(request.user)
    if role != "teacher":
        raise PermissionDenied
    return teacher_module(request, person, "grades")


@login_required
@require_http_methods(["GET", "POST"])
def final_grades(request, course_id):
    person, role = account(request.user)
    if role != "teacher":
        raise PermissionDenied
    posting = request.method == "POST"
    status = 200
    with transaction.atomic():
        course = get_object_or_404(Course.objects.select_for_update() if posting else Course, pk=course_id, teacher=person)
        context = workspace_context(person, role, "grades", course)
        context["page_title"] = _("Final course grades")
        plan = getattr(course, "grading_plan", None)
        if plan is None:
            has_videos = VideoLecture.objects.filter(lesson__course=course).exists()
            plan_form = GradingPlanForm(request.POST if posting else None, has_videos=has_videos)
            if posting and plan_form.is_valid():
                plan = plan_form.save(commit=False)
                plan.course = course
                plan.save()
                messages.success(request, _("Grading plan saved."))
                return redirect("final_grades", course_id=course.pk)
            return render(request, "final_grades.html", {**context, "plan_form": plan_form}, status=400 if posting else 200)

        roster = course.enrollments.exclude(enrollment_status=Enrollment.Status.WITHDRAWN)
        roster = roster.select_related("student").order_by("student__full_name", "pk")
        enrollments = list(roster.select_for_update(of=("self",)) if posting else roster)
        score_fields = [f"{component}_score" for component in MANUAL_GRADE_LABELS]
        scores = sorted((e.pk, *(getattr(e, field) for field in score_fields)) for e in enrollments)
        revision = grade_roster_revision(enrollments, scores)
        form = SemesterGradeRosterForm(enrollments, plan)
        if posting:
            if "save_plan" in request.POST:
                messages.error(request, _("The grading plan has already been saved."))
                return redirect("final_grades", course_id=course.pk)
            expected = set(form.fields)
            submitted = {key for key in request.POST if key.startswith("grade_")}
            if submitted != expected or any(len(request.POST.getlist(key)) != 1 for key in expected):
                return HttpResponseBadRequest(_("The student list changed or the submission is invalid. Refresh and try again."))
            if request.POST.get("revision") != revision:
                messages.error(request, _("Grades changed while you were editing. Review the latest scores and save again."))
                status = 409
            else:
                form = SemesterGradeRosterForm(enrollments, plan, request.POST)
                if form.is_valid():
                    for enrollment in enrollments:
                        for component, field in zip(MANUAL_GRADE_LABELS, score_fields):
                            setattr(enrollment, field, form.cleaned_data[f"grade_{enrollment.pk}_{component}"])
                    Enrollment.objects.bulk_update(enrollments, score_fields)
                    messages.success(request, _("Final grades saved."))
                    return redirect("final_grades", course_id=course.pk)
                status = 400
    progress = course_points(enrollments)
    context.update(
        grade_form=form, grade_revision=revision,
        grade_columns=[{"label": label, "maximum": getattr(plan, component)} for component, label in MANUAL_GRADE_LABELS.items()],
        plan=plan, grade_column_count=5 + bool(plan.assignments) + bool(plan.videos),
        grade_rows=[{"enrollment": e, "points": progress[e.pk],
                     "fields": [form[f"grade_{e.pk}_{component}"] for component in MANUAL_GRADE_LABELS]} for e in enrollments],
    )
    return render(request, "final_grades.html", context, status=status)


def roster_revision(lesson, marks=None):
    """Detect a self check-in or another teacher save since the form was loaded."""
    if marks is None:
        marks = list(AttendanceRecord.objects.filter(lesson=lesson).order_by("enrollment_id").values_list(
            "enrollment_id", "status", "recorded_at",
        ))
    return sha256(repr(marks).encode()).hexdigest()


@login_required
@require_http_methods(["GET", "POST"])
def lesson_attendance(request, lesson_id):
    person, role = account(request.user)
    if role != "teacher":
        raise PermissionDenied
    lesson = get_object_or_404(Lesson.objects.select_related("course"), pk=lesson_id, course__teacher=person)

    if request.method == "POST":
        with transaction.atomic():
            # Attendance, grades, window changes and check-ins share this lock.
            lesson = Lesson.objects.select_for_update().get(pk=lesson.pk)
            action = request.POST.get("action", "save_attendance")
            if action != "save_attendance":
                return HttpResponseBadRequest(_("Unknown attendance action."))
            if request.POST.get("revision") and request.POST["revision"] != roster_revision(lesson):
                messages.error(request, _("Attendance changed while you were editing. Review the latest marks and save again."))
                return render(request, "teacher.html", teacher_context(person, lesson), status=409)
            enrollments = list(Enrollment.objects.select_for_update().filter(
                course=lesson.course, enrollment_status=Enrollment.Status.ACTIVE,
            ))
            expected = {f"attendance_{e.pk}" for e in enrollments}
            submitted = {key for key in request.POST if key.startswith("attendance_")}
            if submitted != expected:
                return HttpResponseBadRequest(_("The student list changed. Refresh the page and save again."))
            allowed = {"", *AttendanceRecord.Status.values}
            if any(len(request.POST.getlist(key)) != 1 or request.POST[key] not in allowed for key in expected):
                return HttpResponseBadRequest(_("Invalid attendance status."))
            for enrollment in enrollments:
                status = request.POST[f"attendance_{enrollment.pk}"]
                if status:
                    AttendanceRecord.objects.update_or_create(
                        enrollment=enrollment, lesson=lesson, defaults={"status": status},
                    )
                else:
                    AttendanceRecord.objects.filter(enrollment=enrollment, lesson=lesson).delete()
        messages.success(request, _("Attendance saved."))
        return redirect("lesson_attendance", lesson_id=lesson.pk)

    return render(request, "teacher.html", teacher_context(person, lesson))


def teacher_context(person, lesson, section="attendance", window_form=None, grade_form=None):
    context = workspace_context(person, "teacher", section, lesson.course, lesson)
    if section == "check_in":
        context.update({"window_form": window_form if window_form is not None else CheckInWindowForm(),
                        "window_state": lesson.check_in_state, "server_now": timezone.now()})
        return context
    enrollments = list(Enrollment.objects.filter(
        course=lesson.course, enrollment_status=Enrollment.Status.ACTIVE,
    ).select_related("student__user").order_by("student__full_name"))
    if section == "attendance":
        marks_data = list(AttendanceRecord.objects.filter(lesson=lesson).order_by("enrollment_id").values_list(
            "enrollment_id", "status", "recorded_at",
        ))
        marks = {enrollment_id: status for enrollment_id, status, _ in marks_data}
        rows = [{"enrollment": e, "status": marks.get(e.pk, "")} for e in enrollments]
        context.update({"rows": rows, "stats": statistics(row["status"] for row in rows),
                        "attendance_date": lesson.lesson_date, "lessons": lesson.course.lessons.all(),
                        "revision": roster_revision(lesson, marks_data)})
    else:
        grade_data = list(Grade.objects.filter(lesson=lesson).order_by("enrollment_id").values_list(
            "enrollment_id", "score", "recorded_at",
        ))
        if grade_form is None:
            grade_form = GradeRosterForm(enrollments, scores={pk: score for pk, score, _ in grade_data})
        context.update({"grade_form": grade_form,
                        "grade_rows": [{"enrollment": e, "field": grade_form[f"grade_{e.pk}"]} for e in enrollments],
                        "grade_revision": grade_roster_revision(enrollments, grade_data)})
    return context


@login_required
@require_http_methods(["GET", "POST"])
def lesson_check_in(request, lesson_id):
    person, role = account(request.user)
    if role != "teacher":
        raise PermissionDenied
    lesson = get_object_or_404(Lesson.objects.select_related("course"), pk=lesson_id, course__teacher=person)
    if request.method == "POST":
        with transaction.atomic():
            lesson = Lesson.objects.select_for_update().get(pk=lesson.pk)
            action = request.POST.get("action")
            if action == "open_check_in":
                form = CheckInWindowForm(request.POST)
                if not form.is_valid():
                    return render(request, "check_in.html", teacher_context(person, lesson, "check_in", window_form=form))
                lesson.check_in_opens_at = form.cleaned_data["opens_at"]
                lesson.check_in_closes_at = form.cleaned_data["closes_at"]
                message = _("Check-in window scheduled.") if lesson.check_in_state == "scheduled" else _("Check-in is now open.")
            elif action == "close_check_in":
                lesson.check_in_opens_at = None
                lesson.check_in_closes_at = None
                message = _("Check-in closed. Saved attendance has been kept.")
            else:
                return HttpResponseBadRequest(_("Unknown check-in action."))
            lesson.save(update_fields=["check_in_opens_at", "check_in_closes_at"])
        messages.success(request, message)
        return redirect("lesson_check_in", lesson_id=lesson.pk)
    return render(request, "check_in.html", teacher_context(person, lesson, "check_in"))


def grade_roster_revision(enrollments, grades):
    return sha256(repr((sorted(e.pk for e in enrollments), grades)).encode()).hexdigest()


@login_required
@require_http_methods(["GET", "POST"])
def lesson_grades(request, lesson_id):
    person, role = account(request.user)
    if role != "teacher":
        raise PermissionDenied
    if request.method == "GET":
        lesson = get_object_or_404(Lesson.objects.select_related("course"), pk=lesson_id, course__teacher=person)
        return render(request, "grades.html", teacher_context(person, lesson, "grades"))
    with transaction.atomic():
        lesson = get_object_or_404(Lesson.objects.select_for_update(), pk=lesson_id, course__teacher=person)
        enrollments = list(Enrollment.objects.select_for_update().filter(
            course=lesson.course, enrollment_status=Enrollment.Status.ACTIVE,
        ).select_related("student").order_by("student__full_name"))
        grades = list(Grade.objects.filter(lesson=lesson).order_by("enrollment_id").values_list(
            "enrollment_id", "score", "recorded_at",
        ))
        expected = {f"grade_{e.pk}" for e in enrollments}
        submitted = {key for key in request.POST if key.startswith("grade_")}
        if submitted != expected or any(len(request.POST.getlist(key)) != 1 for key in expected):
            return HttpResponseBadRequest(_("The student list changed or the submission is invalid. Refresh and try again."))
        if request.POST.get("revision") != grade_roster_revision(enrollments, grades):
            messages.error(request, _("Grades changed while you were editing. Review the latest scores and save again."))
            return render(request, "grades.html", teacher_context(person, lesson, "grades"), status=409)
        form = GradeRosterForm(enrollments, request.POST)
        if not form.is_valid():
            messages.error(request, _("Grades were not saved. Enter whole numbers from 0 to 100."))
            return render(request, "grades.html", teacher_context(person, lesson, "grades", grade_form=form), status=400)
        for enrollment in enrollments:
            score = form.cleaned_data[f"grade_{enrollment.pk}"]
            if score is None:
                Grade.objects.filter(enrollment=enrollment, lesson=lesson).delete()
            else:
                Grade.objects.update_or_create(enrollment=enrollment, lesson=lesson, defaults={"score": score})
    messages.success(request, _("Grades saved."))
    return redirect("lesson_grades", lesson_id=lesson.pk)


@login_required
@require_GET
def journal(request):
    person, role = account(request.user)
    context = workspace_context(person, role, "journal")
    courses = context["courses"]
    course_id = query_id(request, "course")
    student_id = query_id(request, "student") if role == "teacher" else None
    course = get_object_or_404(courses, pk=course_id) if course_id else courses.first()
    context = workspace_context(person, role, "journal", course)
    if course is None:
        return render(request, "journal.html", context)
    enrollments = Enrollment.objects.filter(course=course).select_related("student")
    if role == "student":
        enrollments = enrollments.filter(student=person)
    selected = None
    if student_id is not None:
        selected = get_object_or_404(enrollments, student_id=student_id)
        enrollments = enrollments.filter(pk=selected.pk)
    enrollments = list(enrollments.order_by("student__full_name"))
    lessons = list(course.lessons.order_by("lesson_date", "lesson_id"))
    marks = {(a.enrollment_id, a.lesson_id): a for a in AttendanceRecord.objects.filter(enrollment__in=enrollments)}
    grades = {(g.enrollment_id, g.lesson_id): g.score for g in Grade.objects.filter(enrollment__in=enrollments)}
    rows = []
    for enrollment in enrollments:
        cells = []
        for lesson in lessons:
            key = (enrollment.pk, lesson.pk)
            mark = marks.get(key)
            cells.append({"lesson": lesson, "status": mark.status if mark else "",
                          "label": mark.get_status_display() if mark else _("Unmarked"), "score": grades.get(key)})
        scores = [cell["score"] for cell in cells if cell["score"] is not None]
        rows.append({"enrollment": enrollment, "cells": cells, "graded": len(scores),
                     "average": sum(scores) / len(scores) if scores else None,
                     "absence": absence_summary(sum(cell["status"] == AttendanceRecord.Status.ABSENT for cell in cells),
                                                sum(bool(cell["status"]) for cell in cells)),
                     "stats": statistics(cell["status"] for cell in cells)})
    context.update({"lessons": lessons, "journal_rows": rows, "selected_student": selected,
                    "personal_journal": role == "student" or selected is not None})
    return render(request, "journal.html", context)


@login_required
@require_POST
def student_check_in(request, lesson_id):
    person, role = account(request.user)
    if role != "student":
        raise PermissionDenied
    with transaction.atomic():
        lesson = get_object_or_404(Lesson.objects.select_for_update(), pk=lesson_id)
        enrollment = get_object_or_404(
            Enrollment.objects.select_for_update(), student=person, course=lesson.course,
            enrollment_status=Enrollment.Status.ACTIVE,
        )
        # Never trust the browser timer or any student-supplied status/enrollment.
        if lesson.check_in_state != "open":
            messages.error(request, _("Check-in is not open for this lesson."))
        else:
            mark, created = AttendanceRecord.objects.get_or_create(
                enrollment=enrollment, lesson=lesson, defaults={"status": AttendanceRecord.Status.PRESENT},
            )
            if created:
                messages.success(request, _("You're checked in. Your attendance is marked Present."))
            elif mark.status == AttendanceRecord.Status.PRESENT:
                messages.info(request, _("You're already marked Present for this lesson."))
            else:
                messages.info(request, _("Your teacher has already recorded attendance. Ask them to change it."))
    target = redirect("check_in")
    target["Location"] += f"?course={lesson.course_id}"
    return target
