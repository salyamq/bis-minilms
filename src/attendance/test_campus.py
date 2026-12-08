from datetime import date, timedelta
from pathlib import Path
from secrets import token_urlsafe
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import DatabaseError, IntegrityError, transaction
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .models import Assignment, Course, Enrollment, FluorographyCertificate, LearningFile, Manager, NewsPost, Student, Teacher

TEST_PASSWORD = token_urlsafe(12)


class CampusTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        def profile(model, name):
            user = get_user_model().objects.create_user(name)
            return model.objects.create(user=user, full_name=name.title(), email=f'{name}@example.com')

        cls.manager = profile(Manager, 'manager-one')
        cls.teacher = profile(Teacher, 'teacher-one')
        cls.other_teacher = profile(Teacher, 'teacher-two')
        cls.student = profile(Student, 'student-one')
        cls.other_student = profile(Student, 'student-two')
        cls.course = Course.objects.create(course_code='NEWS1', teacher=cls.teacher, semester='Fall')
        cls.other_course = Course.objects.create(course_code='NEWS2', teacher=cls.other_teacher, semester='Fall')
        cls.enrollment = Enrollment.objects.create(student=cls.student, course=cls.course, enrolled_on=date(2026, 9, 1))
        Enrollment.objects.create(student=cls.other_student, course=cls.other_course, enrolled_on=date(2026, 9, 1))

    def setUp(self):
        media = TemporaryDirectory(prefix='minilms-campus-')
        self.addCleanup(media.cleanup)
        media_override = override_settings(MEDIA_ROOT=media.name)
        media_override.enable()
        self.addCleanup(media_override.disable)
        self.media = Path(media.name)
        self.news_url = reverse('news')
        self.health_url = reverse('fluorography')

    def login(self, person):
        self.client.force_login(person.user)

    def submit_certificate(self, examined_on=None, **fields):
        return self.client.post(self.health_url, {
            'examined_on': examined_on or timezone.localdate(),
            'document': SimpleUploadedFile('certificate.pdf', b'%PDF-1.7\nTest document'),
            **fields,
        })

    def test_teacher_can_publish_for_only_own_course(self):
        self.login(self.teacher)
        base = {'title': 'Class notice', 'body': 'Read chapter five.'}
        self.assertEqual(self.client.post(self.news_url, {**base, 'course': self.other_course.pk}).status_code, 400)
        self.assertFalse(NewsPost.objects.exists())
        response = self.client.post(self.news_url, {**base, 'course': self.course.pk, 'audience': 'university'})
        self.assertRedirects(response, self.news_url)
        post = NewsPost.objects.get()
        self.assertEqual((post.audience, post.course, post.author), ('course', self.course, self.teacher.user))

    def test_news_visibility_for_each_role_and_enrollment_status(self):
        for audience, title, course in [
            ('course', 'First course', self.course), ('course', 'Second course', self.other_course),
            ('university', 'Campus holiday', None), ('teachers', 'Faculty meeting', None),
        ]:
            author = self.manager.user if audience == 'teachers' else None
            NewsPost.objects.create(audience=audience, title=title, course=course, body='Details', author=author)
        NewsPost.objects.create(audience='teachers', title='Department meeting', body='Details')

        def visible(person):
            self.login(person)
            return {post.title for post in self.client.get(self.news_url).context['page']}

        self.assertEqual(visible(self.student), {'First course', 'Campus holiday'})
        self.assertEqual(visible(self.other_student), {'Second course', 'Campus holiday'})
        self.assertEqual(visible(self.teacher), {'First course', 'Campus holiday', 'Faculty meeting', 'Department meeting'})
        self.assertEqual(visible(self.other_teacher), {'Second course', 'Campus holiday', 'Faculty meeting', 'Department meeting'})
        self.assertEqual(visible(self.manager), {'Campus holiday', 'Faculty meeting'})
        for state in [Enrollment.Status.COMPLETED, Enrollment.Status.WITHDRAWN]:
            self.enrollment.enrollment_status = state
            self.enrollment.save(update_fields=['enrollment_status'])
            self.assertEqual(visible(self.student), {'Campus holiday'})

    def test_manager_news_scope_and_student_cannot_publish(self):
        base = {'title': 'Campus news', 'body': 'Campus details', 'course': self.course.pk}
        self.login(self.student)
        self.assertNotContains(self.client.get(self.news_url), 'Publish news')
        self.assertEqual(self.client.post(self.news_url, {**base, 'audience': 'university'}).status_code, 403)
        self.login(self.manager)
        self.assertEqual(self.client.post(self.news_url, {**base, 'audience': 'course'}).status_code, 400)
        for audience in ['university', 'teachers']:
            self.assertRedirects(self.client.post(self.news_url, {**base, 'audience': audience}), self.news_url)
        self.assertCountEqual(NewsPost.objects.values_list('audience', 'course_id'), [('university', None), ('teachers', None)])
        self.assertContains(self.client.get(reverse('dashboard')), 'Manager workspace')
        self.assertContains(self.client.get(reverse('profile')), '<dd>Manager</dd>', html=True)
        self.assertEqual(self.client.get(reverse('videos')).status_code, 403)

    def test_news_is_escaped_sorted_and_paginated(self):
        NewsPost.objects.bulk_create([
            NewsPost(audience='university', title=f'News item {number:02}', body='<b>Plain text</b>')
            for number in range(21)
        ])
        self.login(self.student)
        response = self.client.get(self.news_url)
        self.assertEqual([post.title for post in response.context['page']][0], 'News item 20')
        self.assertContains(response, '&lt;b&gt;Plain text&lt;/b&gt;', count=20)
        self.assertNotContains(response, 'News item 00')
        self.assertContains(self.client.get(self.news_url, {'page': 2}), 'News item 00')

    def test_search_only_returns_visible_news_and_course_content(self):
        NewsPost.objects.create(audience='university', title='Database fair', body='Details')
        hidden = NewsPost.objects.create(audience='course', course=self.other_course, title='Database private class', body='Details')
        Assignment.objects.create(course=self.course, title='Database practice', description='Lab', due_at=timezone.now())
        Assignment.objects.create(course=self.other_course, title='Database restricted', description='Lab', due_at=timezone.now())
        LearningFile.objects.create(course=self.course, title='Database syllabus', original_name='syllabus.pdf', file='course/syllabus.pdf')
        self.login(self.student)
        # Search lives in the dashboard; the old address redirects there.
        self.assertRedirects(self.client.get(reverse('search'), {'q': ' DATABASE '}),
                             reverse('dashboard') + '?q=DATABASE#search', fetch_redirect_response=False)
        response = self.client.get(reverse('dashboard'), {'q': ' DATABASE '})
        for title in ['Database fair', 'Database practice', 'Database syllabus']:
            self.assertContains(response, title)
        for title in ['Database private class', 'Database restricted']:
            self.assertNotContains(response, title)
        self.assertEqual(self.client.get(self.news_url, {'post': hidden.pk}).status_code, 404)
        self.login(self.manager)
        response = self.client.get(reverse('dashboard'), {'q': 'Database'})
        self.assertContains(response, 'Database fair')
        self.assertNotContains(response, 'Database practice')

    def test_admin_panel_is_manager_only_and_review_updates_queue(self):
        url = reverse('admin_panel')
        self.login(self.student)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.assertRedirects(self.submit_certificate(), self.health_url)
        self.login(self.teacher)
        self.assertEqual(self.client.get(url).status_code, 403)
        certificate = FluorographyCertificate.objects.get()
        review_url = reverse('fluorography_review', args=[certificate.pk])
        self.login(self.manager)
        pending = self.client.get(url)
        self.assertEqual(pending.context['pending_total'], 1)
        self.assertContains(pending, review_url)
        self.assertRedirects(self.client.post(review_url, {'status': 'approved'}), review_url)
        reviewed = self.client.get(url)
        self.assertEqual((reviewed.context['pending_total'], reviewed.context['approved_total']), (0, 1))
        self.assertNotContains(reviewed, review_url)

    def test_certificate_download_is_private_and_upload_ignores_forged_owner_and_status(self):
        self.login(self.student)
        self.assertRedirects(self.submit_certificate(student=self.other_student.pk, status='approved'), self.health_url)
        certificate = FluorographyCertificate.objects.get()
        self.assertEqual((certificate.student, certificate.status), (self.student, 'pending'))
        url = reverse('fluorography_document', args=[certificate.pk])
        response = self.client.get(url)
        self.assertEqual(b''.join(response.streaming_content), b'%PDF-1.7\nTest document')
        self.assertIn('attachment;', response['Content-Disposition'])
        self.assertIn('no-store', response['Cache-Control'])
        self.assertEqual(response['X-Content-Type-Options'], 'nosniff')
        for person, expected in [(self.other_student, 404), (self.teacher, 403), (self.manager, 200)]:
            self.login(person)
            self.assertEqual(self.client.head(url).status_code, expected)
        self.client.logout()
        self.assertRedirects(self.client.get(url), f'{reverse("login")}?next={url}')

    def test_certificate_validation_and_duplicate_pending_submission(self):
        self.login(self.student)
        today = timezone.localdate()
        for examined_on in [today + timedelta(days=1), today - timedelta(days=366), 'invalid']:
            with self.subTest(examined_on=examined_on):
                self.assertEqual(self.submit_certificate(examined_on).status_code, 400)
        for name, data in [('file.svg', b'<svg>'), ('file.pdf', b'not a PDF'), ('file.png', b''),
                           ('file.pdf', b'%PDF-' + b'x' * (10 * 1024 * 1024))]:
            with self.subTest(name=name, size=len(data)):
                self.assertEqual(self.submit_certificate(document=SimpleUploadedFile(name, data)).status_code, 400)
        self.assertFalse(FluorographyCertificate.objects.exists())
        self.assertEqual(list(self.media.rglob('*')), [])
        self.assertRedirects(self.submit_certificate(), self.health_url)
        self.assertEqual(self.submit_certificate().status_code, 409)
        self.assertEqual(FluorographyCertificate.objects.count(), 1)
        self.assertEqual(len(list(self.media.glob('fluorography/*'))), 1)

    def test_certificate_upload_in_profile_is_separate_from_profile_edits(self):
        profile_url = reverse('profile')
        self.login(self.student)
        profile = self.client.get(profile_url)
        self.assertContains(profile, '<h2>Fluorography</h2>', html=True)
        self.assertNotContains(profile, f'href="{self.health_url}"')

        data = {'action': 'fluorography', 'examined_on': timezone.localdate(), 'full_name': 'Forged'}
        invalid = self.client.post(profile_url, data)
        self.assertEqual(invalid.status_code, 400)
        self.assertIn('document', invalid.context['fluorography']['form'].errors)
        self.assertFalse(invalid.context['form'].is_bound)

        data['document'] = SimpleUploadedFile('certificate.pdf', b'%PDF-1.7\nTest document')
        self.assertRedirects(self.client.post(profile_url, data), profile_url + '#fluorography')
        self.student.refresh_from_db()
        self.assertNotEqual(self.student.full_name, 'Forged')
        self.assertContains(self.client.get(profile_url), 'Awaiting review')
        self.assertNotContains(self.client.get(profile_url), 'Send for review')

        self.login(self.teacher)
        self.assertNotContains(self.client.get(profile_url), '<h2>Fluorography</h2>', html=True)
        self.assertEqual(self.client.post(profile_url, {'action': 'fluorography'}).status_code, 403)

    def test_failed_database_write_removes_stored_certificate(self):
        self.login(self.student)
        with patch.object(FluorographyCertificate, 'save', side_effect=DatabaseError), self.assertRaises(DatabaseError):
            self.submit_certificate()
        self.assertFalse(FluorographyCertificate.objects.exists())
        self.assertEqual(list(self.media.glob('fluorography/*')), [])

    def test_review_return_resubmit_and_approve(self):
        self.login(self.student)
        self.assertRedirects(self.submit_certificate(), self.health_url)
        first = FluorographyCertificate.objects.get()
        review_url = reverse('fluorography_review', args=[first.pk])
        self.assertEqual(self.client.post(review_url, {'status': 'approved'}).status_code, 403)
        self.login(self.teacher)
        self.assertEqual(self.client.get(self.health_url).status_code, 403)
        self.assertEqual(self.client.get(review_url).status_code, 403)
        self.login(self.manager)
        roster = self.client.get(self.health_url)
        self.assertContains(roster, 'No submission')
        self.assertContains(roster, 'Review certificate')
        self.assertContains(roster, review_url)
        self.assertEqual(self.client.post(review_url, {'status': 'returned'}).status_code, 400)
        self.assertRedirects(self.client.post(review_url, {'status': 'returned', 'review_note': 'Scan the full page.'}), review_url)
        self.assertEqual(self.client.post(review_url, {'status': 'approved'}).status_code, 409)
        first.refresh_from_db()
        self.assertEqual((first.status, first.reviewed_by), ('returned', self.manager))
        self.login(self.student)
        self.assertContains(self.client.get(self.health_url), 'Scan the full page.')
        self.assertRedirects(self.submit_certificate(first.examined_on), self.health_url)
        second = FluorographyCertificate.objects.exclude(pk=first.pk).get()
        self.login(self.manager)
        second_url = reverse('fluorography_review', args=[second.pk])
        self.assertRedirects(self.client.post(second_url, {'status': 'approved'}), second_url)
        self.login(self.student)
        self.assertContains(self.client.get(self.health_url), 'Current')
        self.assertEqual(self.submit_certificate(first.examined_on).status_code, 400)

    def test_current_certificate_remains_valid_while_renewal_is_pending(self):
        approved = FluorographyCertificate.objects.create(
            student=self.student, examined_on=date(2024, 2, 29), document='fluorography/old.pdf',
            status='approved', reviewed_at=timezone.now(), reviewed_by=self.manager,
        )
        self.assertEqual(approved.expires_on, date(2025, 2, 28))
        self.login(self.student)
        with patch('attendance.campus.timezone.localdate', return_value=date(2025, 2, 27)):
            self.assertRedirects(self.submit_certificate(date(2025, 2, 26)), self.health_url)
            page = self.client.get(self.health_url)
            self.assertContains(page, 'Current')
            self.assertContains(page, 'Awaiting review')
        with patch('attendance.campus.timezone.localdate', return_value=date(2025, 2, 28)):
            self.assertContains(self.client.get(self.health_url), 'Expired')
            self.assertTrue(self.client.get(self.health_url).context['pending'])

    def test_database_rejects_inconsistent_audience_review_and_duplicate_pending(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            NewsPost.objects.create(audience='university', course=self.course, title='Invalid', body='Invalid')
        data = {'student': self.student, 'examined_on': timezone.localdate(), 'document': 'fluorography/test.pdf'}
        with self.assertRaises(IntegrityError), transaction.atomic():
            FluorographyCertificate.objects.create(**data, status='approved')
        FluorographyCertificate.objects.create(**data)
        with self.assertRaises(IntegrityError), transaction.atomic():
            FluorographyCertificate.objects.create(**data)

    def test_campus_writes_require_csrf(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.teacher.user)
        self.assertEqual(client.post(self.news_url, {'course': self.course.pk}).status_code, 403)
        client.force_login(self.student.user)
        self.assertEqual(client.post(self.health_url).status_code, 403)
        client.force_login(self.manager.user)
        self.assertEqual(client.post(reverse('fluorography_review', args=[1]), {'status': 'approved'}).status_code, 403)

    def test_demo_manager_flag_preserves_existing_unrelated_account(self):
        get_user_model().objects.create_user('manager', password=TEST_PASSWORD)
        with self.assertRaises(CommandError):
            call_command('seed_demo', with_demo_manager=True)
        self.assertFalse(Manager.objects.filter(user__username='manager').exists())
