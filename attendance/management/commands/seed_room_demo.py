from datetime import time, timedelta

from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import make_password
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from attendance.models import Course, Schedule, Teacher


class Command(BaseCommand):
    help = "Add four sample schedules to the teacher schedule created by seed_demo."

    @transaction.atomic
    def handle(self, *args, **options):
        today = timezone.localdate()
        monday = today - timedelta(days=today.weekday())
        instructors = [
            ("Dana Akhmetova", "201", time(10), time(10, 50)),
            ("Miras Zhaksybek", "305", time(10, 30), time(11, 20)),
            ("Kamila Ibrayeva", "311", time(12), time(12, 50)),
            ("Ruslan Nurgaliyev", "404", time(14), time(14, 50)),
        ]
        for index, (name, room, starts_at, ends_at) in enumerate(instructors, start=1):
            username = f"room-demo-teacher-{index}"
            user, _ = get_user_model().objects.get_or_create(username=username, defaults={"password": make_password(None)})
            teacher, _ = Teacher.objects.get_or_create(user=user, defaults={
                "full_name": name, "email": f"{username}@example.com",
            })
            course, _ = Course.objects.get_or_create(course_code=f"ROOM-DEMO-{index}", defaults={
                "course_title": f"Classroom demo {index}", "teacher": teacher, "semester": "Room demo",
            })
            if course.teacher_id != teacher.pk:
                continue
            for week in range(3):
                for weekday in range(5):
                    day = monday + timedelta(weeks=week, days=weekday)
                    lesson, _ = course.lessons.get_or_create(lesson_date=day, defaults={
                        "room": room, "topic": "Sample classroom booking",
                    })
                    Schedule.objects.get_or_create(lesson=lesson, defaults={"starts_at": starts_at, "ends_at": ends_at})
        self.stdout.write(self.style.SUCCESS("Demo classroom schedules loaded."))
