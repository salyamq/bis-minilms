"""Acceptance tests for the learning workflows and semester points."""
import json
import tempfile
from datetime import date, timedelta
from decimal import Decimal
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from secrets import token_urlsafe

from .models import (AccountSettings, Assignment, AttendanceRecord, Course, Enrollment, LearningFile, Lesson,
                     Notification, QuizAttempt, QuizQuestion, Student, Submission, Teacher,
                     VideoLecture, VideoProgress)

TEST_PASSWORD = token_urlsafe(12)
NEW_PASSWORD = token_urlsafe(12)


class LearningAcceptanceTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.media = tempfile.TemporaryDirectory(prefix='minilms-tests-')
        cls.media_override = override_settings(MEDIA_ROOT=cls.media.name)
        cls.media_override.enable()
        super().setUpClass()
        cls.addClassCleanup(cls.media.cleanup)
        cls.addClassCleanup(cls.media_override.disable)

    @classmethod
    def setUpTestData(cls):
        users = get_user_model()
        cls.teacher_user = users.objects.create_user('learning-teacher', password=TEST_PASSWORD)
        cls.teacher = Teacher.objects.create(user=cls.teacher_user, full_name='Learning Teacher', email='teacher@learn.test')
        cls.stranger_user = users.objects.create_user('stranger')
        cls.stranger = Teacher.objects.create(user=cls.stranger_user, full_name='Other Teacher', email='other@learn.test')
        cls.student_user = users.objects.create_user('learning-student', password=TEST_PASSWORD)
        cls.student = Student.objects.create(user=cls.student_user, full_name='Learning Student', email='student@learn.test')
        cls.peer_user = users.objects.create_user('peer')
        cls.peer = Student.objects.create(user=cls.peer_user, full_name='Peer', email='peer@learn.test')
        cls.course = Course.objects.create(course_code='LEARN', course_title='Learning', teacher=cls.teacher, semester='Fall')
        cls.other_course = Course.objects.create(course_code='OTHER', course_title='Other', teacher=cls.stranger, semester='Fall')
        cls.enrollment = Enrollment.objects.create(student=cls.student, course=cls.course, enrolled_on=date(2026, 9, 1))
        cls.peer_enrollment = Enrollment.objects.create(student=cls.peer, course=cls.course, enrolled_on=date(2026, 9, 1))
        cls.video_list = []
        for index in range(2):
            lesson = Lesson.objects.create(course=cls.course, topic=f'Topic {index}', room='1', lesson_date=date(2026, 11, index + 1))
            video = VideoLecture.objects.create(lesson=lesson, title=f'Video {index}', duration_seconds=100,
                file=SimpleUploadedFile(f'video-{index}.mp4', b'0123456789', content_type='video/mp4'))
            for position in range(1, 3):
                QuizQuestion.objects.create(video=video, position=position, text=f'Question {position}',
                    option_1='First', option_2='Second', option_3='Third', option_4='Fourth', correct_option=1)
            cls.video_list.append(video)
        cls.video = cls.video_list[0]
        cls.assignment = Assignment.objects.create(course=cls.course, title='Write an answer', description='Explain the topic',
                                                     due_at=timezone.now() + timedelta(days=1))

    def login(self, role='student', client=None):
        (client or self.client).force_login({'student': self.student_user, 'teacher': self.teacher_user,
                                            'stranger': self.stranger_user, 'peer': self.peer_user}[role])

    def watched(self):
        return VideoProgress.objects.update_or_create(enrollment=self.enrollment, video=self.video,
            defaults={'watched_at': timezone.now(), 'watched_seconds': 100})[0]

    def quiz(self, answers=('1', '2'), video=None):
        video = video or self.video
        return {f'question_{q.pk}': answer for q, answer in zip(video.questions.all(), answers)}

    def submit(self, text='My answer'):
        return Submission.objects.create(assignment=self.assignment, enrollment=self.enrollment, text=text)

    def upload(self, name='notes.pdf', body=b'%PDF-1.7\nDemo'):
        return SimpleUploadedFile(name, body)

    def test_semester_total_uses_reviewed_assignments_and_awards_video_points_once(self):
        second_assignment = Assignment.objects.create(course=self.course, title="Second assignment",
                                                       due_at=timezone.now() - timedelta(days=1))
        first_answer = self.submit()
        second_answer = Submission.objects.create(assignment=second_assignment, enrollment=self.enrollment, text="Done")
        self.login('teacher')
        grade_url = reverse('final_grades', args=[self.course.pk])
        # Two weekly lessons share 20 points (10 each).
        plan = {'save_plan': '1', 'lessons': 20, 'midterm_one': 15, 'assignments': 20, 'final_exam': 35, 'videos': 10}
        self.assertEqual(self.client.post(grade_url, {**plan, 'assignments': 30, 'videos': 0}).status_code, 400)
        self.assertEqual(self.client.post(grade_url, {**plan, 'lessons': 21, 'final_exam': 34}).status_code, 400)
        self.assertRedirects(self.client.post(grade_url, plan), grade_url)
        lesson_url = reverse('lesson_grades', args=[self.video.lesson_id])
        lesson_page = self.client.get(lesson_url)
        self.assertEqual(lesson_page.context['grade_limit'], 10)
        self.assertRedirects(self.client.post(lesson_url, {'revision': lesson_page.context['grade_revision'],
            f'grade_{self.enrollment.pk}': '10', f'grade_{self.peer_enrollment.pk}': ''}), lesson_url)
        page = self.client.get(grade_url)
        data = {key: '' for key in page.context['grade_form'].fields}
        data.update(revision=page.context['grade_revision'])
        for component, score in {'midterm_one': 15, 'final_exam': 32}.items():
            data[f'grade_{self.enrollment.pk}_{component}'] = score
        self.assertRedirects(self.client.post(grade_url, data), grade_url)
        self.assertFalse(self.client.get(grade_url).context['grade_rows'][0]['points']['ready'])
        for answer, score in ((first_answer, 80), (second_answer, 100)):
            review_url = reverse('submission_review', args=[answer.pk])
            self.assertRedirects(self.client.post(review_url, {'score': score, 'revision': answer.submitted_at.isoformat()}),
                                 reverse('assignment_detail', args=[answer.assignment_id]))

        self.login()
        self.watched()
        video_url = reverse('video_detail', args=[self.video.pk])
        for options in (('1', '1'), ('1', '2'), ('2', '2')):
            self.assertRedirects(self.client.post(video_url, self.quiz(options)), video_url)
        card = self.client.get(reverse('dashboard')).context['course_cards'][0]
        self.assertEqual(card['points']['automatic_maximum'], 10)
        self.assertEqual(card['points']['teacher_maximum'], 90)
        self.assertEqual(card['points']['components']['lessons']['score'], Decimal('10'))
        self.assertEqual(card['points']['components']['assignments']['score'], Decimal('18'))
        self.assertEqual(card['points']['components']['videos']['score'], Decimal('5'))
        self.assertEqual(card['points']['total'], Decimal('80'))
        self.assertTrue(card['points']['ready'])
        report = self.client.get(reverse('transcript'))
        self.assertEqual(report.context['semesters'][0]['rows'][0]['score'], Decimal('80'))
        self.assertEqual(report.context['trend']['latest'], Decimal('3.00'))
        self.assertFalse(report.context['trend']['latest_in_progress'])

    def test_video_test_warns_at_30_percent_and_remains_available(self):
        for index in range(10):
            lesson = Lesson.objects.create(course=self.course, topic=str(index), room='1', lesson_date=date(2026, 11, 1))
            AttendanceRecord.objects.create(enrollment=self.enrollment, lesson=lesson, status='Absent' if index < 3 else 'Present')
        self.login()
        self.watched()
        url = reverse('video_detail', args=[self.video.pk])
        self.assertContains(self.client.get(url), 'Attendance warning')
        self.assertRedirects(self.client.post(url, self.quiz()), url)

    def test_01_video_sequence_and_initial_locks(self):
        self.login()
        response = self.client.get(reverse('videos'))
        self.assertEqual([r['video'].pk for r in response.context['video_rows']], [v.pk for v in self.video_list])
        self.assertEqual([r['unlocked'] for r in response.context['video_rows']], [True, False])
        self.assertContains(response, 'Locked')
        for route in ('video_detail', 'video_file'):
            self.assertEqual(self.client.get(reverse(route, args=[self.video_list[1].pk])).status_code, 403)
        self.assertFalse(VideoProgress.objects.exists())

    def test_02_watch_tracking_rejects_seeks_and_invalid_input(self):
        self.login()
        url = reverse('video_watch', args=[self.video.pk])
        now = timezone.now()
        with patch('attendance.learning.timezone.now', return_value=now):
            self.assertEqual(self.client.post(url, {'action': 'start', 'position': 0}, content_type='application/json').status_code, 200)
            self.client.post(url, {'action': 'tick', 'position': 99}, content_type='application/json')
        progress = VideoProgress.objects.get()
        self.assertEqual(progress.watched_seconds, 0)
        self.assertIsNone(progress.watched_at)
        for payload in ({'action': 'tick', 'position': -1}, {'action': 'tick', 'position': 'nan'},
                        {'action': 'tick', 'position': 1000}, [], {'action': 'fake', 'position': 0}):
            self.assertEqual(self.client.post(url, json.dumps(payload), content_type='application/json').status_code, 400)
        self.assertEqual(self.client.get(url).status_code, 405)

    def test_03_watch_threshold_is_90_percent_and_progress_is_private(self):
        self.login()
        url = reverse('video_watch', args=[self.video.pk])
        now = timezone.now()
        for seconds in range(0, 91, 5):
            with patch('attendance.learning.timezone.now', return_value=now + timedelta(seconds=seconds)):
                payload = self.client.post(url, {'action': 'start' if seconds == 0 else 'tick', 'position': seconds},
                                           content_type='application/json').json()
            self.assertEqual(payload['watched'], seconds >= 90)
        progress = VideoProgress.objects.get()
        self.assertEqual(progress.watched_seconds, 90)
        self.assertEqual(progress.enrollment, self.enrollment)
        self.assertFalse(VideoProgress.objects.filter(enrollment=self.peer_enrollment).exists())
        self.login('peer')
        self.assertFalse(self.client.get(reverse('video_detail', args=[self.video.pk])).context['can_take_test'])
        with patch('attendance.learning.timezone.now', return_value=now):
            self.client.post(url, {'action': 'start', 'position': 0}, content_type='application/json')
        with patch('attendance.learning.timezone.now', return_value=now + timedelta(seconds=5)):
            self.client.post(url, {'action': 'tick', 'position': 10}, content_type='application/json')
        self.assertEqual(VideoProgress.objects.get(enrollment=self.peer_enrollment).watched_seconds, 10)

    def test_04_exact_50_percent_unlocks_next_video_and_supports_ranges(self):
        self.login()
        self.watched()
        self.assertRedirects(self.client.post(reverse('video_detail', args=[self.video.pk]), self.quiz()),
                             reverse('video_detail', args=[self.video.pk]))
        attempt = QuizAttempt.objects.get()
        self.assertEqual(attempt.percentage, 50)
        self.assertTrue(attempt.passed)
        self.assertEqual(self.client.get(reverse('video_detail', args=[self.video_list[1].pk])).status_code, 200)
        response = self.client.get(reverse('video_file', args=[self.video_list[1].pk]), HTTP_RANGE='bytes=2-5')
        self.assertEqual(response.status_code, 206)
        self.assertEqual(response['Content-Range'], 'bytes 2-5/10')
        self.assertEqual(b''.join(response.streaming_content), b'2345')
        self.assertEqual(self.client.get(reverse('video_file', args=[self.video.pk]), HTTP_RANGE='bytes=99-').status_code, 416)

    def test_05_failed_attempts_retry_and_never_relock_a_passed_video(self):
        self.login()
        self.watched()
        url = reverse('video_detail', args=[self.video.pk])
        self.client.post(url, self.quiz(('2', '2')))
        self.assertFalse(QuizAttempt.objects.get().passed)
        self.assertEqual(self.client.get(reverse('video_file', args=[self.video_list[1].pk])).status_code, 403)
        self.client.post(url, self.quiz(('1', '1')))
        self.client.post(url, self.quiz(('2', '2')))
        self.assertEqual(QuizAttempt.objects.count(), 3)
        self.assertEqual(self.client.get(reverse('video_file', args=[self.video_list[1].pk])).status_code, 200)
        self.assertContains(self.client.get(url), 'Recent attempts')

    def test_06_quiz_validation_and_teacher_progress_permissions(self):
        url = reverse('video_detail', args=[self.video.pk])
        self.login()
        self.assertEqual(self.client.post(url, self.quiz()).status_code, 400)
        self.watched()
        for data in ({}, self.quiz(('1',)), self.quiz(('5', '1'))):
            self.assertEqual(self.client.post(url, data).status_code, 400)
        self.assertFalse(QuizAttempt.objects.exists())
        self.client.post(url, self.quiz())
        self.client.post(url, self.quiz())
        self.assertNotContains(self.client.get(url), 'Student progress')
        VideoProgress.objects.create(enrollment=self.peer_enrollment, video=self.video, watched_seconds=35)

        self.login('teacher')
        response = self.client.get(reverse('videos'), {'course': self.course.pk})
        self.assertContains(response, 'Student progress', count=2)
        self.assertContains(response, 'Watched 1/2')
        self.assertContains(response, 'Test passed 1/2')
        self.assertContains(response, 'Watched 0/2')
        self.assertContains(response, 'Test passed 0/2')
        self.assertNotContains(response, 'Watch each video')

        response = self.client.get(url)
        self.assertContains(response, 'Student progress')
        self.assertContains(response, self.student.full_name)
        self.assertContains(response, self.peer.full_name)
        self.assertContains(response, 'Watched')
        self.assertContains(response, 'In progress · 35%')
        self.assertContains(response, '50.0%')
        self.assertContains(response, 'No attempts yet.')
        self.assertNotContains(response, 'Submit test')
        self.assertEqual(self.client.post(url, self.quiz()).status_code, 403)
        self.login('stranger')
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.get(reverse('videos'), {'course': self.course.pk}).status_code, 404)

    def test_07_teacher_creates_assignment_with_files_and_notifications(self):
        self.login('teacher')
        deadline = timezone.localtime(timezone.now() + timedelta(days=2)).strftime('%Y-%m-%dT%H:%M')
        response = self.client.post(reverse('assignment_create', args=[self.course.pk]),
            {'title': 'New task', 'description': 'Read and explain', 'due_at': deadline,
             'files': [self.upload(), self.upload('slides.pptx', b'demo')]})
        item = Assignment.objects.get(title='New task')
        self.assertRedirects(response, reverse('assignment_detail', args=[item.pk]))
        self.assertEqual(item.attachments.count(), 2)
        self.assertEqual(timezone.localtime(item.due_at).strftime('%Y-%m-%dT%H:%M'), deadline)
        self.assertEqual(Notification.objects.count(), 2)
        self.assertEqual(set(Notification.objects.values_list('user_id', flat=True)), {self.student_user.pk, self.peer_user.pk})
        response = self.client.post(reverse('assignment_edit', args=[self.course.pk, item.pk]),
            {'title': 'Updated task', 'description': 'New text', 'due_at': deadline})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(item.attachments.count(), 2)

    def test_08_assignment_validation_and_course_ownership(self):
        url = reverse('assignment_create', args=[self.course.pk])
        self.login('teacher')
        self.assertEqual(self.client.post(url, {'title': 'Incomplete'}).status_code, 400)
        self.assertEqual(Assignment.objects.count(), 1)
        self.assertEqual(self.client.get(reverse('assignment_create', args=[self.other_course.pk])).status_code, 404)
        self.login()
        self.assertEqual(self.client.post(url, {'title': 'Forged'}).status_code, 403)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.login('stranger')
        self.assertEqual(self.client.get(reverse('assignment_detail', args=[self.assignment.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse('assignments'), {'course': self.course.pk}).status_code, 404)

    def test_09_student_submits_resubmits_and_late_status_is_recorded(self):
        self.login()
        url = reverse('assignment_detail', args=[self.assignment.pk])
        self.assertRedirects(self.client.post(url, {'text': 'First', 'files': [self.upload()]}), url)
        answer = Submission.objects.get()
        self.assertEqual(str(answer.status), 'Submitted')
        with patch('attendance.learning.timezone.now', return_value=self.assignment.due_at + timedelta(seconds=1)):
            self.assertRedirects(self.client.post(url, {'text': 'Updated'}), url)
        answer.refresh_from_db()
        self.assertEqual(answer.text, 'Updated')
        self.assertEqual(str(answer.status), 'Submitted late')
        self.assertEqual(answer.attachments.count(), 1)
        self.assertEqual(Submission.objects.count(), 1)
        self.assertFalse(Submission.objects.filter(enrollment=self.peer_enrollment).exists())

    def test_10_empty_or_invalid_submission_has_no_partial_writes(self):
        self.login()
        url = reverse('assignment_detail', args=[self.assignment.pk])
        for data in ({'text': '   '}, {'text': 'Answer', 'files': [self.upload('script.html', b'<script>')]},
                     {'text': 'Answer', 'files': [self.upload(), self.upload('bad.exe', b'EXE')]}):
            self.assertEqual(self.client.post(url, data).status_code, 400)
        self.assertFalse(Submission.objects.exists())
        self.assertFalse(LearningFile.objects.exists())
        self.assertEqual(self.client.post(url, {'files': [self.upload()]}).status_code, 302)
        self.assertEqual(self.client.post(url, {'text': ''}).status_code, 302)
        self.assertEqual(Submission.objects.count(), 1)

    def test_11_teacher_reviews_zero_score_and_freezes_student_answer(self):
        answer = self.submit()
        self.login('teacher')
        url = reverse('submission_review', args=[answer.pk])
        revision = self.client.get(url).context['form'].initial['revision']
        self.assertRedirects(self.client.post(url, {'score': 0, 'feedback': 'Please review the topic', 'revision': revision}),
                             reverse('assignment_detail', args=[self.assignment.pk]))
        answer.refresh_from_db()
        self.assertEqual(answer.score, 0)
        self.assertEqual(str(answer.status), 'Reviewed')
        self.assertEqual(Notification.objects.get().user, self.student_user)
        self.login()
        response = self.client.get(reverse('assignment_detail', args=[self.assignment.pk]))
        self.assertContains(response, '0/100')
        self.assertContains(response, 'Please review the topic')
        self.client.post(reverse('assignment_detail', args=[self.assignment.pk]), {'text': 'Overwrite'})
        answer.refresh_from_db()
        self.assertEqual(answer.text, 'My answer')

    def test_12_review_rejects_invalid_scores_stale_forms_and_other_users(self):
        answer = self.submit()
        url = reverse('submission_review', args=[answer.pk])
        self.login('teacher')
        revision = self.client.get(url).context['form'].initial['revision']
        for value in (-1, 101, '1.5', 'bad'):
            self.assertEqual(self.client.post(url, {'score': value, 'revision': revision}).status_code, 400)
        self.assertEqual(self.client.post(url, {'score': 90, 'revision': 'stale'}).status_code, 409)
        answer.refresh_from_db()
        self.assertIsNone(answer.score)
        self.client.post(url, {'score': 90, 'revision': revision})
        self.assertEqual(self.client.post(url, {'score': 50, 'revision': revision}).status_code, 409)
        self.login('stranger')
        self.assertEqual(self.client.get(url).status_code, 404)
        self.login()
        self.assertEqual(self.client.get(url).status_code, 403)

    def test_13_material_upload_private_download_and_safe_preview(self):
        self.login('teacher')
        url = reverse('resources') + f'?course={self.course.pk}'
        self.assertRedirects(self.client.post(url, {'files': [self.upload(), self.upload('notes.txt', b'Notes')]}), url)
        item = LearningFile.objects.get(original_name='notes.pdf')
        self.login()
        download = self.client.get(reverse('file_download', args=[item.pk]))
        self.assertIn('attachment', download['Content-Disposition'])
        self.assertEqual(b''.join(download.streaming_content), b'%PDF-1.7\nDemo')
        preview = self.client.get(reverse('file_download', args=[item.pk]), {'preview': 1})
        self.assertIn('inline', preview['Content-Disposition'])
        self.assertEqual(preview['X-Content-Type-Options'], 'nosniff')
        self.assertEqual(preview['Cache-Control'], 'private, no-store')
        b''.join(preview.streaming_content)
        fake = LearningFile.objects.create(course=self.course, title='Fake PDF', original_name='fake.pdf', file=self.upload('fake.pdf', b'<html>'))
        response = self.client.get(reverse('file_download', args=[fake.pk]), {'preview': 1})
        self.assertIn('attachment', response['Content-Disposition'])
        b''.join(response.streaming_content)
        self.login('stranger')
        self.assertEqual(self.client.get(reverse('file_download', args=[item.pk])).status_code, 404)
        self.client.logout()
        self.assertEqual(self.client.get(reverse('file_download', args=[item.pk])).status_code, 302)

    def test_14_material_limits_reject_batch_atomically(self):
        self.login('teacher')
        url = reverse('resources')
        for files in ([self.upload('bad.svg', b'<svg>')], [self.upload() for _ in range(11)],
                      [self.upload(), self.upload('bad.html', b'html')]):
            self.assertEqual(self.client.post(url, {'files': files}).status_code, 400)
        with patch('attendance.learning_forms.MAX_FILE_SIZE', 4):
            self.assertEqual(self.client.post(url, {'files': [self.upload()]}).status_code, 400)
        self.assertFalse(LearningFile.objects.exists())
        self.login()
        self.assertEqual(self.client.post(url, {'files': [self.upload()]}).status_code, 403)

    def test_15_material_rename_delete_and_student_submission_privacy(self):
        item = LearningFile.objects.create(course=self.course, title='Original', original_name='notes.pdf', file=self.upload())
        self.login('teacher')
        edit = reverse('file_edit', args=[item.pk])
        delete = reverse('file_delete', args=[item.pk])
        self.assertEqual(self.client.post(edit, {'title': 'Syllabus'}).status_code, 302)
        item.refresh_from_db()
        self.assertEqual(item.title, 'Syllabus')
        self.assertEqual(self.client.get(delete).status_code, 405)
        self.login()
        self.assertEqual(self.client.post(delete).status_code, 403)
        self.assertEqual(self.client.post(edit, {'title': 'Forged'}).status_code, 403)
        answer = self.submit()
        attachment = LearningFile.objects.create(course=self.course, submission=answer, title='Answer', original_name='answer.pdf', file=self.upload())
        self.login('peer')
        self.assertEqual(self.client.get(reverse('file_download', args=[attachment.pk])).status_code, 404)
        self.login('teacher')
        self.assertEqual(self.client.get(reverse('file_download', args=[attachment.pk])).status_code, 200)
        self.assertEqual(self.client.post(reverse('file_delete', args=[attachment.pk])).status_code, 403)
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.client.post(delete).status_code, 302)
        self.assertFalse(LearningFile.objects.filter(pk=item.pk).exists())
        self.assertFalse(item.file.storage.exists(item.file.name))

    def test_16_profile_edits_photo_validation_and_identity_protection(self):
        self.login()
        url = reverse('profile')
        data = {'full_name': 'Updated Student', 'email': 'updated@learn.test', 'group': 'CS-26', 'bio': 'About me', 'role': 'teacher'}
        self.assertRedirects(self.client.post(url, data), url)
        self.student.refresh_from_db()
        self.student_user.refresh_from_db()
        self.assertEqual(self.student.full_name, 'Updated Student')
        self.assertEqual(self.student_user.email, 'updated@learn.test')
        self.assertEqual(AccountSettings.objects.get().group, 'CS-26')
        self.assertFalse(Teacher.objects.filter(user=self.student_user).exists())
        self.assertEqual(self.client.post(url, {**data, 'email': self.peer.email}).status_code, 400)
        self.assertEqual(self.client.post(url, {**data, 'avatar': self.upload('fake.png', b'HTML')}).status_code, 400)
        png = b'\x89PNG\r\n\x1a\n' + b'12345678'
        self.assertEqual(self.client.post(url, {**data, 'avatar': self.upload('photo.png', png)}).status_code, 302)
        response = self.client.get(reverse('profile_avatar'))
        self.assertEqual(response['Content-Type'], 'image/png')
        self.assertEqual(b''.join(response.streaming_content), png)
        self.assertEqual(self.client.post(url, {**data, 'remove_avatar': 'on'}).status_code, 302)
        self.assertEqual(self.client.get(reverse('profile_avatar')).status_code, 404)

    def test_17_settings_password_notifications_and_deadlines(self):
        self.login()
        settings = reverse('settings')
        self.assertContains(self.client.get(settings), '0.3.0')
        self.assertContains(self.client.get(reverse('dashboard')), 'Due in the next 7 days')
        self.client.post(settings, {'action': 'notifications'})
        preferences = AccountSettings.objects.get()
        self.assertFalse(preferences.notify_assignments)
        self.assertNotContains(self.client.get(reverse('dashboard')), 'Due in the next 7 days')
        self.assertEqual(self.client.post(settings, {'action': 'password', 'old_password': 'wrong',
            'new_password1': NEW_PASSWORD, 'new_password2': NEW_PASSWORD}).status_code, 400)
        self.assertEqual(self.client.post(settings, {'action': 'password', 'old_password': TEST_PASSWORD,
            'new_password1': NEW_PASSWORD, 'new_password2': NEW_PASSWORD}).status_code, 302)
        self.assertEqual(self.client.get(settings).status_code, 200)
        self.student_user.refresh_from_db()
        self.assertTrue(self.student_user.check_password(NEW_PASSWORD))
        notification = Notification.objects.create(user=self.student_user, text='Grade', url=reverse('assignments'))
        self.assertRedirects(self.client.post(reverse('notification_read', args=[notification.pk])), reverse('assignments'))
        notification.refresh_from_db()
        self.assertIsNotNone(notification.read_at)
        self.login('peer')
        self.assertEqual(self.client.post(reverse('notification_read', args=[notification.pk])).status_code, 404)
        self.login('teacher')
        self.client.post(reverse('assignment_create', args=[self.course.pk]), {'title': 'Muted task', 'description': 'Text',
            'due_at': timezone.localtime(self.assignment.due_at).strftime('%Y-%m-%dT%H:%M')})
        self.assertEqual(Notification.objects.filter(user=self.student_user).count(), 1)

    def test_18_inactive_enrollments_cannot_mutate_or_read_withdrawn_courses(self):
        self.login()
        self.enrollment.enrollment_status = Enrollment.Status.COMPLETED
        self.enrollment.save()
        self.assertEqual(self.client.get(reverse('video_detail', args=[self.video.pk])).status_code, 200)
        self.assertEqual(self.client.post(reverse('video_watch', args=[self.video.pk]), {'action': 'start', 'position': 0}, content_type='application/json').status_code, 403)
        self.assertEqual(self.client.post(reverse('assignment_detail', args=[self.assignment.pk]), {'text': 'Answer'}).status_code, 403)
        self.enrollment.enrollment_status = Enrollment.Status.WITHDRAWN
        self.enrollment.save()
        for route, pk in (('video_detail', self.video.pk), ('video_file', self.video.pk), ('assignment_detail', self.assignment.pk)):
            self.assertEqual(self.client.get(reverse(route, args=[pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse('resources'), {'course': self.course.pk}).status_code, 404)

    def test_19_csrf_protects_all_learning_mutations(self):
        client = Client(enforce_csrf_checks=True)
        self.login(client=client)
        for route, args, data in [('video_watch', [self.video.pk], {'position': 0, 'action': 'start'}),
                                 ('video_detail', [self.video.pk], self.quiz()),
                                 ('assignment_detail', [self.assignment.pk], {'text': 'Forged'}),
                                 ('profile', [], {'full_name': 'Forged'}),
                                 ('settings', [], {'action': 'notifications'})]:
            self.assertEqual(client.post(reverse(route, args=args), data).status_code, 403)
        self.login('teacher', client=client)
        for route, args in [('resources', []), ('assignment_create', [self.course.pk])]:
            self.assertEqual(client.post(reverse(route, args=args), {}).status_code, 403)
        self.assertFalse(Submission.objects.exists())
        self.assertFalse(VideoProgress.objects.exists())

    def test_20_seed_and_catalog_import_are_repeatable_and_validate_before_writing(self):
        output = StringIO()
        call_command('seed_demo', stdout=output)
        demo = VideoLecture.objects.get(lesson__course__course_code='BIS101', title='What is an information system?')
        self.assertTrue(demo.file.storage.exists(demo.file.name))
        demo.description = 'Customized description'
        demo.save()
        demo_assignment = Assignment.objects.get(course__course_code='BIS101')
        demo_assignment.description = 'Custom instructions'
        demo_assignment.save()
        demo_enrollment = Enrollment.objects.get(student__user__username='student', course=demo.lesson.course)
        VideoProgress.objects.create(video=demo, enrollment=demo_enrollment, watched_seconds=36, watched_at=timezone.now())
        preserved_attempt = QuizAttempt.objects.create(video=demo, enrollment=demo_enrollment, correct_answers=1, total_questions=2, answers={'demo': 1})
        counts = (VideoLecture.objects.count(), QuizQuestion.objects.count(), Assignment.objects.count(), LearningFile.objects.count())
        call_command('seed_demo', stdout=output)
        self.assertEqual(counts, (VideoLecture.objects.count(), QuizQuestion.objects.count(), Assignment.objects.count(), LearningFile.objects.count()))
        preserved_attempt.refresh_from_db()
        self.assertTrue(preserved_attempt.passed)
        self.assertIsNotNone(VideoProgress.objects.get(video=demo, enrollment=demo_enrollment).watched_at)
        demo.refresh_from_db()
        self.assertEqual(demo.description, 'Customized description')
        demo_assignment.refresh_from_db()
        self.assertEqual(demo_assignment.description, 'Custom instructions')
        with tempfile.TemporaryDirectory() as folder:
            catalog = Path(folder) / 'catalog.json'
            catalog.write_text(json.dumps([{'lesson_id': self.video.lesson_id, 'file': 'missing.mp4',
                'title': 'Bad import', 'duration_seconds': 1, 'questions': []}]))
            with self.assertRaises(CommandError):
                call_command('seed_learning', catalog=str(catalog), stdout=output)
        self.assertEqual(VideoLecture.objects.count(), counts[0])
