from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.shortcuts import render
from django.urls import reverse
from django.utils.translation import gettext as _
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from .campus import visible_news
from .learning import available_courses
from .models import Assignment, LearningFile, VideoLecture
from .workspace import account, workspace_context


@login_required
@never_cache
@require_GET
def search(request):
    person, role = account(request.user, allow_manager=True)
    query = request.GET.get('q', '').strip()[:120]
    sections = []
    if query:
        news = visible_news(person, role).filter(Q(title__icontains=query) | Q(body__icontains=query))
        sections.append((_('News'), [(post.title, f'{reverse("news")}?post={post.pk}') for post in news[:15]]))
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
    context = workspace_context(person, role, 'search')
    context.update(query=query, results=[(title, items) for title, items in sections if items])
    return render(request, 'search.html', context)
