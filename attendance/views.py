from collections import Counter
from hashlib import sha256

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import Http404, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from .forms import CheckInWindowForm, GradeRosterForm
from .models import AttendanceRecord, Course, Enrollment, Grade, Lesson, Student, Teacher


def account(user):
    teacher = Teacher.objects.filter(user=user).first()
    if teacher:
        return teacher, "teacher"
    student = Student.objects.filter(user=user).first()
    if student:
        return student, "student"
    raise PermissionDenied("This account has no student or teacher profile.")


def statistics(statuses):
    counts = Counter(statuses)
    return {
        "total": sum(counts.values()),
        "present": counts["Present"], "absent": counts["Absent"],
        "late": counts["Late"], "unmarked": counts[""],
    }


def workspace_context(person, role, section, course=None, lesson=None):
    titles = {"attendance": "Attendance", "check_in": "Check-in", "grades": "Grades", "journal": "Journal"}
    courses = (Course.objects.filter(teacher=person) if role == "teacher" else
               Course.objects.filter(enrollments__student=person))
    navigation = []
    for name, icon in (("attendance", "grid"), ("check_in", "clock"), ("grades", "check"), ("journal", "book")):
        if name == "grades" and role != "teacher":
            continue
        route = {"attendance": "lesson_attendance", "check_in": "lesson_check_in", "grades": "lesson_grades"}.get(name)
        href = (reverse(route, args=[lesson.pk]) if lesson is not None and route is not None else
                reverse(name) + (f"?course={course.pk}" if course is not None else ""))
        label = titles[name]
        if role == "student" and name in ("attendance", "journal"):
            label = "My " + label.lower()
        navigation.append({"name": name, "label": label, "icon": icon, "href": href})
    title = next(item["label"] for item in navigation if item["name"] == section)
    return {
        "person": person, "role": role, "section": section, "page_title": title, "navigation": navigation,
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
        raise Http404("Invalid selection.")
    if result < 1 or result > 2147483647:
        raise Http404("Invalid selection.")
    return result


def teacher_module(request, person, section):
    context = workspace_context(person, "teacher", section)
    course_id = query_id(request, "course")
    course = get_object_or_404(context["courses"], pk=course_id) if course_id else context["courses"].first()
    if course is not None:
        lesson_id = query_id(request, "lesson")
        lesson = get_object_or_404(course.lessons, pk=lesson_id) if lesson_id else course.lessons.first()
        if lesson is not None:
            return redirect({"attendance": "lesson_attendance", "check_in": "lesson_check_in", "grades": "lesson_grades"}[section], lesson_id=lesson.pk)
    context = workspace_context(person, "teacher", section, course)
    return render(request, "teacher.html" if section == "attendance" else f"{section}.html", context)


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
        row = {"lesson": lesson, "status": mark.status if mark else "", "label": mark.get_status_display() if mark else "Unmarked"}
        rows.append(row)
        if enrollment.enrollment_status == Enrollment.Status.ACTIVE and state != "closed":
            windows.append({**row, "state": state, "can_check_in": not mark and state == "open"})
    context = workspace_context(person, "student", section, selected)
    context.update({
        "rows": rows, "windows": windows, "server_now": timezone.now(),
        "stats": statistics(row["status"] for row in rows),
    })
    return context


@login_required
@require_GET
def dashboard(request):
    person, role = account(request.user)
    if role == "teacher":
        return teacher_module(request, person, "attendance")
    return render(request, "student.html", student_context(request, person, "attendance"))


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
                return HttpResponseBadRequest("Unknown attendance action.")
            if request.POST.get("revision") and request.POST["revision"] != roster_revision(lesson):
                messages.error(request, "Attendance changed while you were editing. Review the latest marks and save again.")
                return render(request, "teacher.html", teacher_context(person, lesson), status=409)
            enrollments = list(Enrollment.objects.select_for_update().filter(
                course=lesson.course, enrollment_status=Enrollment.Status.ACTIVE,
            ))
            expected = {f"attendance_{e.pk}" for e in enrollments}
            submitted = {key for key in request.POST if key.startswith("attendance_")}
            if submitted != expected:
                return HttpResponseBadRequest("The student list changed. Refresh the page and save again.")
            allowed = {"", *AttendanceRecord.Status.values}
            if any(len(request.POST.getlist(key)) != 1 or request.POST[key] not in allowed for key in expected):
                return HttpResponseBadRequest("Invalid attendance status.")
            for enrollment in enrollments:
                status = request.POST[f"attendance_{enrollment.pk}"]
                if status:
                    AttendanceRecord.objects.update_or_create(
                        enrollment=enrollment, lesson=lesson, defaults={"status": status},
                    )
                else:
                    AttendanceRecord.objects.filter(enrollment=enrollment, lesson=lesson).delete()
        messages.success(request, "Attendance saved.")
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
                message = "Check-in window scheduled." if lesson.check_in_state == "scheduled" else "Check-in is now open."
            elif action == "close_check_in":
                lesson.check_in_opens_at = None
                lesson.check_in_closes_at = None
                message = "Check-in closed. Saved attendance has been kept."
            else:
                return HttpResponseBadRequest("Unknown check-in action.")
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
            return HttpResponseBadRequest("The student list changed or the submission is invalid. Refresh and try again.")
        if request.POST.get("revision") != grade_roster_revision(enrollments, grades):
            messages.error(request, "Grades changed while you were editing. Review the latest scores and save again.")
            return render(request, "grades.html", teacher_context(person, lesson, "grades"), status=409)
        form = GradeRosterForm(enrollments, request.POST)
        if not form.is_valid():
            messages.error(request, "Grades were not saved. Enter whole numbers from 0 to 100.")
            return render(request, "grades.html", teacher_context(person, lesson, "grades", grade_form=form), status=400)
        for enrollment in enrollments:
            score = form.cleaned_data[f"grade_{enrollment.pk}"]
            if score is None:
                Grade.objects.filter(enrollment=enrollment, lesson=lesson).delete()
            else:
                Grade.objects.update_or_create(enrollment=enrollment, lesson=lesson, defaults={"score": score})
    messages.success(request, "Grades saved.")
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
    marks = {(a.enrollment_id, a.lesson_id): a.status for a in AttendanceRecord.objects.filter(enrollment__in=enrollments)}
    grades = {(g.enrollment_id, g.lesson_id): g.score for g in Grade.objects.filter(enrollment__in=enrollments)}
    rows = []
    for enrollment in enrollments:
        cells = [{"lesson": lesson, "status": marks.get((enrollment.pk, lesson.pk), ""),
                  "score": grades.get((enrollment.pk, lesson.pk))} for lesson in lessons]
        scores = [cell["score"] for cell in cells if cell["score"] is not None]
        rows.append({"enrollment": enrollment, "cells": cells, "graded": len(scores),
                     "average": sum(scores) / len(scores) if scores else None,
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
            messages.error(request, "Check-in is not open for this lesson.")
        else:
            mark, created = AttendanceRecord.objects.get_or_create(
                enrollment=enrollment, lesson=lesson, defaults={"status": AttendanceRecord.Status.PRESENT},
            )
            if created:
                messages.success(request, "You're checked in. Your attendance is marked Present.")
            elif mark.status == AttendanceRecord.Status.PRESENT:
                messages.info(request, "You're already marked Present for this lesson.")
            else:
                messages.info(request, "Your teacher has already recorded attendance. Ask them to change it.")
    target = redirect("check_in")
    target["Location"] += f"?course={lesson.course_id}"
    return target
