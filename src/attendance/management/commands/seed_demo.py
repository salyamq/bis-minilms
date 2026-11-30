import os
from datetime import date, time, timedelta
from secrets import token_urlsafe

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.core.management import call_command
from django.db import transaction
from django.utils import timezone

from attendance.academics import default_grading_limits
from attendance.models import Course, CourseGradingPlan, Enrollment, Manager, Schedule, Student, Teacher, VideoLecture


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

        for index, course in enumerate(courses):
            for student in students:
                Enrollment.objects.get_or_create(student=student, course=course, defaults={
                    "enrolled_on": date(2026, 9, 1),
                })

            # Real lessons, shared by the timetable, journal, and attendance.
            # Include complete weeks at both ends so the weekly pattern is stable.
            # Extend the horizon on later launches without recreating one-off demos.
            today = timezone.localdate()
            first_day = min(date(2026, 10, 19), today.replace(day=1))
            day = first_day - timedelta(days=first_day.weekday())
            last_day = today + timedelta(days=31)
            last_day += timedelta(days=6 - last_day.weekday())
            weekdays = (1, 3) if index == 0 else (0, 2, 4)
            topics = (
                ("Information systems in organizations", "Business processes", "System requirements",
                 "Information flows", "Systems analysis", "Information systems workshop")
                if index == 0 else
                ("Relational databases", "SQL queries", "Joins and relationships",
                 "Database normalization", "Transactions and indexes", "Database workshop")
            )
            session = 0
            while day <= last_day:
                if day.weekday() in weekdays:
                    lesson = course.lessons.filter(lesson_date=day).order_by("pk").first()
                    if lesson is None:
                        lesson = course.lessons.create(
                            lesson_date=day, topic=topics[session % len(topics)],
                            room="302" if index == 0 else "204",
                        )
                    Schedule.objects.get_or_create(
                        lesson=lesson, defaults={"starts_at": time(10 + index), "ends_at": time(10 + index, 50)},
                    )
                    session += 1
                day += timedelta(days=1)

        call_command('seed_learning', stdout=self.stdout)
        for course in courses:
            if course.teacher_id == teacher.pk:
                has_videos = VideoLecture.objects.filter(lesson__course=course).exists()
                CourseGradingPlan.objects.get_or_create(course=course, defaults=default_grading_limits(has_videos))
        self.stdout.write(self.style.SUCCESS("Demo data ready. New demo logins use MINILMS_DEMO_PASSWORD if configured."))
