from pathlib import Path

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Prefetch, Q
from django.http import HttpResponseNotAllowed
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.translation import gettext as _
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods

from .campus_forms import FluorographyReviewForm, FluorographyUploadForm, NewsForm
from .files import private_file
from .models import Enrollment, FluorographyCertificate, NewsPost, Student
from .workspace import account, query_id, workspace_context


def visible_news(person, role):
    audience = NewsPost.Audience
    visible = Q(audience=audience.UNIVERSITY)
    if role == 'teacher':
        visible |= Q(audience=audience.TEACHERS) | Q(course__teacher=person)
    elif role == 'manager':
        visible |= Q(audience=audience.TEACHERS, author_id=person.user_id)
    else:
        enrolled = Enrollment.objects.filter(student=person, enrollment_status=Enrollment.Status.ACTIVE)
        visible |= Q(course_id__in=enrolled.values('course_id'))
    return NewsPost.objects.filter(visible)


@login_required
@never_cache
@require_http_methods(['GET', 'POST'])
def news(request):
    person, role = account(request.user, allow_manager=True)
    audience = NewsPost.Audience
    form = None
    if role in ('teacher', 'manager'):
        form = NewsForm(request.POST if request.method == 'POST' else None, person=person, role=role)
    if request.method == 'POST':
        if form is None:
            raise PermissionDenied
        if form.is_valid():
            data = form.cleaned_data
            NewsPost.objects.create(author=request.user, audience=data.get('audience', audience.COURSE),
                                    course=data.get('course'), title=data['title'], body=data['body'])
            messages.success(request, _("News published."))
            return redirect('news')

    posts = visible_news(person, role).select_related('course', 'author__teacher', 'author__manager')
    post_id = query_id(request, 'post')
    if post_id:
        posts = [get_object_or_404(posts, pk=post_id)]
    context = workspace_context(person, role, 'news')
    context.update(form=form, selected_post=post_id, page=Paginator(posts, 20).get_page(request.GET.get('page')))
    return render(request, 'campus/news.html', context, status=400 if request.method == 'POST' else 200)


@login_required
@never_cache
@require_GET
def admin_panel(request):
    person, role = account(request.user, allow_manager=True)
    if role != 'manager':
        raise PermissionDenied
    status = FluorographyCertificate.Status
    certificates = FluorographyCertificate.objects.all()
    totals = dict(certificates.order_by().values_list('status').annotate(total=Count('pk')))
    context = workspace_context(person, role, 'admin_panel')
    context.update(
        pending_total=totals.get(status.PENDING, 0),
        approved_total=totals.get(status.APPROVED, 0),
        returned_total=totals.get(status.RETURNED, 0),
        review_queue=certificates.filter(status=status.PENDING).select_related('student').order_by('submitted_at', 'pk')[:10],
    )
    return render(request, 'campus/admin_panel.html', context)


def approved_certificates(certificates):
    return certificates.filter(status=FluorographyCertificate.Status.APPROVED).order_by('-examined_on', '-pk')


@login_required
@never_cache
@require_http_methods(['GET', 'POST'])
def fluorography(request):
    person, role = account(request.user, allow_manager=True)
    context = workspace_context(person, role, 'fluorography')
    if role == 'manager':
        if request.method == 'POST':
            return HttpResponseNotAllowed(['GET'])
        certificates = FluorographyCertificate.objects.defer('document', 'review_note')
        roster = Student.objects.order_by('full_name', 'pk').prefetch_related(
            Prefetch('fluorography_certificates', queryset=certificates[:1], to_attr='latest_certificates'),
            Prefetch('fluorography_certificates', queryset=approved_certificates(certificates)[:1],
                     to_attr='approved_certificates'),
        )
        context.update(today=timezone.localdate(), page=Paginator(roster, 25).get_page(request.GET.get('page')))
        return render(request, 'campus/fluorography_roster.html', context)
    if role != 'student':
        raise PermissionDenied

    certificate_context, status = student_certificate_context(request, person, upload=request.method == 'POST')
    if status == 302:
        return redirect('fluorography')
    context.update(certificate_context)
    return render(request, 'campus/fluorography.html', context, status=status)


def student_certificate_context(request, student, *, upload=False):
    today = timezone.localdate()
    certificates = student.fluorography_certificates.all()
    status = 200
    form = FluorographyUploadForm(
        request.POST if upload else None, request.FILES if upload else None, today=today,
    )
    if upload:
        status = 400
        if form.is_valid():
            stored_file = None
            try:
                with transaction.atomic():
                    Student.objects.select_for_update(no_key=True).get(pk=student.pk)
                    if certificates.filter(status=FluorographyCertificate.Status.PENDING).exists():
                        form.add_error(None, _("Wait for the current certificate to be reviewed."))
                        status = 409
                    elif approved_certificates(certificates).filter(examined_on__gte=form.cleaned_data['examined_on']).exists():
                        form.add_error('examined_on', _("Enter a date after your last accepted examination."))
                    else:
                        certificate = form.save(commit=False)
                        certificate.student = student
                        upload = form.cleaned_data['document']
                        certificate.document.save(upload.name, upload, save=False)
                        stored_file = certificate.document
                        certificate.save()
            except Exception:
                if stored_file:
                    stored_file.delete(save=False)
                raise
            if stored_file:
                messages.success(request, _("Certificate sent for review."))
                return {}, 302

    latest = certificates.first()
    return {
        'form': form,
        'today': today,
        'approved': approved_certificates(certificates).first(),
        'page': Paginator(certificates, 20).get_page(request.GET.get('page')),
        'pending': latest is not None and latest.status == FluorographyCertificate.Status.PENDING,
    }, status


@login_required
@never_cache
@require_http_methods(['GET', 'POST'])
def fluorography_review(request, certificate_id):
    manager, role = account(request.user, allow_manager=True)
    if role != 'manager':
        raise PermissionDenied
    certificate = get_object_or_404(FluorographyCertificate.objects.select_related('student'), pk=certificate_id)
    form = FluorographyReviewForm(request.POST if request.method == 'POST' else None)
    pending = FluorographyCertificate.Status.PENDING
    status = 200
    if request.method == 'POST':
        if certificate.status == pending and not form.is_valid():
            status = 400
        elif certificate.status == pending and FluorographyCertificate.objects.filter(
            pk=certificate_id, status=pending,
        ).update(**form.cleaned_data, reviewed_at=timezone.now(), reviewed_by=manager):
            messages.success(request, _("Review saved."))
            return redirect('fluorography_review', certificate_id=certificate_id)
        else:
            certificate.refresh_from_db()
            messages.error(request, _("This certificate has already been reviewed."))
            status = 409

    context = workspace_context(manager, role, 'fluorography')
    context.update(certificate=certificate, form=form if certificate.status == pending else None)
    return render(request, 'campus/fluorography_review.html', context, status=status)


@login_required
@never_cache
@require_http_methods(['GET', 'HEAD'])
def fluorography_document(request, certificate_id):
    person, role = account(request.user, allow_manager=True)
    certificates = FluorographyCertificate.objects.all()
    if role == 'student':
        certificates = certificates.filter(student=person)
    elif role != 'manager':
        raise PermissionDenied
    certificate = get_object_or_404(certificates, pk=certificate_id)
    suffix = Path(certificate.document.name).suffix
    return private_file(certificate.document, request, filename=f'fluorography{suffix}')
