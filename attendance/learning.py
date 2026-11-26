"""Course learning workflows. Every file and mutation uses course membership checks."""
import json
import math
import mimetypes
import re
from pathlib import Path

from django.conf import settings as django_settings
from django.contrib import messages
from django.contrib.auth import update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import PasswordChangeForm
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Count, Q
from django.http import FileResponse, Http404, HttpResponse, JsonResponse, StreamingHttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import content_disposition_header
from django.utils.translation import gettext as _
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from .academics import absence_summary, attendance_totals, passing_attempts
from .learning_forms import AssignmentForm, ProfileForm, RenameForm, ResourceForm, ReviewForm, SettingsForm, SubmissionForm
from .models import (AccountSettings, Assignment, Course, Enrollment, LearningFile, Notification,
                     QuizAttempt, Submission, VideoLecture, VideoProgress)
from .views import account, query_id, workspace_context


def available_courses(person, role):
    if role == 'teacher':
        return Course.objects.filter(teacher=person)
    return Course.objects.filter(enrollments__student=person,
        enrollments__enrollment_status__in=[Enrollment.Status.ACTIVE, Enrollment.Status.COMPLETED])


def selected_context(request, section):
    person, role = account(request.user)
    courses = available_courses(person, role)
    course_id = query_id(request, 'course')
    course = get_object_or_404(courses, pk=course_id) if course_id else courses.first()
    context = workspace_context(person, role, section, course)
    context['courses'] = courses
    return person, role, course, context


def membership(request, course_id, section):
    person, role = account(request.user)
    course = get_object_or_404(available_courses(person, role), pk=course_id)
    context = workspace_context(person, role, section, course)
    enrollment = None if role == 'teacher' else get_object_or_404(Enrollment, student=person, course=course)
    return person, role, course, enrollment, context


def active_student(role, enrollment):
    if role != 'student' or enrollment.enrollment_status != Enrollment.Status.ACTIVE:
        raise PermissionDenied


def passed_videos(enrollment):
    return set(passing_attempts().filter(enrollment=enrollment).values_list('video_id', flat=True))


def video_unlocked(video, enrollment):
    previous = VideoLecture.objects.filter(lesson__course_id=video.lesson.course_id).filter(
        Q(lesson__lesson_date__lt=video.lesson.lesson_date) |
        Q(lesson__lesson_date=video.lesson.lesson_date, lesson_id__lt=video.lesson_id))
    return not set(previous.values_list('pk', flat=True)) - passed_videos(enrollment)


def store_files(files, course, **parent):
    title = parent.pop('title', '')
    for upload in files:
        LearningFile.objects.create(course=course, file=upload, original_name=Path(upload.name).name[:255],
                                   title=title or Path(upload.name).name[:150], **parent)


def notify(user, preference, text, url):
    preferences = AccountSettings.objects.filter(user=user).first()
    if preferences is None or getattr(preferences, preference):
        Notification.objects.create(user=user, text=text[:300], url=url)


@login_required
@require_GET
def videos(request):
    person, role, course, context = selected_context(request, 'videos')
    rows = []
    if course:
        lectures = VideoLecture.objects.filter(lesson__course=course).select_related('lesson')
        if role == 'teacher':
            watched_counts = dict(VideoProgress.objects.filter(
                video__lesson__course=course, enrollment__course=course, watched_at__isnull=False,
            ).order_by().values('video_id').annotate(total=Count('pk')).values_list('video_id', 'total'))
            passed_counts = dict(passing_attempts().filter(
                video__lesson__course=course, enrollment__course=course,
            ).order_by().values('video_id').annotate(total=Count('enrollment', distinct=True)).values_list('video_id', 'total'))
            context['student_count'] = course.enrollments.count()
            rows = [{'video': video, 'watched_count': watched_counts.get(video.pk, 0),
                     'passed_count': passed_counts.get(video.pk, 0)} for video in lectures]
        else:
            enrollment = Enrollment.objects.get(student=person, course=course)
            passed = passed_videos(enrollment)
            progress = {item.video_id: item for item in VideoProgress.objects.filter(enrollment=enrollment)}
            unlocked = True
            for video in lectures:
                rows.append({'video': video, 'unlocked': unlocked, 'passed': video.pk in passed,
                             'progress': progress.get(video.pk)})
                unlocked = unlocked and video.pk in passed
    context['video_rows'] = rows
    return render(request, 'learning/videos.html', context)


@login_required
@require_http_methods(['GET', 'POST'])
def video_detail(request, video_id):
    video = get_object_or_404(VideoLecture.objects.select_related('lesson__course'), pk=video_id)
    person, role, course, enrollment, context = membership(request, video.lesson.course_id, 'videos')
    if enrollment and not video_unlocked(video, enrollment):
        raise PermissionDenied(_("Pass the previous video tests to unlock this lesson."))
    if enrollment:
        attendance = attendance_totals(Enrollment.objects.filter(pk=enrollment.pk)).get()
        context["absence"] = absence_summary(attendance.absent, attendance.marked)
    questions = list(video.questions.all()) if enrollment else []
    progress = VideoProgress.objects.filter(video=video, enrollment=enrollment).first() if enrollment else None
    status = 200
    if request.method == 'POST':
        active_student(role, enrollment)
        with transaction.atomic():
            Enrollment.objects.select_for_update().get(pk=enrollment.pk)
            progress = VideoProgress.objects.filter(video=video, enrollment=enrollment).first()
            answers = {str(q.pk): request.POST.get(f'question_{q.pk}') for q in questions}
            if not progress or not progress.watched_at:
                context['quiz_error'] = _("Watch at least 90% of the video before taking the test.")
                status = 400
            elif not questions or any(answer not in {'1', '2', '3', '4'} for answer in answers.values()):
                context['quiz_error'] = _("Answer every question. Choose one of the four options.")
                status = 400
            else:
                attempt = QuizAttempt.objects.create(enrollment=enrollment, video=video,
                    correct_answers=sum(int(answers[str(q.pk)]) == q.correct_option for q in questions),
                    total_questions=len(questions), answers=answers)
                messages.success(request, _("Test passed. The next video is unlocked.") if attempt.passed
                                 else _("Less than 50%. Review the video and try again."))
                return redirect('video_detail', video_id=video.pk)
    context.update(video=video, progress=progress,
        can_track=bool(enrollment and enrollment.enrollment_status == Enrollment.Status.ACTIVE),
        question_rows=[{'question': q, 'options': [(i, getattr(q, f'option_{i}')) for i in range(1, 5)],
                        'selected': request.POST.get(f'question_{q.pk}')} for q in questions],
        attempts=QuizAttempt.objects.filter(video=video, enrollment=enrollment)[:10] if enrollment else [],
        can_take_test=bool(enrollment and enrollment.enrollment_status == Enrollment.Status.ACTIVE and progress and progress.watched_at))
    if role == 'teacher':
        progresses = {p.enrollment_id: p for p in VideoProgress.objects.filter(video=video, enrollment__course=course)}
        latest, passed = {}, set()
        for attempt in QuizAttempt.objects.filter(video=video, enrollment__course=course):
            latest.setdefault(attempt.enrollment_id, attempt)
            if attempt.passed:
                passed.add(attempt.enrollment_id)
        student_rows = []
        for student_enrollment in course.enrollments.select_related('student').order_by('student__full_name'):
            student_progress = progresses.get(student_enrollment.pk)
            watched_seconds = student_progress.watched_seconds if student_progress else 0
            student_rows.append({
                'enrollment': student_enrollment,
                'progress': student_progress,
                'watched_percent': min(100, int(100 * watched_seconds / video.duration_seconds)),
                'attempt': latest.get(student_enrollment.pk),
                'passed': student_enrollment.pk in passed,
            })
        context['student_rows'] = student_rows
    return render(request, 'learning/video_detail.html', context, status=status)


@login_required
@require_POST
def video_watch(request, video_id):
    video = get_object_or_404(VideoLecture.objects.select_related('lesson'), pk=video_id)
    person, role, course, enrollment, context = membership(request, video.lesson.course_id, 'videos')
    active_student(role, enrollment)
    if not video_unlocked(video, enrollment):
        raise PermissionDenied
    try:
        data = json.loads(request.body)
        position = float(data['position'])
        action = data['action']
        if not math.isfinite(position) or not 0 <= position <= video.duration_seconds + 1 or action not in {'start', 'tick', 'pause'}:
            raise ValueError
    except (ValueError, KeyError, TypeError, UnicodeDecodeError):
        return JsonResponse({'error': 'Invalid playback progress.'}, status=400)
    with transaction.atomic():
        Enrollment.objects.select_for_update().get(pk=enrollment.pk)
        progress, created = VideoProgress.objects.get_or_create(enrollment=enrollment, video=video)
        now = timezone.now()
        elapsed = max(0, (now - progress.last_ping_at).total_seconds()) if progress.last_ping_at else 0
        delta = position - progress.last_position
        # Allow normal playback up to 2x; seeking cannot immediately earn watch time.
        if action != 'start' and progress.last_ping_at and 0 <= delta <= elapsed * 2 + 2:
            progress.watched_seconds = min(video.duration_seconds, progress.watched_seconds + min(elapsed * 2, delta, 30))
        progress.last_position = position
        progress.last_ping_at = None if action == 'pause' else now
        if progress.watched_seconds >= video.duration_seconds * .9 and not progress.watched_at:
            progress.watched_at = now
        progress.save()
    return JsonResponse({'watched': bool(progress.watched_at), 'watched_seconds': progress.watched_seconds})


def private_file(field, request, *, filename=None, inline=False, video=False):
    """Stream private local files, including single byte ranges for HTML5 video."""
    try:
        handle = field.open('rb')
        size = field.size
    except (FileNotFoundError, OSError, ValueError):
        raise Http404(_("File is unavailable."))
    filename = filename or Path(field.name).name
    mime = mimetypes.guess_type(filename)[0] or 'application/octet-stream'
    if video:
        mime = 'video/mp4'
    elif inline:
        head = handle.read(12)
        handle.seek(0)
        signatures = {'application/pdf': head.startswith(b'%PDF-'), 'image/png': head.startswith(b'\x89PNG\r\n\x1a\n'),
                      'image/jpeg': head.startswith(b'\xff\xd8\xff'), 'image/webp': head[:4] == b'RIFF' and head[8:12] == b'WEBP'}
        inline = signatures.get(mime, False)
    range_header = request.headers.get('Range') if video else None
    if range_header:
        match = re.fullmatch(r'bytes=(\d*)-(\d*)', range_header)
        if not match or not any(match.groups()) or size == 0 or len(range_header) > 100:
            handle.close()
            return HttpResponse(status=416, headers={'Content-Range': f'bytes */{size}'})
        first, last = match.groups()
        start = int(first) if first else max(0, size - int(last))
        end = min(int(last), size - 1) if first and last else size - 1
        if start >= size or end < start:
            handle.close()
            return HttpResponse(status=416, headers={'Content-Range': f'bytes */{size}'})
        handle.seek(start)

        def chunks():
            remaining = end - start + 1
            try:
                while remaining:
                    block = handle.read(min(65536, remaining))
                    if not block:
                        break
                    remaining -= len(block)
                    yield block
            finally:
                handle.close()
        response = StreamingHttpResponse(chunks(), status=206, content_type=mime)
        response['Content-Range'] = f'bytes {start}-{end}/{size}'
        response['Content-Length'] = end - start + 1
        response._resource_closers.append(handle.close)
    else:
        response = FileResponse(handle, as_attachment=not inline and not video, filename=filename, content_type=mime)
    response['Content-Disposition'] = content_disposition_header(not inline and not video, filename)
    response['X-Content-Type-Options'] = 'nosniff'
    response['Cache-Control'] = 'private, no-store'
    if video:
        response['Accept-Ranges'] = 'bytes'
    return response


@login_required
@require_http_methods(['GET', 'HEAD'])
def video_file(request, video_id):
    video = get_object_or_404(VideoLecture.objects.select_related('lesson'), pk=video_id)
    person, role, course, enrollment, context = membership(request, video.lesson.course_id, 'videos')
    if enrollment and not video_unlocked(video, enrollment):
        raise PermissionDenied
    return private_file(video.file, request, video=True)


@login_required
@require_GET
def assignments(request):
    person, role, course, context = selected_context(request, 'assignments')
    items = list(course.assignments.all()) if course else []
    submissions = {s.assignment_id: s for s in Submission.objects.filter(enrollment__student=person)} if role == 'student' else {}
    context['assignment_rows'] = [{'assignment': a, 'submission': submissions.get(a.pk),
                                   'count': a.submissions.count() if role == 'teacher' else None} for a in items]
    return render(request, 'learning/assignments.html', context)


@login_required
@require_http_methods(['GET', 'POST'])
def assignment_edit(request, course_id, assignment_id=None):
    person, role, course, enrollment, context = membership(request, course_id, 'assignments')
    if role != 'teacher':
        raise PermissionDenied
    item = get_object_or_404(Assignment, pk=assignment_id, course=course) if assignment_id else Assignment(course=course)
    form = AssignmentForm(request.POST or None, request.FILES or None, instance=item)
    if request.method == 'POST' and form.is_valid():
        with transaction.atomic():
            creating = item.pk is None
            item = form.save()
            store_files(form.cleaned_data['files'], course, assignment=item)
            if creating:
                for enrollment in course.enrollments.filter(enrollment_status=Enrollment.Status.ACTIVE).select_related('student__user'):
                    notify(enrollment.student.user, 'notify_assignments', _("New assignment: %(title)s") % {'title': item.title},
                           reverse('assignment_detail', args=[item.pk]))
        messages.success(request, _("Assignment saved."))
        return redirect('assignment_detail', assignment_id=item.pk)
    context.update(form=form, assignment=item)
    return render(request, 'learning/assignment_edit.html', context, status=400 if request.method == 'POST' else 200)


@login_required
@require_http_methods(['GET', 'POST'])
def assignment_detail(request, assignment_id):
    item = get_object_or_404(Assignment.objects.select_related('course'), pk=assignment_id)
    person, role, course, enrollment, context = membership(request, item.course_id, 'assignments')
    submission = Submission.objects.filter(assignment=item, enrollment=enrollment).first() if enrollment else None
    form = SubmissionForm(request.POST or None, request.FILES or None, instance=submission)
    status = 200
    if request.method == 'POST':
        active_student(role, enrollment)
        with transaction.atomic():
            Enrollment.objects.select_for_update().get(pk=enrollment.pk)
            submission = Submission.objects.select_for_update().filter(assignment=item, enrollment=enrollment).first()
            if submission and submission.reviewed_at:
                messages.error(request, _("This answer has already been reviewed and cannot be changed."))
                return redirect('assignment_detail', assignment_id=item.pk)
            form = SubmissionForm(request.POST, request.FILES, instance=submission)
            if form.is_valid():
                if submission and submission.attachments.count() + len(form.cleaned_data['files']) > 10:
                    form.add_error('files', _("A submission can contain at most 10 files."))
                else:
                    answer = form.save(commit=False)
                    answer.assignment = item
                    answer.enrollment = enrollment
                    answer.submitted_at = timezone.now()
                    answer.save()
                    store_files(form.cleaned_data['files'], course, submission=answer)
                    messages.success(request, _("Your answer has been submitted."))
                    return redirect('assignment_detail', assignment_id=item.pk)
            status = 400
    context.update(assignment=item, submission=submission, form=form,
                   can_submit=bool(enrollment and enrollment.enrollment_status == Enrollment.Status.ACTIVE and not (submission and submission.reviewed_at)))
    if role == 'teacher':
        answers = {s.enrollment_id: s for s in item.submissions.select_related('enrollment__student')}
        context['submission_rows'] = [{'enrollment': e, 'submission': answers.get(e.pk)}
            for e in course.enrollments.select_related('student').order_by('student__full_name')]
    return render(request, 'learning/assignment_detail.html', context, status=status)


@login_required
@require_http_methods(['GET', 'POST'])
def submission_review(request, submission_id):
    answer = get_object_or_404(Submission.objects.select_related('assignment__course', 'enrollment__student'), pk=submission_id)
    person, role, course, enrollment, context = membership(request, answer.assignment.course_id, 'assignments')
    if role != 'teacher':
        raise PermissionDenied
    status = 200
    revision = answer.reviewed_at.isoformat() if answer.reviewed_at else answer.submitted_at.isoformat()
    form = ReviewForm(request.POST or None, initial={'score': answer.score, 'feedback': answer.feedback, 'revision': revision})
    if request.method == 'POST' and form.is_valid():
        with transaction.atomic():
            Enrollment.objects.select_for_update().get(pk=answer.enrollment_id)
            answer = Submission.objects.select_for_update().select_related('assignment', 'enrollment__student__user').get(pk=answer.pk)
            current = answer.reviewed_at.isoformat() if answer.reviewed_at else answer.submitted_at.isoformat()
            if form.cleaned_data['revision'] != current:
                form.add_error(None, _("This submission changed. Reload the page before reviewing it."))
                status = 409
            else:
                answer.score = form.cleaned_data['score']
                answer.feedback = form.cleaned_data['feedback']
                answer.reviewed_at = timezone.now()
                answer.save()
                notify(answer.enrollment.student.user, 'notify_grades', _("Assignment reviewed: %(title)s") % {'title': answer.assignment.title},
                       reverse('assignment_detail', args=[answer.assignment_id]))
                messages.success(request, _("Grade and feedback saved."))
                return redirect('assignment_detail', assignment_id=answer.assignment_id)
    elif request.method == 'POST':
        status = 400
    context.update(submission=answer, assignment=answer.assignment, form=form)
    return render(request, 'learning/submission_review.html', context, status=status)


@login_required
@require_http_methods(['GET', 'POST'])
def resources(request):
    person, role, course, context = selected_context(request, 'resources')
    form = ResourceForm(request.POST or None, request.FILES or None)
    if request.method == 'POST':
        if role != 'teacher' or course is None:
            raise PermissionDenied
        if form.is_valid():
            with transaction.atomic():
                for upload in form.cleaned_data['files']:
                    store_files([upload], course, title=form.cleaned_data['title'])
            messages.success(request, _("Materials uploaded."))
            return redirect(reverse('resources') + f'?course={course.pk}')
    context.update(form=form, resources=LearningFile.objects.filter(course=course, assignment=None, submission=None) if course else [])
    return render(request, 'learning/resources.html', context, status=400 if request.method == 'POST' else 200)


def permitted_file(request, file_id):
    item = get_object_or_404(LearningFile.objects.select_related('submission__enrollment', 'assignment'), pk=file_id)
    person, role, course, enrollment, context = membership(request, item.course_id, 'resources')
    if item.submission_id and role == 'student' and item.submission.enrollment_id != enrollment.pk:
        raise Http404
    return item, role, enrollment, context


@login_required
@require_http_methods(['GET', 'HEAD'])
def file_download(request, file_id):
    item, role, enrollment, context = permitted_file(request, file_id)
    return private_file(item.file, request, filename=item.original_name, inline=request.GET.get('preview') == '1')


@login_required
@require_http_methods(['GET', 'POST'])
def file_edit(request, file_id):
    item, role, enrollment, context = permitted_file(request, file_id)
    if role != 'teacher' or item.submission_id:
        raise PermissionDenied
    form = RenameForm(request.POST or None, initial={'title': item.title})
    if request.method == 'POST' and form.is_valid():
        item.title = form.cleaned_data['title']
        item.save(update_fields=['title'])
        return redirect(reverse('resources') + f'?course={item.course_id}')
    context.update(form=form, file=item)
    return render(request, 'learning/file_edit.html', context, status=400 if request.method == 'POST' else 200)


@login_required
@require_POST
def file_delete(request, file_id):
    item, role, enrollment, context = permitted_file(request, file_id)
    if role != 'teacher' or item.submission_id:
        raise PermissionDenied
    course_id, assignment_id = item.course_id, item.assignment_id
    storage, name = item.file.storage, item.file.name
    with transaction.atomic():
        item.delete()
        transaction.on_commit(lambda: storage.delete(name))
    messages.success(request, _("File deleted."))
    return redirect('assignment_detail', assignment_id=assignment_id) if assignment_id else redirect(reverse('resources') + f'?course={course_id}')


@login_required
@require_http_methods(['GET', 'POST'])
def profile(request):
    person, role = account(request.user)
    preferences, _created = AccountSettings.objects.get_or_create(user=request.user)
    form = ProfileForm(request.POST or None, request.FILES or None, instance=preferences, person=person, role=role)
    if request.method == 'POST' and form.is_valid():
        with transaction.atomic():
            previous_avatar = AccountSettings.objects.get(pk=preferences.pk).avatar
            if form.cleaned_data['remove_avatar']:
                form.instance.avatar = ''
            form.save()
            if previous_avatar and previous_avatar.name != form.instance.avatar.name:
                transaction.on_commit(lambda: previous_avatar.storage.delete(previous_avatar.name))
            person.full_name = form.cleaned_data['full_name']
            person.email = form.cleaned_data['email']
            person.save(update_fields=['full_name', 'email'])
            request.user.email = person.email
            request.user.save(update_fields=['email'])
        messages.success(request, _("Profile updated."))
        return redirect('profile')
    context = workspace_context(person, role, 'profile')
    context.update(form=form, preferences=preferences)
    return render(request, 'profile.html', context, status=400 if request.method == 'POST' else 200)


@login_required
@require_http_methods(['GET', 'POST'])
def settings(request):
    person, role = account(request.user)
    preferences, _created = AccountSettings.objects.get_or_create(user=request.user)
    form = SettingsForm(instance=preferences)
    password_form = PasswordChangeForm(request.user)
    status = 200
    if request.method == 'POST':
        if request.POST.get('action') == 'password':
            password_form = PasswordChangeForm(request.user, request.POST)
            if password_form.is_valid():
                user = password_form.save()
                update_session_auth_hash(request, user)
                messages.success(request, _("Password changed."))
                return redirect('settings')
        elif request.POST.get('action') == 'notifications':
            form = SettingsForm(request.POST, instance=preferences)
            if form.is_valid():
                form.save()
                messages.success(request, _("Settings saved."))
                return redirect('settings')
        status = 400
    context = workspace_context(person, role, 'settings')
    context.update(form=form, password_form=password_form, app_version=django_settings.APP_VERSION)
    return render(request, 'learning/settings.html', context, status=status)


@login_required
@require_GET
def avatar(request):
    preferences = get_object_or_404(AccountSettings, user=request.user)
    if not preferences.avatar:
        raise Http404
    return private_file(preferences.avatar, request, inline=True)


@login_required
@require_POST
def notification_read(request, notification_id):
    notification = get_object_or_404(Notification, pk=notification_id, user=request.user)
    notification.read_at = timezone.now()
    notification.save(update_fields=['read_at'])
    return redirect(notification.url)
