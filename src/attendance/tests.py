from datetime import date, time, timedelta
from decimal import Decimal
from secrets import token_urlsafe
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from .models import AttendanceRecord, Course, CourseGradingPlan, Enrollment, Grade, Lesson, Schedule, Student, Teacher

TEST_PASSWORD = token_urlsafe(12)
NEW_PASSWORD = token_urlsafe(12)


class AttendanceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.teacher_user = get_user_model().objects.create_user("teacher", password=TEST_PASSWORD)
        cls.teacher = Teacher.objects.create(user=cls.teacher_user, full_name="Учитель", email="t@example.com")
        cls.other_teacher = Teacher.objects.create(
            user=get_user_model().objects.create_user("other-teacher"), full_name="Другой учитель", email="ot@example.com",
        )
        cls.course = Course.objects.create(course_code="BIS", course_title="Информатика", teacher=cls.teacher, semester="Осень")
        cls.other_course = Course.objects.create(course_code="OTHER", course_title="Другой курс", teacher=cls.other_teacher, semester="Осень")
        cls.lesson = Lesson.objects.create(course=cls.course, lesson_date=date(2026, 11, 2), topic="Связи", room="302")
        cls.other_lesson = Lesson.objects.create(course=cls.other_course, lesson_date=date(2026, 11, 2), topic="Чужая тема", room="204")
        cls.student_user = get_user_model().objects.create_user("student", password=TEST_PASSWORD)
        cls.student = Student.objects.create(user=cls.student_user, full_name="Первый ученик", email="s@example.com")
        cls.other_student = Student.objects.create(
            user=get_user_model().objects.create_user("other-student"), full_name="Второй ученик", email="os@example.com",
        )
        cls.enrollment = Enrollment.objects.create(student=cls.student, course=cls.course, enrolled_on=date(2026, 9, 1))
        cls.other_enrollment = Enrollment.objects.create(student=cls.other_student, course=cls.course, enrolled_on=date(2026, 9, 1))
        cls.url = reverse("lesson_attendance", args=[cls.lesson.pk])
        cls.window_url = reverse("lesson_check_in", args=[cls.lesson.pk])

    def marks(self, first="Present", second="Late"):
        return {f"attendance_{self.enrollment.pk}": first, f"attendance_{self.other_enrollment.pk}": second}

    def login_teacher(self):
        self.client.force_login(self.teacher_user)

    def test_login_and_logout(self):
        self.assertContains(self.client.get("/"), "Everything in one place")
        self.assertRedirects(self.client.get(reverse("dashboard")), "/login/?next=/cabinet/")
        response = self.client.post("/login/", {"username": "teacher", "password": TEST_PASSWORD})
        self.assertRedirects(response, reverse("dashboard"))
        self.assertEqual(self.client.get("/logout/").status_code, 405)
        self.assertRedirects(self.client.post("/logout/"), "/login/")

    def test_missing_marks_are_not_absences(self):
        self.login_teacher()
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["stats"]["unmarked"], 2)
        self.assertEqual(response.context["stats"]["absent"], 0)
        self.assertEqual(AttendanceRecord.objects.count(), 0)

    def test_teacher_saves_updates_and_clears_marks(self):
        self.login_teacher()
        self.assertRedirects(self.client.post(self.url, self.marks()), self.url)
        self.assertEqual(AttendanceRecord.objects.count(), 2)
        self.assertRedirects(self.client.post(self.url, self.marks("Absent", "")), self.url)
        self.assertEqual(AttendanceRecord.objects.count(), 1)
        self.assertEqual(AttendanceRecord.objects.get().status, "Absent")
        self.assertEqual(self.client.get(self.url).context["stats"]["unmarked"], 1)

    def test_invalid_submission_leaves_all_marks_unchanged(self):
        self.login_teacher()
        self.client.post(self.url, self.marks())
        response = self.client.post(self.url, self.marks("Absent", "INVALID"))
        self.assertEqual(response.status_code, 400)
        self.assertEqual(AttendanceRecord.objects.get(enrollment=self.enrollment).status, "Present")

    def test_incomplete_submission_cannot_partially_save(self):
        self.login_teacher()
        response = self.client.post(self.url, {f"attendance_{self.enrollment.pk}": "Present"})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(AttendanceRecord.objects.count(), 0)

    def test_forged_enrollment_rejected(self):
        self.login_teacher()
        response = self.client.post(self.url, {**self.marks(), "attendance_99999": "Absent"})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(AttendanceRecord.objects.count(), 0)

    def test_teacher_cannot_access_other_course(self):
        self.login_teacher()
        url = reverse("lesson_attendance", args=[self.other_lesson.pk])
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.post(url, {}).status_code, 404)
        self.assertEqual(self.client.get(reverse("attendance"), {"course": self.other_course.pk}).status_code, 404)

    def test_student_can_only_see_own_marks(self):
        AttendanceRecord.objects.create(enrollment=self.enrollment, lesson=self.lesson, status="Present")
        AttendanceRecord.objects.create(enrollment=self.other_enrollment, lesson=self.lesson, status="Absent")
        self.client.force_login(self.student_user)
        response = self.client.get(reverse("attendance"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["stats"]["present"], 1)
        self.assertEqual(response.context["stats"]["absent"], 0)
        self.assertNotContains(response, "Второй ученик")
        self.assertNotContains(response, "Чужая тема")
        self.assertEqual(self.client.get(reverse("attendance"), {"course": self.other_course.pk}).status_code, 404)

    def test_student_cannot_open_or_modify_teacher_journal(self):
        self.client.force_login(self.student_user)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.assertEqual(self.client.post(self.url, self.marks()).status_code, 403)
        self.assertEqual(AttendanceRecord.objects.count(), 0)

    def test_withdrawn_students_are_excluded(self):
        self.other_enrollment.enrollment_status = "Withdrawn"
        self.other_enrollment.save()
        self.login_teacher()
        self.assertEqual(len(self.client.get(self.url).context["rows"]), 1)
        response = self.client.post(self.url, {f"attendance_{self.enrollment.pk}": "Present"})
        self.assertEqual(response.status_code, 302)

    def test_enrollment_and_lesson_must_have_same_course(self):
        with self.assertRaises(ValidationError):
            AttendanceRecord.objects.create(enrollment=self.enrollment, lesson=self.other_lesson, status="Present")

    def test_database_rejects_duplicate_enrollment(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Enrollment.objects.create(student=self.student, course=self.course, enrolled_on=date(2026, 9, 1))

    def test_database_rejects_duplicate_mark_and_invalid_status(self):
        AttendanceRecord.objects.create(enrollment=self.enrollment, lesson=self.lesson, status="Present")
        with self.assertRaises(IntegrityError), transaction.atomic():
            AttendanceRecord.objects.bulk_create([AttendanceRecord(enrollment=self.enrollment, lesson=self.lesson, status="Late")])
        with self.assertRaises(IntegrityError), transaction.atomic():
            AttendanceRecord.objects.filter(enrollment=self.enrollment).update(status="Invalid")

    def test_mid_save_failure_rolls_back_transaction(self):
        self.login_teacher()
        original = AttendanceRecord.objects.update_or_create
        calls = 0

        def fail_second(*args, **kwargs):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise IntegrityError("Simulated database failure")
            return original(*args, **kwargs)

        with patch.object(AttendanceRecord.objects, "update_or_create", side_effect=fail_second):
            with self.assertRaises(IntegrityError):
                self.client.post(self.url, self.marks())
        self.assertEqual(AttendanceRecord.objects.count(), 0)

    def test_csrf_is_required_to_save(self):
        from django.test import Client

        client = Client(enforce_csrf_checks=True)
        client.force_login(self.teacher_user)
        self.assertEqual(client.post(self.url, self.marks()).status_code, 403)

    def open_window(self, lesson=None, offset=-1, minutes=10):
        lesson = lesson or self.lesson
        lesson.check_in_opens_at = timezone.now() + timedelta(minutes=offset)
        lesson.check_in_closes_at = lesson.check_in_opens_at + timedelta(minutes=minutes)
        lesson.save()
        return reverse("student_check_in", args=[lesson.pk])

    def test_teacher_can_open_window_immediately(self):
        self.login_teacher()
        before = timezone.now()
        self.assertRedirects(self.client.post(self.window_url, {"action": "open_check_in", "duration": 7}), self.window_url)
        self.lesson.refresh_from_db()
        self.assertGreaterEqual(self.lesson.check_in_opens_at, before)
        self.assertEqual(self.lesson.check_in_closes_at - self.lesson.check_in_opens_at, timedelta(minutes=7))
        self.assertEqual(self.lesson.check_in_state, "open")

    def test_teacher_can_schedule_in_local_time(self):
        self.login_teacher()
        start = (timezone.localtime() + timedelta(hours=2)).replace(second=0, microsecond=0)
        self.assertRedirects(self.client.post(self.window_url, {
            "action": "open_check_in", "duration": 15, "starts_at": start.strftime("%Y-%m-%dT%H:%M"),
        }), self.window_url)
        self.lesson.refresh_from_db()
        self.assertEqual(self.lesson.check_in_opens_at, start)
        self.assertEqual(self.lesson.check_in_state, "scheduled")

    def test_invalid_window_does_not_change_existing_schedule(self):
        self.open_window()
        original = self.lesson.check_in_closes_at
        self.login_teacher()
        for duration in ("", "0", "-1", "241", "abc", "1.5"):
            with self.subTest(duration=duration):
                response = self.client.post(self.window_url, {"action": "open_check_in", "duration": duration})
                self.assertEqual(response.status_code, 200)
                self.assertTrue(response.context["window_form"].errors)
                self.lesson.refresh_from_db()
                self.assertEqual(self.lesson.check_in_closes_at, original)
        for starts_at in ("invalid", "2020-01-01T12:00"):
            response = self.client.post(self.window_url, {"action": "open_check_in", "duration": 10, "starts_at": starts_at})
            self.assertTrue(response.context["window_form"].errors)
            self.lesson.refresh_from_db()
            self.assertEqual(self.lesson.check_in_closes_at, original)

    def test_close_or_cancel_window_preserves_attendance(self):
        self.login_teacher()
        AttendanceRecord.objects.create(enrollment=self.enrollment, lesson=self.lesson, status="Present")
        for offset in (-1, 20):
            self.open_window(offset=offset)
            self.assertRedirects(self.client.post(self.window_url, {"action": "close_check_in"}), self.window_url)
            self.lesson.refresh_from_db()
            self.assertEqual(self.lesson.check_in_state, "closed")
            self.assertIsNone(self.lesson.check_in_opens_at)
            self.assertEqual(AttendanceRecord.objects.get().status, "Present")

    def test_active_student_checks_in_once_and_only_for_self(self):
        url = self.open_window()
        self.client.force_login(self.student_user)
        response = self.client.get(reverse("check_in"))
        self.assertTrue(response.context["windows"][0]["can_check_in"])
        self.assertContains(response, "Mark as present")
        for _ in range(2):
            self.assertRedirects(self.client.post(url, {
                "enrollment": self.other_enrollment.pk, "status": "Absent",
            }), reverse("check_in") + f"?course={self.course.pk}")
        mark = AttendanceRecord.objects.get()
        self.assertEqual(mark.enrollment_id, self.enrollment.pk)
        self.assertEqual(mark.status, "Present")
        self.assertFalse(self.client.get(reverse("check_in")).context["windows"][0]["can_check_in"])

    def test_check_in_rejected_before_start_at_deadline_and_after_expiry(self):
        url = self.open_window(offset=10)
        self.client.force_login(self.student_user)
        for now in (
            self.lesson.check_in_opens_at - timedelta(microseconds=1),
            self.lesson.check_in_closes_at,
            self.lesson.check_in_closes_at + timedelta(minutes=1),
        ):
            with self.subTest(now=now), patch("attendance.views.timezone.now", return_value=now):
                self.assertRedirects(self.client.post(url), reverse("check_in") + f"?course={self.course.pk}")
                self.assertEqual(AttendanceRecord.objects.count(), 0)
        with patch("attendance.views.timezone.now", return_value=self.lesson.check_in_opens_at):
            self.assertRedirects(self.client.post(url), reverse("check_in") + f"?course={self.course.pk}")
        self.assertEqual(AttendanceRecord.objects.get().status, "Present")

    def test_student_cannot_check_in_after_teacher_closes_window(self):
        url = self.open_window()
        self.login_teacher()
        self.client.post(self.window_url, {"action": "close_check_in"})
        self.client.force_login(self.student_user)
        self.assertRedirects(self.client.post(url), reverse("check_in") + f"?course={self.course.pk}")
        self.assertEqual(AttendanceRecord.objects.count(), 0)

    def test_student_cannot_check_in_without_a_window(self):
        self.client.force_login(self.student_user)
        self.assertRedirects(self.client.post(reverse("student_check_in", args=[self.lesson.pk])), reverse("check_in") + f"?course={self.course.pk}")
        self.assertEqual(AttendanceRecord.objects.count(), 0)

    def test_student_cannot_check_in_for_unenrolled_or_inactive_courses(self):
        foreign_url = self.open_window(self.other_lesson)
        own_url = self.open_window()
        self.client.force_login(self.student_user)
        self.assertEqual(self.client.post(foreign_url).status_code, 404)
        for status in ("Withdrawn", "Completed"):
            self.enrollment.enrollment_status = status
            self.enrollment.save()
            self.assertEqual(self.client.post(own_url).status_code, 404)
            self.assertEqual(self.client.get(reverse("check_in")).context["windows"], [])
        self.assertEqual(AttendanceRecord.objects.count(), 0)

    def test_student_check_in_cannot_replace_teacher_mark(self):
        url = self.open_window()
        self.client.force_login(self.student_user)
        for status in ("Absent", "Late"):
            mark, _ = AttendanceRecord.objects.update_or_create(
                enrollment=self.enrollment, lesson=self.lesson, defaults={"status": status},
            )
            self.assertRedirects(self.client.post(url), reverse("check_in") + f"?course={self.course.pk}")
            mark.refresh_from_db()
            self.assertEqual(mark.status, status)

    def test_teacher_can_manually_correct_self_check_in(self):
        url = self.open_window()
        self.client.force_login(self.student_user)
        self.client.post(url)
        self.login_teacher()
        self.assertRedirects(self.client.post(self.url, self.marks("Late", "")), self.url)
        self.assertEqual(AttendanceRecord.objects.get().status, "Late")

    def test_stale_roster_cannot_erase_new_self_check_in(self):
        self.login_teacher()
        url = self.open_window()
        revision = self.client.get(self.url).context["revision"]
        self.client.force_login(self.student_user)
        self.client.post(url)
        self.login_teacher()
        response = self.client.post(self.url, {**self.marks("", ""), "revision": revision})
        self.assertEqual(response.status_code, 409)
        self.assertContains(response, "Attendance changed while you were editing", status_code=409)
        self.assertEqual(AttendanceRecord.objects.get().status, "Present")

    def test_check_in_permissions_methods_and_csrf(self):
        from django.test import Client

        url = self.open_window()
        self.assertEqual(self.client.post(url).status_code, 302)
        self.login_teacher()
        self.assertEqual(self.client.post(url).status_code, 403)
        self.client.force_login(self.student_user)
        self.assertEqual(self.client.get(url).status_code, 405)
        self.assertEqual(self.client.post(self.window_url, {"action": "open_check_in", "duration": 10}).status_code, 403)
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.student_user)
        self.assertEqual(client.post(url).status_code, 403)
        client.force_login(self.teacher_user)
        self.assertEqual(client.post(self.window_url, {"action": "open_check_in", "duration": 10}).status_code, 403)
        self.assertEqual(client.post(self.window_url, {"action": "close_check_in"}).status_code, 403)

    def test_teacher_cannot_manage_another_teachers_window(self):
        self.login_teacher()
        url = reverse("lesson_check_in", args=[self.other_lesson.pk])
        for action in ("open_check_in", "close_check_in"):
            self.assertEqual(self.client.post(url, {"action": action, "duration": 10}).status_code, 404)

    def test_scheduled_window_is_visible_only_to_its_course(self):
        self.open_window(offset=10)
        self.open_window(self.other_lesson)
        self.client.force_login(self.student_user)
        response = self.client.get(reverse("check_in"))
        self.assertEqual(len(response.context["windows"]), 1)
        self.assertEqual(response.context["windows"][0]["state"], "scheduled")
        self.assertNotContains(response, "Mark as present")

    def test_database_rejects_invalid_check_in_windows(self):
        now = timezone.now()
        for start, end in ((now, None), (None, now), (now, now), (now, now - timedelta(seconds=1))):
            with self.subTest(start=start, end=end), self.assertRaises(IntegrityError), transaction.atomic():
                Lesson.objects.filter(pk=self.lesson.pk).update(check_in_opens_at=start, check_in_closes_at=end)


class JournalTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        AttendanceTests.setUpTestData.__func__(cls)
        cls.journal_url = reverse("journal")
        cls.grades_url = reverse("lesson_grades", args=[cls.lesson.pk])

    def grade_payload(self, first="20", second="0"):
        response = self.client.get(self.grades_url)
        return {"revision": response.context["grade_revision"],
                f"grade_{self.enrollment.pk}": first, f"grade_{self.other_enrollment.pk}": second}

    def test_journal_requires_login_and_is_read_only(self):
        self.assertEqual(self.client.get(self.journal_url).status_code, 302)
        self.client.force_login(self.student_user)
        self.assertEqual(self.client.post(self.journal_url).status_code, 405)

    def test_student_sees_only_own_journal_even_with_forged_student_parameter(self):
        Grade.objects.create(enrollment=self.enrollment, lesson=self.lesson, score=71)
        Grade.objects.create(enrollment=self.other_enrollment, lesson=self.lesson, score=99)
        AttendanceRecord.objects.create(enrollment=self.enrollment, lesson=self.lesson, status="Late")
        self.client.force_login(self.student_user)
        response = self.client.get(self.journal_url, {"course": self.course.pk, "student": self.other_student.pk})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context["journal_rows"]), 1)
        row = response.context["journal_rows"][0]
        self.assertEqual(row["enrollment"].student, self.student)
        self.assertEqual(row["cells"][0]["score"], 71)
        self.assertEqual(row["cells"][0]["status"], "Late")
        self.assertNotContains(response, self.other_student.full_name)
        self.assertNotContains(response, self.other_course.course_title)
        self.assertEqual(self.client.get(self.journal_url, {"course": self.other_course.pk}).status_code, 404)

    def test_teacher_can_view_course_and_individual_student_but_not_other_courses(self):
        self.client.force_login(self.teacher_user)
        response = self.client.get(self.journal_url)
        self.assertEqual(len(response.context["journal_rows"]), 2)
        self.assertContains(response, "Students")
        response = self.client.get(self.journal_url, {"course": self.course.pk, "student": self.student.pk})
        self.assertTrue(response.context["personal_journal"])
        self.assertEqual(len(response.context["journal_rows"]), 1)
        self.assertContains(response, self.student.full_name)
        self.assertNotContains(response, "Save grades")
        for params in ({"course": self.other_course.pk}, {"course": self.course.pk, "student": 99999}):
            self.assertEqual(self.client.get(self.journal_url, params).status_code, 404)

    def test_invalid_journal_ids_return_not_found(self):
        self.client.force_login(self.teacher_user)
        for params in ({"course": "invalid"}, {"student": "invalid"}):
            self.assertEqual(self.client.get(self.journal_url, params).status_code, 404)

    def test_points_include_zero_and_exclude_ungraded_lessons(self):
        second = Lesson.objects.create(course=self.course, lesson_date=date(2026, 11, 3), topic="Second", room="1")
        Lesson.objects.create(course=self.course, lesson_date=date(2026, 11, 4), topic="Ungraded", room="1")
        Grade.objects.create(enrollment=self.enrollment, lesson=self.lesson, score=8)
        Grade.objects.create(enrollment=self.enrollment, lesson=second, score=0)
        self.client.force_login(self.student_user)
        row = self.client.get(self.journal_url).context["journal_rows"][0]
        # Three weekly lessons share the suggested 26 lesson points: 8 points each.
        self.assertEqual([cell["limit"] for cell in row["cells"]], [8, 8, 8])
        self.assertEqual((row["earned"], row["possible"], row["graded"]), (8, 16, 2))
        Grade.objects.filter(score=8).delete()
        self.assertEqual(self.client.get(self.journal_url).context["journal_rows"][0]["earned"], 0)
        Grade.objects.all().delete()
        self.assertIsNone(self.client.get(self.journal_url).context["journal_rows"][0]["earned"])
        self.assertContains(self.client.get(self.journal_url), "<strong>—</strong>", html=True)

    def test_choosing_a_lesson_shows_only_that_lesson(self):
        second = Lesson.objects.create(course=self.course, lesson_date=date(2026, 11, 9), topic="Second week", room="1")
        for user in (self.student_user, self.teacher_user):
            self.client.force_login(user)
            response = self.client.get(self.journal_url, {"course": self.course.pk, "lesson": second.pk})
            self.assertEqual([lesson.pk for lesson in response.context["shown_lessons"]], [second.pk])
            self.assertEqual(len(response.context["lessons"]), 2)
            self.assertTrue(all(len(row["cells"]) == 1 for row in response.context["journal_rows"]))
            self.assertEqual(self.client.get(self.journal_url, {"course": self.course.pk, "lesson": self.other_lesson.pk}).status_code, 404)

    def test_teacher_creates_updates_and_clears_scores_without_changing_attendance(self):
        self.client.force_login(self.teacher_user)
        AttendanceRecord.objects.create(enrollment=self.enrollment, lesson=self.lesson, status="Absent")
        for first, second in (("20", "0"), ("26", "15"), ("", "")):
            response = self.client.post(self.grades_url, self.grade_payload(first, second))
            self.assertRedirects(response, self.grades_url)
            if first:
                self.assertEqual(Grade.objects.get(enrollment=self.enrollment).score, int(first))
                self.assertEqual(Grade.objects.get(enrollment=self.other_enrollment).score, int(second))
            else:
                self.assertEqual(Grade.objects.count(), 0)
        self.assertEqual(AttendanceRecord.objects.get().status, "Absent")

    def test_invalid_scores_do_not_partially_save_and_remain_visible(self):
        self.client.force_login(self.teacher_user)
        Grade.objects.create(enrollment=self.enrollment, lesson=self.lesson, score=6)
        for invalid in ("27", "-1", "1.5", "text"):
            with self.subTest(score=invalid):
                response = self.client.post(self.grades_url, self.grade_payload("20", invalid))
                self.assertEqual(response.status_code, 400)
                self.assertEqual(Grade.objects.get().score, 6)
                self.assertContains(response, "data-unsaved", status_code=400)
                fields = response.context["grade_rows"]
                self.assertTrue(any(row["field"].errors for row in fields))
                self.assertEqual(next(row["field"].value() for row in fields if row["enrollment"] == self.enrollment), "20")

    def test_incomplete_forged_and_duplicate_fields_are_rejected(self):
        self.client.force_login(self.teacher_user)
        payload = self.grade_payload()
        incomplete = payload.copy()
        del incomplete[f"grade_{self.enrollment.pk}"]
        for data in (incomplete, {**payload, "grade_99999": "70"},
                     {**payload, f"grade_{self.enrollment.pk}": ["50", "80"]}):
            self.assertEqual(self.client.post(self.grades_url, data).status_code, 400)
            self.assertEqual(Grade.objects.count(), 0)

    def test_stale_or_missing_revision_cannot_overwrite_grades(self):
        self.client.force_login(self.teacher_user)
        stale = self.grade_payload()
        Grade.objects.create(enrollment=self.enrollment, lesson=self.lesson, score=6)
        for payload in (stale, {f"grade_{self.enrollment.pk}": "9", f"grade_{self.other_enrollment.pk}": ""}):
            self.assertEqual(self.client.post(self.grades_url, payload).status_code, 409)
            self.assertEqual(Grade.objects.get().score, 6)

    def test_only_course_teacher_can_write_grades_and_post_and_csrf_are_required(self):
        from django.test import Client

        self.client.force_login(self.student_user)
        self.assertEqual(self.client.post(self.grades_url, {}).status_code, 403)
        self.client.force_login(self.other_teacher.user)
        self.assertEqual(self.client.post(self.grades_url, {}).status_code, 404)
        self.client.force_login(self.teacher_user)
        self.assertEqual(self.client.get(self.grades_url).status_code, 200)
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.teacher_user)
        self.assertEqual(csrf_client.post(self.grades_url, self.grade_payload()).status_code, 403)
        self.assertEqual(Grade.objects.count(), 0)

    def test_inactive_students_keep_history_but_cannot_be_graded(self):
        Grade.objects.create(enrollment=self.other_enrollment, lesson=self.lesson, score=9)
        self.client.force_login(self.teacher_user)
        stale = self.grade_payload()
        self.other_enrollment.enrollment_status = "Completed"
        self.other_enrollment.save()
        self.assertEqual(self.client.post(self.grades_url, stale).status_code, 400)
        self.assertEqual(len(self.client.get(self.grades_url).context["grade_rows"]), 1)
        response = self.client.get(self.journal_url)
        self.assertEqual(len(response.context["journal_rows"]), 2)
        self.assertContains(response, "Completed")

    def test_grade_model_validates_course_and_range_and_database_enforces_constraints(self):
        for lesson, score in ((self.other_lesson, 50), (self.lesson, 101), (self.lesson, -1)):
            with self.subTest(lesson=lesson, score=score), self.assertRaises(ValidationError):
                Grade.objects.create(enrollment=self.enrollment, lesson=lesson, score=score)
        grade = Grade.objects.create(enrollment=self.enrollment, lesson=self.lesson, score=0)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Grade.objects.bulk_create([Grade(enrollment=self.enrollment, lesson=self.lesson, score=30)])
        for score in (-1, 101):
            with self.subTest(score=score), self.assertRaises(IntegrityError), transaction.atomic():
                Grade.objects.filter(pk=grade.pk).update(score=score)

    def test_grading_failure_rolls_back_all_students(self):
        self.client.force_login(self.teacher_user)
        payload = self.grade_payload()
        original = Grade.objects.update_or_create
        calls = 0

        def fail_second(*args, **kwargs):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise IntegrityError("Simulated database failure")
            return original(*args, **kwargs)

        with patch.object(Grade.objects, "update_or_create", side_effect=fail_second):
            with self.assertRaises(IntegrityError):
                self.client.post(self.grades_url, payload)
        self.assertEqual(Grade.objects.count(), 0)

    def test_empty_courses_and_no_courses_render_for_both_roles(self):
        self.client.force_login(self.teacher_user)
        Lesson.objects.filter(course=self.course).delete()
        self.assertContains(self.client.get(self.journal_url), "There are no lessons")
        Enrollment.objects.filter(course=self.course).delete()
        self.assertContains(self.client.get(self.journal_url), "No students enrolled")
        self.client.force_login(self.student_user)
        self.assertContains(self.client.get(self.journal_url), "No courses yet")
        self.client.force_login(self.teacher_user)
        self.course.delete()
        self.assertContains(self.client.get(self.journal_url), "No courses yet")


class PageSeparationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        AttendanceTests.setUpTestData.__func__(cls)

    def test_teacher_pages_have_only_their_own_editor(self):
        self.client.force_login(self.teacher_user)
        pages = (("lesson_attendance", "attendance-form"), ("lesson_check_in", "window-form"), ("lesson_grades", "grades"))
        for route, editor in pages:
            response = self.client.get(reverse(route, args=[self.lesson.pk]))
            self.assertEqual(response.status_code, 200)
            self.assertContains(response, f'id="{editor}"')
            for _, other in pages:
                if other != editor:
                    self.assertNotContains(response, f'id="{other}"')
            self.assertNotContains(response, "A space for every student")
            self.assertNotContains(response, "YOUR LEARNING WORKSPACE")
        response = self.client.post(self.url, {"action": "open_check_in", "duration": 10})
        self.assertEqual(response.status_code, 400)
        self.lesson.refresh_from_db()
        self.assertIsNone(self.lesson.check_in_opens_at)

    def test_sections_wait_for_the_teacher_to_choose_a_lesson(self):
        self.client.force_login(self.teacher_user)
        second = Lesson.objects.create(course=self.course, lesson_date=date(2026, 11, 3), topic="Second", room="1")
        for entry, detail in (("attendance", "lesson_attendance"), ("check_in", "lesson_check_in"), ("grades", "lesson_grades")):
            response = self.client.get(reverse(entry), {"course": self.course.pk})
            self.assertEqual(response.status_code, 200)
            self.assertContains(response, "Choose a lesson")
            self.assertIsNone(response.context["lesson"])
            self.assertRedirects(self.client.get(reverse(entry), {"course": self.course.pk, "lesson": second.pk}),
                                 reverse(detail, args=[second.pk]))
            response = self.client.get(reverse(detail, args=[self.lesson.pk]))
            for target in ("lesson_attendance", "lesson_check_in", "lesson_grades"):
                self.assertContains(response, f'href="{reverse(target, args=[self.lesson.pk])}"')
            # The sidebar keeps the course but never opens a lesson by itself.
            self.assertContains(response, f'href="{reverse(entry)}?course={self.course.pk}"')
        response = self.client.get(reverse("attendance"), {"course": self.course.pk, "date": second.lesson_date.isoformat()})
        self.assertRedirects(response, reverse("lesson_attendance", args=[second.pk]))
        response = self.client.get(reverse("attendance"), {"course": self.course.pk, "date": "2026-11-20"})
        self.assertContains(response, "There is no lesson on")

    def test_student_check_in_is_separate_from_attendance_and_journal(self):
        self.lesson.check_in_opens_at = timezone.now() - timedelta(minutes=1)
        self.lesson.check_in_closes_at = timezone.now() + timedelta(minutes=10)
        self.lesson.save()
        self.client.force_login(self.student_user)
        check_in = self.client.get(reverse("check_in"))
        self.assertContains(check_in, "Mark as present")
        self.assertNotContains(check_in, "Attendance history")
        for route in ("attendance", "journal"):
            response = self.client.get(reverse(route))
            self.assertEqual(response.status_code, 200)
            self.assertNotContains(response, "Mark as present")
            self.assertNotContains(response, "Save grades")
            self.assertNotContains(response, 'data-edit-form')
        self.assertNotContains(check_in, 'href="/grades/')
        self.assertEqual(self.client.get(reverse("grades")).status_code, 403)

    def test_new_pages_preserve_course_ownership(self):
        self.client.force_login(self.teacher_user)
        for route in ("lesson_check_in", "lesson_grades"):
            url = reverse(route, args=[self.other_lesson.pk])
            self.assertEqual(self.client.get(url).status_code, 404)
            self.assertEqual(self.client.post(url, {}).status_code, 404)
        for route in ("attendance", "check_in", "grades"):
            self.assertEqual(self.client.get(reverse(route), {"course": self.other_course.pk}).status_code, 404)
            self.assertEqual(self.client.get(reverse(route), {"lesson": self.other_lesson.pk}).status_code, 404)
        self.client.force_login(self.student_user)
        self.assertEqual(self.client.get(self.window_url).status_code, 403)
        self.assertEqual(self.client.get(reverse("lesson_grades", args=[self.lesson.pk])).status_code, 403)
        for route in ("attendance", "check_in", "journal"):
            self.assertEqual(self.client.get(reverse(route), {"course": self.other_course.pk}).status_code, 404)

    def test_module_empty_states_and_invalid_selections(self):
        self.client.force_login(self.teacher_user)
        for route in ("attendance", "check_in", "grades", "journal"):
            self.assertEqual(self.client.get(reverse(route), {"course": "wrong"}).status_code, 404)
        Lesson.objects.filter(course=self.course).delete()
        for route in ("attendance", "check_in", "grades"):
            self.assertContains(self.client.get(reverse(route)), "No lessons yet")
        self.course.delete()
        for route in ("attendance", "check_in", "grades", "journal"):
            self.assertContains(self.client.get(reverse(route)), "No courses yet")


class DemoDataTests(TestCase):
    @patch("attendance.management.commands.seed_demo.timezone.localdate", return_value=date(2026, 11, 12))
    def test_each_demo_course_has_fifteen_weekly_lessons_with_midterm_and_endterm(self, localdate):
        call_command("seed_demo", verbosity=0)
        for code, weekday, starts_at, room in (("BIS101", 1, time(10), "302"), ("DB102", 3, time(11), "204")):
            course = Course.objects.get(course_code=code)
            lessons = list(course.lessons.order_by("lesson_date").select_related("schedule"))
            self.assertEqual(len(lessons), 15)
            self.assertEqual(lessons[0].lesson_date, date(2026, 9, 7) + timedelta(days=weekday))
            self.assertTrue(all(lesson.lesson_date.weekday() == weekday for lesson in lessons))
            self.assertEqual([b.lesson_date - a.lesson_date for a, b in zip(lessons, lessons[1:])], [timedelta(weeks=1)] * 14)
            self.assertEqual([lesson.kind for lesson in lessons].count("lesson"), 13)
            self.assertEqual(lessons[7].kind, "midterm")
            self.assertEqual(lessons[14].kind, "endterm")
            self.assertTrue(all(lesson.schedule.starts_at == starts_at and lesson.room == room for lesson in lessons))
            plan = course.grading_plan
            self.assertEqual(plan.lessons % 13, 0)
            self.assertEqual(plan.lessons + plan.midterm_one + plan.final_exam + plan.assignments + plan.videos, 100)
            future = course.lessons.filter(lesson_date__gte=date(2026, 11, 12))
            self.assertFalse(AttendanceRecord.objects.filter(lesson__in=future).exists())
            self.assertFalse(Grade.objects.filter(lesson__in=future).exists())
            past = course.lessons.filter(lesson_date__lt=date(2026, 11, 12), kind="lesson")
            self.assertTrue(AttendanceRecord.objects.filter(lesson__in=past).exists())
            self.assertFalse(Grade.objects.filter(lesson__in=past, score__gt=plan.lessons // 13).exists())
        self.assertEqual(Lesson.objects.filter(course__course_code__in=["BIS101", "DB102"]).count(), 30)

    @patch("attendance.management.commands.seed_demo.timezone.localdate", return_value=date(2026, 11, 12))
    def test_transcript_shows_a_gpa_trend_by_semester(self, localdate):
        call_command("seed_demo", verbosity=0)
        self.client.force_login(get_user_model().objects.get(username="student"))
        response = self.client.get(reverse("transcript"))
        self.assertEqual([semester["name"] for semester in response.context["semesters"]],
                         ["Spring 2025", "Fall 2025", "Spring 2026", "Fall 2026"])
        points = response.context["trend"]["points"]
        self.assertEqual([point["label"] for point in points], ["Spring 2025", "Fall 2025", "Spring 2026", "Fall 2026"])
        self.assertEqual([point["in_progress"] for point in points], [False, False, False, True])
        self.assertIsNotNone(response.context["gpa"])
        dashboard = self.client.get(reverse("dashboard"))
        self.assertEqual([card["enrollment"].course.course_code for card in dashboard.context["course_cards"]], ["BIS101", "DB102"])
        self.assertEqual(len(dashboard.context["trend"]["points"]), 4)

    def test_old_demo_layout_is_replaced_once(self):
        teacher = Teacher.objects.create(user=get_user_model().objects.create_user("teacher"), full_name="Aliya Seitova",
                                         email="teacher@example.com")
        course = Course.objects.create(course_code="BIS101", course_title="Information Systems", teacher=teacher,
                                       semester="Fall 2026")
        for offset in range(30):
            course.lessons.create(lesson_date=date(2026, 10, 19) + timedelta(days=offset), topic="Old", room="302")
        call_command("seed_demo", verbosity=0)
        self.assertEqual(course.lessons.count(), 15)
        self.assertFalse(course.lessons.filter(topic="Old").exists())
        ids = set(course.lessons.values_list("pk", flat=True))
        call_command("seed_demo", verbosity=0)
        self.assertEqual(ids, set(course.lessons.values_list("pk", flat=True)))

    @patch("attendance.management.commands.seed_demo.timezone.localdate", return_value=date(2026, 11, 12))
    def test_repeated_seed_preserves_marks_and_passwords(self, localdate):
        call_command("seed_demo", verbosity=0)
        lesson = Lesson.objects.filter(course__course_code="BIS101").first()
        enrollment = Enrollment.objects.filter(course=lesson.course).first()
        mark = AttendanceRecord.objects.create(enrollment=enrollment, lesson=lesson, status="Absent")
        grade = Grade.objects.create(enrollment=enrollment, lesson=lesson, score=73)
        user = get_user_model().objects.get(username="student")
        user.set_password(NEW_PASSWORD)
        user.save()
        counts = (Course.objects.count(), Lesson.objects.count(), AttendanceRecord.objects.count(), Grade.objects.count())
        call_command("seed_demo", verbosity=0)
        mark.refresh_from_db()
        grade.refresh_from_db()
        user.refresh_from_db()
        self.assertEqual(mark.status, "Absent")
        self.assertEqual(grade.score, 73)
        self.assertTrue(user.check_password(NEW_PASSWORD))
        self.assertEqual(counts, (Course.objects.count(), Lesson.objects.count(), AttendanceRecord.objects.count(),
                                  Grade.objects.count()))


class ReleaseTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        AttendanceTests.setUpTestData.__func__(cls)

    def test_attendance_no_longer_adds_lessons_and_lists_every_lesson(self):
        self.client.force_login(self.teacher_user)
        url = reverse("attendance")
        with patch("attendance.views.timezone.localdate", return_value=date(2026, 11, 6)):
            response = self.client.get(url)
            self.assertContains(response, 'value="2026-11-06"')
            self.assertNotContains(response, "Add lesson")
            self.assertEqual(self.client.post(url, {"topic": "Today", "room": "302"}).status_code, 405)
        self.assertEqual(self.course.lessons.count(), 1)
        second = Lesson.objects.create(course=self.course, lesson_date=self.lesson.lesson_date, topic="Second", room="2")
        response = self.client.get(url, {"course": self.course.pk})
        self.assertContains(response, f'<option value="{self.lesson.pk}"')
        self.assertContains(response, f'<option value="{second.pk}"')
        self.assertEqual(self.client.get(url, {"date": "2026-02-30"}).status_code, 404)

    def test_schedule_and_profile_only_show_the_users_courses_and_identity(self):
        Schedule.objects.create(lesson=self.lesson, starts_at=time(10), ends_at=time(11))
        Schedule.objects.create(lesson=self.other_lesson, starts_at=time(11), ends_at=time(12))
        for user, role in ((self.student_user, "Student"), (self.teacher_user, "Teacher")):
            self.client.force_login(user)
            response = self.client.get(reverse("schedule"), {"week": "2026-11-02"})
            self.assertContains(response, self.lesson.topic)
            self.assertNotContains(response, self.other_lesson.topic)
            payload = self.client.get(reverse("api_schedule")).json()
            self.assertEqual([entry["lesson_id"] for entry in payload["results"]], [self.lesson.pk])
            self.assertContains(self.client.get(reverse("dashboard")), f"{role} workspace")
            self.assertContains(self.client.get(reverse("profile")), user.username)

    def test_week_navigation_filters_dates_and_defaults_to_current_week(self):
        Schedule.objects.create(lesson=self.lesson, starts_at=time(10), ends_at=time(11))
        future = Lesson.objects.create(course=self.course, lesson_date=date(2026, 11, 12), topic="November workshop", room="302")
        Schedule.objects.create(lesson=future, starts_at=time(10), ends_at=time(10, 50))
        self.client.force_login(self.student_user)
        with patch("attendance.views.timezone.localdate", return_value=date(2026, 11, 12)):
            response = self.client.get(reverse("schedule"))
        self.assertEqual(response.context["week_start"], date(2026, 11, 9))
        self.assertEqual(response.context["week_end"], date(2026, 11, 15))
        self.assertContains(response, "November workshop")
        self.assertNotContains(response, self.lesson.topic)
        self.assertContains(response, '?week=2026-11-02')
        self.assertContains(response, '?week=2026-11-16')
        self.assertEqual(len(response.context["days"]), 7)
        response = self.client.get(reverse("schedule"), {"week": "2026-12-10"})
        self.assertContains(response, "No scheduled lessons this week.")
        for invalid in ("no-date", "2026-02-30", "0001-01-01", "9999-12-31"):
            self.assertEqual(self.client.get(reverse("schedule"), {"week": invalid}).status_code, 404)

    def test_overlapping_schedule_entries_are_side_by_side(self):
        Schedule.objects.create(lesson=self.lesson, starts_at=time(10), ends_at=time(11))
        overlap = Lesson.objects.create(course=self.course, lesson_date=self.lesson.lesson_date, topic="Overlap", room="204")
        Schedule.objects.create(lesson=overlap, starts_at=time(10, 30), ends_at=time(11, 30))
        self.client.force_login(self.student_user)
        response = self.client.get(reverse("schedule"), {"week": "2026-11-02"})
        events = response.context["days"][0]["events"]
        self.assertEqual([event["width"] for event in events], [50, 50])
        self.assertEqual([event["left"] for event in events], [0, 50])
        self.assertEqual([event["top"] for event in events], [192, 240])

    def test_language_picker_persists_and_translates_both_workspaces(self):
        for code, welcome, attendance in [
            ("ru", "Всё в одном месте", "Посещаемость"),
            ("kk", "Бәрі бір жерде", "Сабаққа қатысу"),
        ]:
            self.client.logout()
            self.client.post(reverse("set_language"), {"language": code, "next": "/"})
            response = self.client.get("/")
            self.assertContains(response, f'lang="{code}"')
            self.assertContains(response, welcome)
            self.client.force_login(self.teacher_user)
            self.assertContains(self.client.get(self.url), attendance)

    def test_grading_plan_and_component_scores_respect_limits_and_preserve_older_grades(self):
        Grade.objects.create(enrollment=self.enrollment, lesson=self.lesson, score=7)
        Enrollment.objects.filter(pk=self.enrollment.pk).update(final_score=82)
        self.client.force_login(self.teacher_user)
        url = reverse("final_grades", args=[self.course.pk])
        self.assertContains(self.client.get(url), "Course grading plan")
        plan = {"save_plan": "1", "lessons": 20, "midterm_one": 20, "assignments": 0, "final_exam": 50}
        self.assertEqual(self.client.post(url, plan).status_code, 400)
        self.assertFalse(CourseGradingPlan.objects.exists())
        plan["final_exam"] = 60
        self.assertRedirects(self.client.post(url, plan), url)
        response = self.client.get(url)
        self.assertEqual(response.context["limits"]["per_lesson"], 20)
        self.assertEqual(response.context["grade_rows"][0]["points"]["components"]["lessons"]["score"], 7)
        data = {key: "" for key in response.context["grade_form"].fields}
        data.update(revision=response.context["grade_revision"])
        data[f"grade_{self.enrollment.pk}_midterm_one"] = 21
        data[f"grade_{self.other_enrollment.pk}_final_exam"] = 59
        self.assertEqual(self.client.post(url, data).status_code, 400)
        self.other_enrollment.refresh_from_db()
        self.assertIsNone(self.other_enrollment.final_exam_score)
        data[f"grade_{self.enrollment.pk}_midterm_one"] = 0
        self.assertRedirects(self.client.post(url, data), url)
        self.enrollment.refresh_from_db()
        self.assertEqual(self.enrollment.midterm_one_score, 0)
        self.assertEqual(self.enrollment.final_score, 82)
        self.assertEqual(Grade.objects.get().score, 7)
        self.assertEqual(self.client.post(url, data).status_code, 409)
        self.assertEqual(self.client.get(reverse("final_grades", args=[self.other_course.pk])).status_code, 404)
        self.client.force_login(self.student_user)
        self.assertEqual(self.client.get(url).status_code, 403)

    def test_weekly_points_must_split_evenly(self):
        Lesson.objects.create(course=self.course, lesson_date=date(2026, 11, 9), topic="Week 2", room="1")
        Lesson.objects.create(course=self.course, lesson_date=date(2026, 11, 16), topic="Week 3", room="1")
        self.client.force_login(self.teacher_user)
        url = reverse("final_grades", args=[self.course.pk])
        plan = {"save_plan": "1", "lessons": 25, "midterm_one": 20, "assignments": 25, "final_exam": 30}
        response = self.client.post(url, plan)
        self.assertEqual(response.status_code, 400)
        self.assertContains(response, "Use a multiple of 3", status_code=400)
        plan.update(lessons=24, assignments=26)
        self.assertRedirects(self.client.post(url, plan), url)
        self.assertEqual(self.client.get(url).context["limits"]["per_lesson"], 8)

    def test_midterm_and_endterm_lessons_store_the_exam_scores(self):
        midterm = Lesson.objects.create(course=self.course, lesson_date=date(2026, 11, 9), topic="Midterm exam",
                                        room="1", kind=Lesson.Kind.MIDTERM)
        CourseGradingPlan.objects.create(course=self.course, lessons=26, midterm_one=20, final_exam=30, assignments=24, videos=0)
        self.client.force_login(self.teacher_user)
        url = reverse("lesson_grades", args=[midterm.pk])
        response = self.client.get(url)
        self.assertEqual(response.context["grade_limit"], 20)
        payload = {"revision": response.context["grade_revision"],
                   f"grade_{self.enrollment.pk}": "21", f"grade_{self.other_enrollment.pk}": ""}
        self.assertEqual(self.client.post(url, payload).status_code, 400)
        payload[f"grade_{self.enrollment.pk}"] = "18"
        self.assertRedirects(self.client.post(url, payload), url)
        self.enrollment.refresh_from_db()
        self.assertEqual(self.enrollment.midterm_one_score, 18)
        self.assertFalse(Grade.objects.filter(lesson=midterm).exists())
        self.assertEqual(self.client.get(reverse("lesson_grades", args=[self.lesson.pk])).context["grade_limit"], 26)
        final_page = self.client.get(reverse("final_grades", args=[self.course.pk]))
        self.assertEqual(final_page.context["grade_form"][f"grade_{self.enrollment.pk}_midterm_one"].initial, 18)

    def test_room_availability_uses_all_schedules_and_excludes_the_end_time(self):
        Schedule.objects.create(lesson=self.lesson, starts_at=time(10), ends_at=time(11))
        self.other_lesson.room = " A-204 "
        self.other_lesson.save()
        Schedule.objects.create(lesson=self.other_lesson, starts_at=time(11), ends_at=time(12))
        api_url = reverse("api_rooms")
        self.assertEqual(self.client.get(api_url).status_code, 401)
        self.client.force_login(self.student_user)
        params = {"date": self.lesson.lesson_date.isoformat(), "time": "11:00"}
        result = self.client.get(api_url, params).json()
        self.assertEqual(result["results"], [{"room": "302", "occupied": False}, {"room": "A-204", "occupied": True}])
        response = self.client.get(reverse("rooms"), params)
        self.assertContains(response, "A-204")
        self.assertNotContains(response, self.other_lesson.topic)
        self.assertEqual(response.context["free_count"], 1)
        self.assertEqual(self.client.get(api_url, {**params, "time": "24:00"}).status_code, 400)
        self.assertEqual(self.client.get(reverse("rooms"), {**params, "date": "2026-02-30"}).status_code, 400)

    def test_transcript_weights_credits_and_applies_strict_attendance_threshold(self):
        self.enrollment.final_score = 95
        self.enrollment.save()
        self.other_course.credits = 3
        self.other_course.save()
        Enrollment.objects.create(
            course=self.other_course, student=self.student, enrolled_on=date(2026, 9, 1), final_score=80,
        )
        for index in range(11):
            lesson = Lesson.objects.create(course=self.course, lesson_date=self.lesson.lesson_date, topic=str(index), room="1")
            if index < 10:
                AttendanceRecord.objects.create(
                    enrollment=self.enrollment, lesson=lesson, status="Absent" if index < 3 else "Late",
                )
        self.client.force_login(self.student_user)
        url = reverse("transcript")
        response = self.client.get(url)
        self.assertEqual(response.context["gpa"], Decimal("3.63"))
        self.assertContains(response, "30% of marked lessons missed")
        self.assertContains(self.client.get(reverse("dashboard")), "Attendance warning")
        self.assertContains(self.client.get(reverse("journal"), {"course": self.course.pk}), "Attendance warning")
        mark = AttendanceRecord.objects.filter(enrollment=self.enrollment, status="Late").first()
        mark.status = "Absent"
        mark.save()
        response = self.client.get(url)
        self.assertEqual(response.context["gpa"], Decimal("1.13"))
        self.assertContains(response, "40% of marked lessons missed")

    def test_api_validates_json_and_permissions_and_updates_only_owned_records(self):
        url = reverse("api_update_grade", args=[self.lesson.pk, self.enrollment.pk])
        grade_list = reverse("api_grades")
        self.assertEqual(self.client.get(grade_list).status_code, 401)
        self.client.force_login(self.teacher_user)
        for value in (150, 27, -1, 3.5, "20", True):
            self.assertEqual(self.client.patch(url, {"score": value}, content_type="application/json").status_code, 400)
        self.assertEqual(self.client.patch(url, "{", content_type="application/json").status_code, 400)
        self.assertEqual(self.client.patch(url, {"score": 20, "extra": 1}, content_type="application/json").status_code, 400)
        self.assertEqual(self.client.patch(url, "score=20", content_type="text/plain").status_code, 415)
        self.assertFalse(Grade.objects.exists())
        self.assertEqual(self.client.patch(url, {"score": 20}, content_type="application/json").json()["score"], 20)
        self.assertEqual(self.client.patch(url, {"score": 20}, content_type="application/json").status_code, 200)
        self.assertEqual(Grade.objects.count(), 1)
        Grade.objects.create(lesson=self.lesson, enrollment=self.other_enrollment, score=72)
        other_url = reverse("api_update_grade", args=[self.other_lesson.pk, self.enrollment.pk])
        self.assertEqual(self.client.patch(other_url, {"score": 96}, content_type="application/json").status_code, 404)
        self.client.force_login(self.student_user)
        self.assertEqual(self.client.patch(url, {"score": 99}, content_type="application/json").status_code, 403)
        self.assertEqual([row["score"] for row in self.client.get(grade_list).json()["results"]], [20])

    def test_api_attendance_preserves_csrf_and_supports_clearing_records(self):
        url = reverse("api_update_attendance", args=[self.lesson.pk, self.enrollment.pk])
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.teacher_user)
        client.get(self.url)
        payload = {"status": "Present"}
        self.assertEqual(client.patch(url, payload, content_type="application/json").status_code, 403)
        headers = {"HTTP_X_CSRFTOKEN": client.cookies["csrftoken"].value}
        self.assertEqual(client.patch(url, {"status": "Invalid"}, content_type="application/json", **headers).status_code, 400)
        self.assertEqual(client.patch(url, payload, content_type="application/json", **headers).status_code, 200)
        self.assertEqual(AttendanceRecord.objects.get().status, "Present")
        self.assertEqual(client.patch(url, {"status": None}, content_type="application/json", **headers).status_code, 200)
        self.assertFalse(AttendanceRecord.objects.exists())
