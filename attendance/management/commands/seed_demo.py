from datetime import date

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction

from attendance.models import AttendanceRecord, Course, Enrollment, Lesson, Student, Teacher


class Command(BaseCommand):
    help = "Add demo accounts and lessons without overwriting existing attendance."

    @transaction.atomic
    def handle(self, *args, **options):
        def demo_user(username):
            user, created = get_user_model().objects.get_or_create(username=username)
            if created:
                user.set_password("demo12345")
                user.save()
            return user

        teacher, _ = Teacher.objects.get_or_create(
            user=demo_user("teacher"),
            defaults={"full_name": "Aliya Seitova", "email": "teacher@example.com"},
        )
        courses = []
        for code, title in [("BIS101", "Information Systems"), ("DB102", "Databases")]:
            course, _ = Course.objects.get_or_create(course_code=code, defaults={
                "course_title": title, "teacher": teacher, "semester": "Fall 2026",
            })
            courses.append(course)

        students = []
        for index, name in enumerate(["Aigerim Sarsenova", "Dias Kasymov", "Madina Tursunova", "Arman Bekov"], 1):
            username = "student" if index == 1 else f"student{index}"
            student, _ = Student.objects.get_or_create(user=demo_user(username), defaults={
                "full_name": name, "email": f"{username}@example.com",
            })
            students.append(student)

        for course in courses:
            enrollments = []
            for student in students:
                enrollment, _ = Enrollment.objects.get_or_create(student=student, course=course, defaults={
                    "enrolled_on": date(2026, 9, 1),
                })
                enrollments.append(enrollment)
            for day, topic in [
                (20, "Introduction to the course"), (27, "Data models and relationships"),
            ]:
                lesson, created = Lesson.objects.get_or_create(
                    course=course, lesson_date=date(2026, 10, day), topic=topic,
                    defaults={"room": "302" if course == courses[0] else "204"},
                )
                # Only populate marks for newly created lessons. Re-running is safe.
                if created:
                    for enrollment, status in zip(enrollments, ["Present", "Absent", "Late"]):
                        AttendanceRecord.objects.create(enrollment=enrollment, lesson=lesson, status=status)
            Lesson.objects.get_or_create(course=course, lesson_date=date(2026, 11, 2), topic="Practical workshop", defaults={"room": "302"})

        self.stdout.write(self.style.SUCCESS("Demo ready. New accounts: teacher, student, student2, student3, student4. Password: demo12345"))
