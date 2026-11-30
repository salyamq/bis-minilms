from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.urls import reverse
from django.utils.translation import gettext_lazy as _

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
NAVIGATION = (
    ("dashboard", "panel", ALL_ROLES),
    ("search", "search", ALL_ROLES),
    ("news", "news", ALL_ROLES),
    ("admin_panel", "panel", ("manager",)),
    ("fluorography", "check", ("manager",)),
    ("videos", "book", ACADEMIC_ROLES),
    ("assignments", "check", ACADEMIC_ROLES),
    ("resources", "book", ACADEMIC_ROLES),
    ("schedule", "clock", ACADEMIC_ROLES),
    ("attendance", "grid", ACADEMIC_ROLES),
    ("check_in", "clock", ACADEMIC_ROLES),
    ("grades", "check", ("teacher",)),
    ("journal", "book", ACADEMIC_ROLES),
    ("transcript", "book", ("student",)),
    ("profile", "users", ALL_ROLES),
    ("settings", "panel", ALL_ROLES),
)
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

    navigation = []
    for name, icon, roles in NAVIGATION:
        if role not in roles:
            continue
        if lesson is not None and name in LESSON_ROUTES:
            href = reverse(LESSON_ROUTES[name], args=[lesson.pk])
        else:
            href = reverse(name)
            if course is not None and name in COURSE_SECTIONS:
                href += f"?course={course.pk}"
        navigation.append({"name": name, "label": titles[name], "icon": icon, "href": href})

    return {
        "person": person, "role": role, "section": section, "page_title": titles[section], "navigation": navigation,
        "role_label": ROLE_LABELS[role], "courses": courses, "course": course, "lesson": lesson,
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
