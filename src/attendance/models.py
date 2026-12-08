from calendar import monthrange
from pathlib import Path
from uuid import uuid4

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _


def learning_upload(instance, filename):
    return f"learning/{uuid4().hex}{Path(filename).suffix.lower()}"


def fluorography_upload(instance, filename):
    return f"fluorography/{uuid4().hex}{Path(filename).suffix.lower()}"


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


class Manager(Person):
    pass


class Course(models.Model):
    course_id = models.AutoField(primary_key=True)
    course_code = models.CharField(max_length=20, unique=True)
    course_title = models.CharField(max_length=120)
    teacher = models.ForeignKey(Teacher, on_delete=models.PROTECT, related_name="courses")
    semester = models.CharField(max_length=20)
    credits = models.PositiveSmallIntegerField(default=5)

    class Meta:
        db_table = "courses"
        ordering = ["course_code"]
        constraints = [models.CheckConstraint(condition=models.Q(credits__gt=0), name="positive_course_credits")]

    def __str__(self):
        return f"{self.course_code} · {self.course_title}"


class NewsPost(models.Model):
    class Audience(models.TextChoices):
        COURSE = "course", _("Course students")
        UNIVERSITY = "university", _("Entire university")
        TEACHERS = "teachers", _("Teachers only")

    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    audience = models.CharField(max_length=10, choices=Audience)
    course = models.ForeignKey(Course, on_delete=models.CASCADE, null=True, blank=True)
    title = models.CharField(max_length=150)
    body = models.TextField(max_length=5000)
    published_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-published_at", "-pk"]
        constraints = [models.CheckConstraint(
            condition=models.Q(audience="course", course__isnull=False)
            | models.Q(audience__in=["university", "teachers"], course__isnull=True),
            name="news_audience_matches_course",
        )]


class FluorographyCertificate(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", _("Awaiting review")
        APPROVED = "approved", _("Accepted")
        RETURNED = "returned", _("Returned for correction")

    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name="fluorography_certificates")
    examined_on = models.DateField()
    document = models.FileField(upload_to=fluorography_upload)
    submitted_at = models.DateTimeField(auto_now_add=True)
    status = models.CharField(max_length=8, choices=Status, default=Status.PENDING)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    reviewed_by = models.ForeignKey(Manager, on_delete=models.SET_NULL, null=True, blank=True)
    review_note = models.CharField(max_length=500, blank=True)

    class Meta:
        ordering = ["-submitted_at", "-pk"]
        constraints = [
            models.UniqueConstraint(fields=["student"], condition=models.Q(status="pending"),
                                    name="one_pending_fluorography_per_student"),
            models.CheckConstraint(
                condition=models.Q(status="pending", reviewed_at__isnull=True, reviewed_by__isnull=True, review_note="")
                | models.Q(status="approved", reviewed_at__isnull=False)
                | (models.Q(status="returned", reviewed_at__isnull=False) & ~models.Q(review_note="")),
                name="fluorography_review_matches_status",
            ),
        ]

    @staticmethod
    def expiry_date(examined_on):
        year = examined_on.year + 1
        last_day = monthrange(year, examined_on.month)[1]
        return examined_on.replace(year=year, day=min(examined_on.day, last_day))

    @property
    def expires_on(self):
        return self.expiry_date(self.examined_on)


class CourseGradingPlan(models.Model):
    """Points out of 100. Weekly lesson points are split equally across the regular lessons."""
    course = models.OneToOneField(Course, on_delete=models.CASCADE, related_name="grading_plan")
    lessons = models.PositiveSmallIntegerField()
    midterm_one = models.PositiveSmallIntegerField(validators=[MinValueValidator(1)])
    assignments = models.PositiveSmallIntegerField()
    final_exam = models.PositiveSmallIntegerField(validators=[MinValueValidator(1)])
    videos = models.PositiveSmallIntegerField()

    class Meta:
        constraints = [models.CheckConstraint(
            condition=models.Q(
                midterm_one__gt=0, final_exam__gt=0,
                midterm_one=100 - models.F("lessons") - models.F("assignments")
                - models.F("final_exam") - models.F("videos"),
            ),
            name="course_grading_plan_totals_100",
        )]


class Enrollment(models.Model):
    class Status(models.TextChoices):
        ACTIVE = "Active", _("Active")
        WITHDRAWN = "Withdrawn", _("Withdrawn")
        COMPLETED = "Completed", _("Completed")

    enrollment_id = models.AutoField(primary_key=True)
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name="enrollments")
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="enrollments")
    enrolled_on = models.DateField()
    enrollment_status = models.CharField(max_length=12, choices=Status, default=Status.ACTIVE)
    final_score = models.PositiveSmallIntegerField(null=True, blank=True, validators=[MaxValueValidator(100)])
    midterm_one_score = models.PositiveSmallIntegerField(null=True, blank=True, validators=[MaxValueValidator(100)])
    final_exam_score = models.PositiveSmallIntegerField(null=True, blank=True, validators=[MaxValueValidator(100)])

    class Meta:
        db_table = "enrollments"
        constraints = [
            models.UniqueConstraint(fields=["student", "course"], name="unique_student_course"),
            models.CheckConstraint(condition=models.Q(enrollment_status__in=["Active", "Withdrawn", "Completed"]), name="valid_enrollment_status"),
            models.CheckConstraint(
                condition=models.Q(final_score__isnull=True) | models.Q(final_score__range=(0, 100)),
                name="valid_final_score",
            ),
            models.CheckConstraint(
                condition=models.Q(midterm_one_score__lte=100, final_exam_score__lte=100),
                name="valid_semester_component_scores",
            ),
        ]


class Lesson(models.Model):
    class Kind(models.TextChoices):
        LESSON = "lesson", _("Lesson")
        MIDTERM = "midterm", _("Midterm")
        ENDTERM = "endterm", _("Endterm")

    lesson_id = models.AutoField(primary_key=True)
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="lessons")
    lesson_date = models.DateField()
    topic = models.CharField(max_length=150)
    room = models.CharField(max_length=30)
    kind = models.CharField(max_length=10, choices=Kind, default=Kind.LESSON)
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
            models.CheckConstraint(condition=models.Q(kind__in=["lesson", "midterm", "endterm"]), name="valid_lesson_kind"),
        ]

    @property
    def check_in_state(self):
        if not self.check_in_opens_at:
            return "closed"
        now = timezone.now()
        if now < self.check_in_opens_at:
            return "scheduled"
        return "open" if now < self.check_in_closes_at else "closed"


class Schedule(models.Model):
    lesson = models.OneToOneField(Lesson, on_delete=models.CASCADE, related_name="schedule")
    starts_at = models.TimeField()
    ends_at = models.TimeField()

    class Meta:
        db_table = "schedule"
        ordering = ["lesson__lesson_date", "starts_at", "pk"]
        constraints = [
            models.CheckConstraint(condition=models.Q(ends_at__gt=models.F("starts_at")), name="valid_schedule_times"),
        ]


class AttendanceRecord(models.Model):
    class Status(models.TextChoices):
        PRESENT = "Present", _("Present")
        ABSENT = "Absent", _("Absent")
        LATE = "Late", _("Late")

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
            raise ValidationError(_("The enrollment and lesson must belong to the same course."))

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
            raise ValidationError(_("The enrollment and lesson must belong to the same course."))

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)


class AccountSettings(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="lms_settings")
    avatar = models.FileField(upload_to=learning_upload, blank=True)
    bio = models.TextField(max_length=1000, blank=True)
    group = models.CharField(max_length=60, blank=True)
    notify_assignments = models.BooleanField(default=True)
    notify_grades = models.BooleanField(default=True)
    notify_deadlines = models.BooleanField(default=True)


class VideoLecture(models.Model):
    lesson = models.OneToOneField(Lesson, on_delete=models.CASCADE, related_name="video")
    title = models.CharField(max_length=150)
    description = models.TextField(blank=True)
    file = models.FileField(upload_to=learning_upload)
    duration_seconds = models.PositiveIntegerField()

    class Meta:
        ordering = ["lesson__lesson_date", "lesson_id"]
        constraints = [models.CheckConstraint(condition=models.Q(duration_seconds__gt=0), name="positive_video_duration")]


class QuizQuestion(models.Model):
    video = models.ForeignKey(VideoLecture, on_delete=models.CASCADE, related_name="questions")
    position = models.PositiveSmallIntegerField()
    text = models.CharField(max_length=500)
    option_1 = models.CharField(max_length=300)
    option_2 = models.CharField(max_length=300)
    option_3 = models.CharField(max_length=300)
    option_4 = models.CharField(max_length=300)
    correct_option = models.PositiveSmallIntegerField(validators=[MaxValueValidator(4)])

    class Meta:
        ordering = ["position", "pk"]
        constraints = [
            models.UniqueConstraint(fields=["video", "position"], name="unique_video_question_position"),
            models.CheckConstraint(condition=models.Q(correct_option__range=(1, 4)), name="valid_quiz_answer"),
        ]


class VideoProgress(models.Model):
    enrollment = models.ForeignKey(Enrollment, on_delete=models.CASCADE, related_name="video_progress")
    video = models.ForeignKey(VideoLecture, on_delete=models.CASCADE, related_name="progress")
    watched_seconds = models.FloatField(default=0)
    last_position = models.FloatField(default=0)
    last_ping_at = models.DateTimeField(null=True, blank=True)
    watched_at = models.DateTimeField(null=True, blank=True)

    def clean(self):
        if self.enrollment_id and self.video_id and self.enrollment.course_id != self.video.lesson.course_id:
            raise ValidationError(_("The enrollment and video must belong to the same course."))

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["enrollment", "video"], name="unique_video_progress"),
            models.CheckConstraint(condition=models.Q(watched_seconds__gte=0, last_position__gte=0), name="positive_video_progress"),
        ]


class QuizAttempt(models.Model):
    enrollment = models.ForeignKey(Enrollment, on_delete=models.CASCADE, related_name="quiz_attempts")
    video = models.ForeignKey(VideoLecture, on_delete=models.CASCADE, related_name="attempts")
    correct_answers = models.PositiveSmallIntegerField()
    total_questions = models.PositiveSmallIntegerField()
    answers = models.JSONField(default=dict)
    submitted_at = models.DateTimeField(auto_now_add=True)

    def clean(self):
        if self.enrollment_id and self.video_id and self.enrollment.course_id != self.video.lesson.course_id:
            raise ValidationError(_("The enrollment and video must belong to the same course."))

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    class Meta:
        ordering = ["-submitted_at", "-pk"]
        constraints = [models.CheckConstraint(
            condition=models.Q(total_questions__gt=0, correct_answers__lte=models.F("total_questions")),
            name="valid_quiz_result",
        )]

    @property
    def passed(self):
        return self.correct_answers * 2 >= self.total_questions

    @property
    def percentage(self):
        return round(100 * self.correct_answers / self.total_questions, 1)


class Assignment(models.Model):
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="assignments")
    title = models.CharField(max_length=150)
    description = models.TextField()
    due_at = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["due_at", "pk"]


class Submission(models.Model):
    assignment = models.ForeignKey(Assignment, on_delete=models.CASCADE, related_name="submissions")
    enrollment = models.ForeignKey(Enrollment, on_delete=models.CASCADE, related_name="submissions")
    text = models.TextField(blank=True, max_length=20000)
    submitted_at = models.DateTimeField(default=timezone.now)
    score = models.PositiveSmallIntegerField(null=True, blank=True, validators=[MaxValueValidator(100)])
    feedback = models.TextField(blank=True, max_length=5000)
    reviewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["assignment", "enrollment"], name="unique_assignment_submission"),
            models.CheckConstraint(condition=models.Q(score__isnull=True) | models.Q(score__range=(0, 100)), name="valid_submission_score"),
        ]

    @property
    def status(self):
        if self.reviewed_at:
            return _("Reviewed")
        return _("Submitted late") if self.submitted_at > self.assignment.due_at else _("Submitted")

    def clean(self):
        if self.enrollment_id and self.assignment_id and self.enrollment.course_id != self.assignment.course_id:
            raise ValidationError(_("The enrollment and assignment must belong to the same course."))

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)


class LearningFile(models.Model):
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="resources")
    assignment = models.ForeignKey(Assignment, null=True, blank=True, on_delete=models.CASCADE, related_name="attachments")
    submission = models.ForeignKey(Submission, null=True, blank=True, on_delete=models.CASCADE, related_name="attachments")
    title = models.CharField(max_length=150)
    original_name = models.CharField(max_length=255)
    file = models.FileField(upload_to=learning_upload)
    uploaded_at = models.DateTimeField(auto_now_add=True)

    def clean(self):
        if self.assignment_id and self.assignment.course_id != self.course_id:
            raise ValidationError(_("The file and assignment must belong to the same course."))
        if self.submission_id and self.submission.assignment.course_id != self.course_id:
            raise ValidationError(_("The file and submission must belong to the same course."))

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)

    class Meta:
        ordering = ["-uploaded_at", "-pk"]
        constraints = [models.CheckConstraint(
            condition=models.Q(assignment__isnull=True) | models.Q(submission__isnull=True), name="one_file_parent",
        )]


class Notification(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="lms_notifications")
    text = models.CharField(max_length=300)
    url = models.CharField(max_length=200)
    created_at = models.DateTimeField(auto_now_add=True)
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-pk"]
