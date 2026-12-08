"""Run with manage.py test attendance.browser_tests and Playwright installed."""
import os
from datetime import date
from secrets import token_urlsafe
from tempfile import TemporaryDirectory

from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test import override_settings
from django.utils import timezone
from playwright.sync_api import expect, sync_playwright

from .models import Course, Enrollment, Lesson, Manager, Student, Teacher


class CampusBrowserTests(StaticLiveServerTestCase):
    password = token_urlsafe(12)

    @classmethod
    def setUpClass(cls):
        media = TemporaryDirectory(prefix='minilms-browser-')
        cls.addClassCleanup(media.cleanup)
        media_override = override_settings(MEDIA_ROOT=media.name)
        media_override.enable()
        cls.addClassCleanup(media_override.disable)
        super().setUpClass()

    def setUp(self):
        profiles = {}
        for username, model in [('teacher', Teacher), ('manager', Manager), ('student', Student), ('peer', Student)]:
            user = get_user_model().objects.create_user(username, password=self.password)
            profiles[username] = model.objects.create(user=user, full_name=username.title(), email=f'{username}@example.com')
        course = Course.objects.create(course_code='BROWSER', course_title='Browser Test Course',
                                       teacher=profiles['teacher'], semester='Fall')
        self.lesson = Lesson.objects.create(course=course, lesson_date=timezone.localdate(), topic='Browser test lesson', room='100')
        Enrollment.objects.create(student=profiles['student'], course=course, enrolled_on=date(2026, 9, 1))
        self.course_id = str(course.pk)
        self.page_errors = []
        playwright = sync_playwright().start()
        self.addCleanup(playwright.stop)
        self.browser = playwright.chromium.launch(channel=os.getenv('MINILMS_BROWSER_CHANNEL', 'chrome'))
        self.addCleanup(self.browser.close)

    def tearDown(self):
        self.assertEqual(self.page_errors, [])

    def signed_in_page(self, username, *, mobile=False):
        viewport = {'width': 390, 'height': 844} if mobile else {'width': 1440, 'height': 900}
        context = self.browser.new_context(viewport=viewport, is_mobile=mobile, has_touch=mobile, locale='en-US')
        self.addCleanup(context.close)
        page = context.new_page()
        page.set_default_timeout(8_000)
        page.on('pageerror', lambda error: self.page_errors.append(error))
        page.goto(f'{self.live_server_url}/login/')
        page.get_by_label('Username').fill(username)
        page.get_by_label('Password', exact=True).fill(self.password)
        page.get_by_role('button', name='Sign in').click()
        expect(page.get_by_role('heading', name='Dashboard')).to_be_visible()
        return page

    def open_section(self, page, name):
        page.get_by_role('navigation', name='Main navigation').get_by_role('link', name=name, exact=True).click()
        expect(page.get_by_role('heading', name=name, exact=True)).to_be_visible()

    def publish(self, page, title, field, value):
        page.locator('summary').click()
        page.get_by_label(field).select_option(value)
        page.get_by_label('Title').fill(title)
        page.get_by_label('Announcement').fill('First line\nSecond line')
        page.get_by_role('button', name='Publish', exact=True).click()
        expect(page.get_by_role('heading', name=title)).to_be_visible()

    def upload(self, page):
        page.get_by_label('Examination date').fill(timezone.localdate().isoformat())
        page.get_by_label('Certificate file').set_input_files({
            'name': 'sample.pdf', 'mimeType': 'application/pdf', 'buffer': b'%PDF-1.7\nTest document',
        })
        page.get_by_role('button', name='Send for review').click()
        expect(page.locator('#fluorography').get_by_text('Awaiting review', exact=True)).to_be_visible()

    def test_news_publication_and_role_visibility(self):
        teacher = self.signed_in_page('teacher')
        self.open_section(teacher, 'News')
        self.publish(teacher, 'Course reminder', 'Course', self.course_id)
        manager = self.signed_in_page('manager')
        self.open_section(manager, 'News')
        self.publish(manager, 'Campus announcement', 'Audience', 'university')
        self.publish(manager, 'Faculty meeting', 'Audience', 'teachers')
        expect(manager.get_by_text('Course reminder')).to_have_count(0)
        teacher.reload()
        expect(teacher.get_by_role('heading', name='Faculty meeting')).to_be_visible()
        student = self.signed_in_page('student', mobile=True)
        self.open_section(student, 'News')
        expect(student.get_by_role('heading', name='Course reminder')).to_be_visible()
        expect(student.get_by_role('heading', name='Campus announcement')).to_be_visible()
        expect(student.get_by_text('Faculty meeting')).to_have_count(0)
        expect(student.get_by_text('Publish news')).to_have_count(0)
        peer = self.signed_in_page('peer')
        self.open_section(peer, 'News')
        expect(peer.get_by_role('heading', name='Campus announcement')).to_be_visible()
        expect(peer.get_by_text('Course reminder')).to_have_count(0)

    def test_mobile_certificate_upload_review_and_resubmission(self):
        student = self.signed_in_page('student', mobile=True)
        self.open_section(student, 'Profile')
        student.get_by_role('tab', name='Fluorography').click()
        expect(student.get_by_role('heading', name='Fluorography', exact=True)).to_be_visible()
        self.upload(student)
        expect(student.get_by_role('button', name='Send for review')).to_have_count(0)
        manager = self.signed_in_page('manager', mobile=True)
        self.open_section(manager, 'Fluorography')
        expect(manager.get_by_text('No submission', exact=True)).to_be_visible()
        self.assertTrue(manager.evaluate('document.documentElement.scrollWidth <= innerWidth'))
        manager.get_by_role('link', name='Review certificate').click()
        with manager.expect_download() as downloaded:
            manager.get_by_role('link', name='Download certificate').click()
        self.assertTrue(downloaded.value.path().read_bytes().startswith(b'%PDF-1.7'))
        manager.get_by_label('Decision').select_option('returned')
        manager.get_by_role('button', name='Save review').click()
        expect(manager.get_by_text('Explain what the student needs to correct.')).to_be_visible()
        manager.get_by_label('Note for the student').fill('Please upload a clearer copy.')
        manager.get_by_role('button', name='Save review').click()
        expect(manager.get_by_text('Returned for correction', exact=True)).to_be_visible()
        student.reload()
        expect(student.locator('#fluorography').get_by_text('Please upload a clearer copy.')).to_be_visible()
        self.upload(student)
        manager.get_by_role('link', name='Back to student certificates').click()
        manager.get_by_role('link', name='Review certificate').click()
        manager.get_by_label('Decision').select_option('approved')
        manager.get_by_role('button', name='Save review').click()
        expect(manager.get_by_text('Accepted', exact=True)).to_be_visible()
        student.reload()
        expect(student.locator('#fluorography').get_by_text('Current', exact=True)).to_be_visible()
        student.get_by_role('tab', name='Submission history').click()
        expect(student.locator('#history').get_by_text('Returned for correction', exact=True)).to_be_visible()

    def test_localized_mobile_navigation_and_dark_theme(self):
        page = self.signed_in_page('student', mobile=True)
        self.open_section(page, 'News')
        page.get_by_role('button', name='Dark theme').click()
        expect(page.locator('html')).to_have_attribute('data-theme', 'dark')
        page.locator('#language').select_option('ru')
        expect(page.get_by_role('heading', name='Новости', exact=True)).to_be_visible()
        expect(page.locator('html')).to_have_attribute('data-theme', 'dark')
        page.locator('#language').select_option('kk')
        expect(page.get_by_role('heading', name='Жаңалықтар', exact=True)).to_be_visible()
        page.get_by_role('link', name='Профиль', exact=True).click()
        page.get_by_role('tab', name='Флюорография').click()
        expect(page.get_by_role('heading', name='Флюорография', exact=True)).to_be_visible()
        self.assertTrue(page.evaluate('document.documentElement.scrollWidth <= innerWidth'))

    def test_existing_attendance_and_student_journal_navigation(self):
        teacher = self.signed_in_page('teacher')
        self.open_section(teacher, 'Attendance')
        expect(teacher.get_by_role('heading', name='Choose a lesson')).to_be_visible()
        teacher.locator('#lesson-select').select_option(str(self.lesson.pk))
        group = teacher.get_by_role('group', name='Attendance for Student')
        group.get_by_text('Present', exact=True).click()
        teacher.get_by_role('button', name='Save attendance').click()
        expect(group.get_by_role('radio', name='Present', exact=True)).to_be_checked()
        self.open_section(teacher, 'Journal')
        expect(teacher.get_by_role('table').get_by_text('Present', exact=True)).to_be_visible()
        student = self.signed_in_page('student', mobile=True)
        self.open_section(student, 'My journal')
        expect(student.get_by_role('rowheader', name='Browser test lesson')).to_be_visible()
        expect(student.get_by_role('cell', name='Present', exact=True)).to_be_visible()
