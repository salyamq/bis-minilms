import os
from datetime import date, time, timedelta
from secrets import token_urlsafe

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import make_password
from django.core.management.base import BaseCommand, CommandError
from django.core.management import call_command
from django.db import transaction
from django.utils import timezone

from attendance.academics import PLAN_FIELDS, default_grading_limits, grading_limits, lesson_limit
from attendance.models import (AttendanceRecord, Course, CourseGradingPlan, Enrollment, Grade, Lesson, Manager,
                               Schedule, Student, Teacher, VideoLecture)

MIDTERM_WEEK = 8
# One lesson a week for 15 weeks. Week 8 is the midterm and week 15 the endterm.
DEMO_COURSES = {
    "BIS101": {"weekday": 1, "room": "302", "starts_at": time(10), "ends_at": time(10, 50), "topics": (
        "Information systems in organizations", "Business processes", "System requirements", "Information flows",
        "Systems analysis", "Use-case modelling", "Data modelling and ER diagrams", "Midterm exam",
        "Process automation", "Decision support systems", "Information security basics", "IT project management",
        "Enterprise systems: ERP and CRM", "Information systems workshop", "Endterm exam",
    )},
    "DB102": {"weekday": 3, "room": "204", "starts_at": time(11), "ends_at": time(11, 50), "topics": (
        "Relational databases", "SQL queries", "Joins and relationships", "Database normalization",
        "Indexes and performance", "Transactions", "Views and stored procedures", "Midterm exam",
        "Database design project", "Constraints and data integrity", "NoSQL overview", "Backup and recovery",
        "Database security", "Database workshop", "Endterm exam",
    )},
}


# Finished semesters, so the transcript shows a GPA trend across semesters.
PAST_COURSES = (
    ("ENG101", "Academic English", 5, "Spring 2025", 6),
    ("MAT101", "Calculus I", 5, "Spring 2025", -4),
    ("PRG101", "Programming Principles I", 6, "Fall 2025", 3),
    ("HIS101", "History of Kazakhstan", 5, "Fall 2025", -1),
    ("MAT102", "Linear Algebra", 5, "Spring 2026", -7),
    ("PRG102", "Programming Principles II", 5, "Spring 2026", 2),
)
PAST_BASE_SCORES = (89, 78, 84, 70)


def lesson_kind(week):
    if week == MIDTERM_WEEK:
        return Lesson.Kind.MIDTERM
    if week == settings.SEMESTER_WEEKS:
        return Lesson.Kind.ENDTERM
    return Lesson.Kind.LESSON


def demo_status(student_index, week):
    """A fixed, believable attendance pattern for finished demo weeks."""
    if (student_index == 3 and week % 4 == 0) or (week * 7 + student_index) % 11 == 0:
        return AttendanceRecord.Status.ABSENT
    if (week + student_index) % 6 == 0:
        return AttendanceRecord.Status.LATE
    return AttendanceRecord.Status.PRESENT


class Command(BaseCommand):
    help = "Add demo accounts and lessons without overwriting existing attendance."

    def add_arguments(self, parser):
        parser.add_argument('--with-demo-manager', action='store_true', help='Create the manager account in a disposable demo database.')

    @transaction.atomic
    def handle(self, *args, **options):
        demo_password = os.getenv('MINILMS_DEMO_PASSWORD') or token_urlsafe(16)

        def demo_user(username):
            user, created = get_user_model().objects.get_or_create(username=username)
            if created:
                user.set_password(demo_password)
                user.save(update_fields=['password'])
            return user

        if options['with_demo_manager']:
            user, created = get_user_model().objects.get_or_create(username='manager')
            if created:
                user.set_password(demo_password)
                user.save(update_fields=['password'])
                Manager.objects.create(user=user, full_name='Dana Omarova', email='manager@example.com')
            elif not Manager.objects.filter(user=user).exists():
                raise CommandError('The username manager already belongs to an account without a manager profile.')

        teacher, _ = Teacher.objects.get_or_create(
            user=demo_user("teacher"),
            defaults={"full_name": "Aliya Seitova", "email": "teacher@example.com"},
        )
        courses = []
        for code, title, credits in [("BIS101", "Information Systems", 5), ("DB102", "Databases", 3)]:
            course, _ = Course.objects.get_or_create(course_code=code, defaults={
                "course_title": title, "teacher": teacher, "semester": "Fall 2026", "credits": credits,
            })
            courses.append(course)

        students = []
        for index, name in enumerate(["Aigerim Sarsenova", "Dias Kasymov", "Madina Tursunova", "Arman Bekov"], 1):
            username = "student" if index == 1 else f"student{index}"
            student, _ = Student.objects.get_or_create(user=demo_user(username), defaults={
                "full_name": name, "email": f"{username}@example.com",
            })
            students.append(student)

        rebuilt = []
        for course in courses:
            for student in students:
                Enrollment.objects.get_or_create(student=student, course=course, defaults={
                    "enrolled_on": date(2026, 9, 1),
                })
            if course.teacher_id == teacher.pk and self.build_weeks(course):
                rebuilt.append(course)

        self.add_past_semesters(students)
        call_command('seed_learning', stdout=self.stdout)
        for course in courses:
            if course.teacher_id == teacher.pk:
                self.ensure_plan(course)
        for course in rebuilt:
            self.add_demo_results(course, students)
        self.stdout.write(self.style.SUCCESS("Demo data ready. New demo logins use MINILMS_DEMO_PASSWORD if configured."))

    def build_weeks(self, course):
        """Give a demo course exactly 15 weekly lessons. Returns True when the lessons were (re)created.

        Lessons from older demo layouts (two or three lessons a week) are replaced once; later runs keep
        every lesson, mark and grade.
        """
        layout = DEMO_COURSES[course.course_code]
        dates = [settings.SEMESTER_START + timedelta(weeks=week, days=layout["weekday"])
                 for week in range(settings.SEMESTER_WEEKS)]
        existing = list(course.lessons.order_by("lesson_date", "lesson_id").values_list("lesson_date", "kind"))
        expected = [(day, lesson_kind(week)) for week, day in enumerate(dates, 1)]
        if existing == expected:
            return False
        course.lessons.all().delete()
        for week, day in enumerate(dates, 1):
            lesson = course.lessons.create(lesson_date=day, topic=layout["topics"][week - 1], room=layout["room"],
                                           kind=lesson_kind(week))
            Schedule.objects.create(lesson=lesson, starts_at=layout["starts_at"], ends_at=layout["ends_at"])
        return True

    def add_past_semesters(self, students):
        """Completed courses with final scores from earlier semesters; existing records are kept."""
        user, _ = get_user_model().objects.get_or_create(username="archive-teacher",
                                                         defaults={"password": make_password(None)})
        archive, _ = Teacher.objects.get_or_create(user=user, defaults={
            "full_name": "Gulnara Abenova", "email": "archive-teacher@example.com",
        })
        for code, title, credits, semester, offset in PAST_COURSES:
            course, _ = Course.objects.get_or_create(course_code=code, defaults={
                "course_title": title, "teacher": archive, "semester": semester, "credits": credits,
            })
            for index, student in enumerate(students):
                Enrollment.objects.get_or_create(student=student, course=course, defaults={
                    "enrolled_on": date(int(semester.split()[-1]), 2 if semester.startswith("Spring") else 9, 1),
                    "enrollment_status": Enrollment.Status.COMPLETED,
                    "final_score": max(0, min(100, PAST_BASE_SCORES[index % 4] + offset)),
                })

    def ensure_plan(self, course):
        weekly = course.lessons.filter(kind=Lesson.Kind.LESSON).count()
        limits = default_grading_limits(VideoLecture.objects.filter(lesson__course=course).exists(), weekly)
        plan, created = CourseGradingPlan.objects.get_or_create(course=course, defaults=limits)
        if not created and weekly and plan.lessons % weekly:
            # A plan from the old layout cannot split lesson points evenly; use the suggested plan.
            for name in PLAN_FIELDS:
                setattr(plan, name, limits[name])
            plan.save()

    def add_demo_results(self, course, students):
        """Attendance and points for finished weeks of a newly built demo course."""
        today = timezone.localdate()
        course = Course.objects.select_related("grading_plan").get(pk=course.pk)
        limits = grading_limits(course)
        enrollments = {e.student_id: e for e in course.enrollments.filter(enrollment_status=Enrollment.Status.ACTIVE)}
        for week, lesson in enumerate(course.lessons.order_by("lesson_date", "lesson_id"), 1):
            if lesson.lesson_date >= today:
                continue
            for index, student in enumerate(students):
                enrollment = enrollments.get(student.pk)
                if enrollment is None:
                    continue
                status = demo_status(index, week)
                AttendanceRecord.objects.create(enrollment=enrollment, lesson=lesson, status=status)
                limit = lesson_limit(lesson, limits)
                if lesson.kind == Lesson.Kind.MIDTERM:
                    if enrollment.midterm_one_score is None:
                        enrollment.midterm_one_score = min(limit, (12, 18, 15, 11)[index % 4] + week % 3)
                        enrollment.save(update_fields=["midterm_one_score"])
                elif lesson.kind == Lesson.Kind.LESSON:
                    score = 0 if status == AttendanceRecord.Status.ABSENT else limit
                    if status == AttendanceRecord.Status.LATE or (week + 2 * index) % 5 == 0:
                        score = max(0, limit - 1)
                    Grade.objects.create(enrollment=enrollment, lesson=lesson, score=score)
