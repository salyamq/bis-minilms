from urllib.parse import urlencode

from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.shortcuts import redirect
from django.urls import reverse
from django.utils.translation import gettext as _
from django.views.decorators.http import require_GET

from .models import Assignment, LearningFile, VideoLecture


def search_results(person, role, query):
    """News, assignments, video lessons and course materials the signed-in user is allowed to open."""
    from .campus import visible_news
    from .learning import available_courses

    news = visible_news(person, role).filter(Q(title__icontains=query) | Q(body__icontains=query))
    sections = [(_('News'), [(post.title, f'{reverse("news")}?post={post.pk}') for post in news[:15]])]
    if role != 'manager':
        courses = available_courses(person, role)
        assignments = Assignment.objects.filter(course__in=courses).filter(
            Q(title__icontains=query) | Q(description__icontains=query),
        )
        videos = VideoLecture.objects.filter(lesson__course__in=courses).filter(
            Q(title__icontains=query) | Q(description__icontains=query),
        )
        materials = LearningFile.objects.filter(course__in=courses, assignment=None, submission=None).filter(
            Q(title__icontains=query) | Q(original_name__icontains=query),
        )
        sections.extend([
            (_('Assignments'), [(item.title, reverse('assignment_detail', args=[item.pk])) for item in assignments[:15]]),
            (_('Video lessons'), [(item.title, reverse('video_detail', args=[item.pk])) for item in videos[:15]]),
            (_('Course materials'), [(item.title, reverse('file_download', args=[item.pk])) for item in materials[:15]]),
        ])
    return [(title, items) for title, items in sections if items]


@login_required
@require_GET
def search(request):
    """Search is part of the dashboard; keep the old address working."""
    query = request.GET.get('q', '').strip()[:120]
    target = reverse('dashboard')
    if query:
        target += '?' + urlencode({'q': query}) + '#search'
    return redirect(target)
