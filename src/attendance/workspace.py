from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.urls import reverse
from django.utils.translation import gettext_lazy as _

from .academics import course_weeks, current_week
from .models import Course, Manager, Student, Teacher

ROLE_LABELS = {"teacher": _("Teacher"), "student": _("Student"), "manager": _("Manager")}
SECTION_TITLES = {
    "dashboard": _("Dashboard"), "attendance": _("Attendance"), "check_in": _("Check-in"),
    "grades": _("Grades"), "journal": _("Journal"), "schedule": _("Schedule"), "rooms": _("Room availability"),
    "transcript": _("Transcript"), "profile": _("Profile"), "videos": _("Video lessons"),
    "assignments": _("Assignments"), "resources": _("Course materials"), "settings": _("Settings"),
    "news": _("News"), "fluorography": _("Fluorography"),
    "search": _("Search"), "admin_panel": _("Admin panel"),
}
STUDENT_TITLES = {"attendance": _("My attendance"), "journal": _("My journal")}
ACADEMIC_ROLES = ("teacher", "student")
ALL_ROLES = (*ACADEMIC_ROLES, "manager")
# Sidebar groups: (group label, ((section, icon, roles), ...)). Search lives inside the dashboard.
NAVIGATION = (
    (_("Main"), (
        ("dashboard", "home", ALL_ROLES),
        ("news", "news", ALL_ROLES),
    )),
    (_("Administration"), (
        ("admin_panel", "shield", ("manager",)),
        ("fluorography", "heart", ("manager",)),
    )),
    (_("Learning"), (
        ("videos", "play", ACADEMIC_ROLES),
        ("assignments", "task", ACADEMIC_ROLES),
        ("resources", "folder", ACADEMIC_ROLES),
    )),
    (_("Academic"), (
        ("schedule", "calendar", ACADEMIC_ROLES),
        ("attendance", "grid", ACADEMIC_ROLES),
        ("check_in", "clock", ACADEMIC_ROLES),
        ("grades", "star", ("teacher",)),
        ("journal", "book", ACADEMIC_ROLES),
        ("transcript", "doc", ("student",)),
    )),
    (_("Personal"), (
        ("profile", "user", ALL_ROLES),
        ("settings", "gear", ALL_ROLES),
    )),
)
# Lesson pages belong to these sidebar sections.
LESSON_ROUTES = {"attendance": "lesson_attendance", "check_in": "lesson_check_in", "grades": "lesson_grades"}
COURSE_SECTIONS = {"attendance", "check_in", "grades", "journal", "videos", "assignments", "resources"}


def account(user, *, allow_manager=False):
    profiles = [(Teacher, "teacher"), (Student, "student")]
    if allow_manager:
        profiles.append((Manager, "manager"))
    for model, role in profiles:
        person = model.objects.filter(user=user).first()
        if person:
            return person, role
    if allow_manager:
        raise PermissionDenied(_("This account has no workspace profile."))
    raise PermissionDenied(_("This account has no student or teacher profile."))


def workspace_context(person, role, section, course=None, lesson=None):
    titles = SECTION_TITLES | STUDENT_TITLES if role == "student" else SECTION_TITLES
    if role == "teacher":
        courses = Course.objects.filter(teacher=person)
    elif role == "student":
        courses = Course.objects.filter(enrollments__student=person)
    else:
        courses = Course.objects.none()

    # Links keep the selected course, never the lesson: the teacher always picks the lesson.
    navigation = []
    for group, items in NAVIGATION:
        links = []
        for name, icon, roles in items:
            if role not in roles:
                continue
            href = reverse(name)
            if course is not None and name in COURSE_SECTIONS:
                href += f"?course={course.pk}"
            links.append({"name": name, "label": titles[name], "icon": icon, "href": href})
        if links:
            navigation.append({"label": group, "items": links})

    lessons = course_weeks(course) if course is not None and role == "teacher" else []
    if lesson is not None:
        lesson.week = next((item.week for item in lessons if item.pk == lesson.pk), None)
    return {
        "person": person, "role": role, "section": section, "page_title": titles[section], "navigation": navigation,
        "role_label": ROLE_LABELS[role], "courses": courses, "course": course, "lesson": lesson,
        "lessons": lessons, "academic_week": current_week(),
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
