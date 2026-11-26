import json
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.core.files import File
from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from attendance.models import Assignment, Course, LearningFile, Lesson, QuizQuestion, VideoLecture


class Command(BaseCommand):
    help = 'Install preconfigured video lessons and quizzes; preserve existing lessons and results.'

    def add_arguments(self, parser):
        parser.add_argument('--catalog', help='JSON catalog; video paths are relative to the catalog file.')

    def handle(self, *args, **options):
        catalog = Path(options['catalog']) if options['catalog'] else settings.BASE_DIR / 'assets/lectures/catalog.json'
        try:
            entries = json.loads(catalog.read_text())
            if not isinstance(entries, list) or not entries:
                raise ValueError('Catalog must be a nonempty list.')
            prepared = []
            seen = set()
            for entry in entries:
                if 'lesson_id' in entry:
                    lesson = Lesson.objects.get(pk=entry['lesson_id'])
                else:
                    course = Course.objects.filter(course_code=entry['course_code']).first()
                    if course is None and not options['catalog']:
                        continue
                    if course is None:
                        raise ValueError('Unknown course.')
                    lesson = list(course.lessons.order_by('lesson_date', 'pk'))[entry['lesson_index']]
                path = (catalog.parent / entry['file']).resolve()
                if not path.is_file() or path.suffix.lower() != '.mp4':
                    raise ValueError(f'MP4 file is missing: {path.name}')
                if type(entry['duration_seconds']) is not int or entry['duration_seconds'] <= 0:
                    raise ValueError('Duration must be a positive integer.')
                if not isinstance(entry['title'], str) or not entry['title'].strip() or len(entry['title']) > 150:
                    raise ValueError('Video title must contain 1–150 characters.')
                if not isinstance(entry['questions'], list) or not entry['questions'] or len(entry['questions']) > 100:
                    raise ValueError('Provide 1–100 questions.')
                for question in entry['questions']:
                    if not isinstance(question['text'], str) or not question['text'].strip() or len(question['text']) > 500:
                        raise ValueError('Question text must contain 1–500 characters.')
                    if not isinstance(question['options'], list) or len(question['options']) != 4 or any(
                            not isinstance(o, str) or not o.strip() or len(o) > 300 for o in question['options']):
                        raise ValueError('Each question needs exactly four nonempty options of at most 300 characters.')
                    if type(question['correct_option']) is not int or not 1 <= question['correct_option'] <= 4:
                        raise ValueError('Correct option must be 1, 2, 3 or 4.')
                if lesson.pk in seen:
                    raise ValueError('Each lesson can have only one video.')
                seen.add(lesson.pk)
                prepared.append((entry, lesson, path))
        except (OSError, ValueError, KeyError, TypeError, IndexError, Lesson.DoesNotExist) as exc:
            raise CommandError(f'Invalid video catalog: {exc}') from exc
        count = 0
        with transaction.atomic():
            for entry, lesson, path in prepared:
                if VideoLecture.objects.filter(lesson=lesson).exists():
                    continue
                video = VideoLecture(lesson=lesson, title=entry['title'], description=entry.get('description', ''),
                                     duration_seconds=entry['duration_seconds'])
                with path.open('rb') as source:
                    video.file.save(path.name, File(source), save=False)
                video.save()
                for position, question in enumerate(entry['questions'], 1):
                    QuizQuestion.objects.create(video=video, position=position, text=question['text'],
                        correct_option=question['correct_option'],
                        **{f'option_{i}': value for i, value in enumerate(question['options'], 1)})
                count += 1
            if not options['catalog']:
                for course in Course.objects.filter(course_code__in=['BIS101', 'DB102']):
                    Assignment.objects.get_or_create(course=course, title='Course introduction assignment', defaults={
                        'description': 'Describe three concepts from the introductory video in your own words. Submit a short text or document.',
                        'due_at': timezone.now() + timedelta(days=7),
                    })
                    if not LearningFile.objects.filter(course=course, assignment=None, submission=None, title='Course syllabus').exists():
                        text = (f'{course.course_title} ({course.course_code})\nSemester: {course.semester}\n'
                                f'Teacher: {course.teacher.full_name}\nCredits: {course.credits}\n\n'
                                'Watch the video lessons in order. Pass each video test with at least 50%.\n'
                                'Complete assignments and use course materials to review each topic.\n'
                                'Assignment deadlines are shown in Asia/Almaty time.\n')
                        LearningFile.objects.create(course=course, title='Course syllabus', original_name='syllabus.txt',
                            file=ContentFile(text.encode(), name='syllabus.txt'))
        self.stdout.write(self.style.SUCCESS(f'Learning content ready: {count} new video lessons.'))
