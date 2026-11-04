from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator
from django.db import models
from django.utils import timezone


class Person(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    full_name = models.CharField(max_length=120)
    email = models.EmailField(unique=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        abstract = True

    def __str__(self):
        return self.full_name


class Teacher(Person):
    teacher_id = models.AutoField(primary_key=True)

    class Meta:
        db_table = "teachers"


class Student(Person):
    student_id = models.AutoField(primary_key=True)

    class Meta:
        db_table = "students"


class Course(models.Model):
    course_id = models.AutoField(primary_key=True)
    course_code = models.CharField(max_length=20, unique=True)
    course_title = models.CharField(max_length=120)
    teacher = models.ForeignKey(Teacher, on_delete=models.PROTECT, related_name="courses")
    semester = models.CharField(max_length=20)

    class Meta:
        db_table = "courses"
        ordering = ["course_code"]

    def __str__(self):
        return f"{self.course_code} · {self.course_title}"


class Enrollment(models.Model):
    class Status(models.TextChoices):
        ACTIVE = "Active", "Active"
        WITHDRAWN = "Withdrawn", "Withdrawn"
        COMPLETED = "Completed", "Completed"

    enrollment_id = models.AutoField(primary_key=True)
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name="enrollments")
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="enrollments")
    enrolled_on = models.DateField()
    enrollment_status = models.CharField(max_length=12, choices=Status, default=Status.ACTIVE)

    class Meta:
        db_table = "enrollments"
        constraints = [
            models.UniqueConstraint(fields=["student", "course"], name="unique_student_course"),
            models.CheckConstraint(condition=models.Q(enrollment_status__in=["Active", "Withdrawn", "Completed"]), name="valid_enrollment_status"),
        ]


class Lesson(models.Model):
    lesson_id = models.AutoField(primary_key=True)
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="lessons")
    lesson_date = models.DateField()
    topic = models.CharField(max_length=150)
    room = models.CharField(max_length=30)
    check_in_opens_at = models.DateTimeField(null=True, blank=True)
    check_in_closes_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "lessons"
        ordering = ["-lesson_date", "-lesson_id"]
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(check_in_opens_at__isnull=True, check_in_closes_at__isnull=True)
                    | models.Q(
                        check_in_opens_at__isnull=False,
                        check_in_closes_at__isnull=False,
                        check_in_closes_at__gt=models.F("check_in_opens_at"),
                    )
                ),
                name="valid_check_in_window",
            ),
        ]

    @property
    def check_in_state(self):
        if not self.check_in_opens_at:
            return "closed"
        now = timezone.now()
        if now < self.check_in_opens_at:
            return "scheduled"
        return "open" if now < self.check_in_closes_at else "closed"


class AttendanceRecord(models.Model):
    class Status(models.TextChoices):
        PRESENT = "Present", "Present"
        ABSENT = "Absent", "Absent"
        LATE = "Late", "Late"

    attendance_id = models.AutoField(primary_key=True)
    enrollment = models.ForeignKey(Enrollment, on_delete=models.CASCADE, related_name="attendance_records")
    lesson = models.ForeignKey(Lesson, on_delete=models.CASCADE, related_name="attendance_records")
    status = models.CharField(max_length=10, choices=Status)
    recorded_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "attendance_records"
        constraints = [
            models.UniqueConstraint(fields=["enrollment", "lesson"], name="unique_enrollment_lesson"),
            models.CheckConstraint(condition=models.Q(status__in=["Present", "Absent", "Late"]), name="valid_attendance_status"),
        ]

    def clean(self):
        if self.enrollment_id and self.lesson_id and self.enrollment.course_id != self.lesson.course_id:
            raise ValidationError("The enrollment and lesson must belong to the same course.")

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)


class Grade(models.Model):
    enrollment = models.ForeignKey(Enrollment, on_delete=models.CASCADE, related_name="grades")
    lesson = models.ForeignKey(Lesson, on_delete=models.CASCADE, related_name="grades")
    score = models.PositiveSmallIntegerField(validators=[MaxValueValidator(100)])
    recorded_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "grades"
        constraints = [
            models.UniqueConstraint(fields=["enrollment", "lesson"], name="unique_enrollment_lesson_grade"),
            models.CheckConstraint(condition=models.Q(score__gte=0, score__lte=100), name="valid_grade_score"),
        ]

    def clean(self):
        if self.enrollment_id and self.lesson_id and self.enrollment.course_id != self.lesson.course_id:
            raise ValidationError("The enrollment and lesson must belong to the same course.")

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)
