from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP
from itertools import groupby

from django.db.models import Count, F, Q, Sum
from django.db.models.functions import Trim, Upper
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from .models import Assignment, AttendanceRecord, Enrollment, QuizAttempt, Schedule, Submission, VideoLecture


GRADE_SCALE = (
    (95, "A", "4.00"),
    (90, "A-", "3.67"),
    (85, "B+", "3.33"),
    (80, "B", "3.00"),
    (75, "B-", "2.67"),
    (70, "C+", "2.33"),
    (65, "C", "2.00"),
    (60, "C-", "1.67"),
    (55, "D+", "1.33"),
    (50, "D", "1.00"),
    (25, "FX", "0.50"),
    (0, "F", "0.00"),
)
MANUAL_GRADE_LABELS = {
    "midterm_one": _("Midterm 1"),
    "midterm_two": _("Midterm 2"),
    "final_exam": _("Final exam"),
}


def default_grading_limits(has_videos):
    return {"midterm_one": 15, "midterm_two": 15, "assignments": 20 if has_videos else 30,
            "final_exam": 40, "videos": 10 if has_videos else 0}


def passing_attempts():
    return QuizAttempt.objects.alias(doubled=F("correct_answers") * 2).filter(doubled__gte=F("total_questions"))


def attendance_totals(enrollments):
    return enrollments.annotate(
        marked=Count("attendance_records"),
        absent=Count("attendance_records", filter=Q(attendance_records__status=AttendanceRecord.Status.ABSENT)),
    )


def absence_summary(absent, marked):
    return {
        "absent": absent,
        "marked": marked,
        "percentage": round(100 * absent / marked, 1) if marked else None,
        "warning": marked > 0 and absent * 10 >= marked * 3,
    }


def course_points(enrollments):
    """Read scores from their source so reviews and passed tests take effect immediately."""
    planned = [enrollment for enrollment in enrollments if hasattr(enrollment.course, "grading_plan")]
    if not planned:
        return {}
    courses = {enrollment.course_id for enrollment in planned}
    now = timezone.now()
    assignment_counts = Assignment.objects.filter(course_id__in=courses).order_by().values("course_id").annotate(
        total=Count("pk"), upcoming=Count("pk", filter=Q(due_at__gt=now)),
    )
    submission_totals = Submission.objects.filter(enrollment__in=planned).order_by().values("enrollment_id").annotate(
        score_total=Sum("score", default=0), pending=Count("pk", filter=Q(score__isnull=True)),
        upcoming=Count("pk", filter=Q(assignment__due_at__gt=now)),
    )
    video_totals = VideoLecture.objects.filter(lesson__course_id__in=courses).order_by().values("lesson__course_id").annotate(
        total=Count("pk"),
    )
    passing_totals = passing_attempts().filter(enrollment__in=planned).order_by().values("enrollment_id").annotate(
        total=Count("video_id", distinct=True),
    )
    assignments = {row["course_id"]: row for row in assignment_counts}
    reviews = {row["enrollment_id"]: row for row in submission_totals}
    video_counts = dict(video_totals.values_list("lesson__course_id", "total"))
    passed = dict(passing_totals.values_list("enrollment_id", "total"))
    results = {}
    for enrollment in planned:
        plan = enrollment.course.grading_plan
        assignment = assignments.get(enrollment.course_id, {"total": 0, "upcoming": 0})
        review = reviews.get(enrollment.pk, {"score_total": 0, "pending": 0, "upcoming": 0})
        lecture_count = video_counts.get(enrollment.course_id, 0)
        assignment_points = Decimal(plan.assignments * review["score_total"]) / (100 * (assignment["total"] or 1))
        video_points = Decimal(plan.videos * passed.get(enrollment.pk, 0)) / (lecture_count or 1)
        components = {
            name: {"label": label, "maximum": getattr(plan, name), "score": getattr(enrollment, f"{name}_score")}
            for name, label in MANUAL_GRADE_LABELS.items()
        }
        components["assignments"] = {"label": _("Assignments"), "maximum": plan.assignments,
                                     "score": assignment_points.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)}
        components["videos"] = {"label": _("Video lessons"), "maximum": plan.videos,
                                "score": video_points.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)}
        pending_assignments = plan.assignments and (
            not assignment["total"] or review["pending"] or assignment["upcoming"] > review["upcoming"]
        )
        ready = not pending_assignments and all(components[name]["score"] is not None for name in MANUAL_GRADE_LABELS)
        total = sum(component["score"] or 0 for component in components.values())
        results[enrollment.pk] = {
            "components": components, "automatic_maximum": plan.videos, "teacher_maximum": 100 - plan.videos,
            "total": total, "ready": ready,
            "pending_assignments": bool(pending_assignments),
        }
    return results


def scheduled_lessons(person, role):
    schedule = Schedule.objects.select_related("lesson__course__teacher")
    if role == "teacher":
        return schedule.filter(lesson__course__teacher=person)
    return schedule.filter(lesson__course__enrollments__student=person)


def room_availability(day, at):
    rooms = Schedule.objects.annotate(room=Upper(Trim("lesson__room"))).exclude(room="").values("room").annotate(
        bookings=Count("pk", filter=Q(lesson__lesson_date=day, starts_at__lte=at, ends_at__gt=at)),
    ).order_by("room")
    return [{"room": row["room"], "occupied": row["bookings"] > 0} for row in rooms]


def weekly_timetable(entries, week_start, today):
    """Position real dated lessons on a weekly grid, keeping overlaps visible."""
    entries = list(entries)
    def minute(value):
        return value.hour * 60 + value.minute

    start_hour = min([8] + [entry.starts_at.hour for entry in entries])
    end_hour = max([19] + [(minute(entry.ends_at) + 59) // 60 for entry in entries])
    pixels_per_minute = 1.6
    days = []
    for offset in range(7):
        day = week_start + timedelta(days=offset)
        events, group, lane_ends = [], [], []

        def finish_group():
            for event in group:
                event["width"] = 100 / len(lane_ends)
                event["left"] = event["lane"] * event["width"]
                events.append(event)

        daily_entries = sorted(
            (entry for entry in entries if entry.lesson.lesson_date == day),
            key=lambda entry: (entry.starts_at, entry.ends_at, entry.pk),
        )
        for entry in daily_entries:
            start, end = minute(entry.starts_at), minute(entry.ends_at)
            if group and start >= max(lane_ends):
                finish_group()
                group, lane_ends = [], []
            lane = next((index for index, until in enumerate(lane_ends) if until <= start), len(lane_ends))
            if lane == len(lane_ends):
                lane_ends.append(end)
            else:
                lane_ends[lane] = end
            group.append({
                "entry": entry, "lane": lane,
                "top": (start - start_hour * 60) * pixels_per_minute,
                "height": (end - start) * pixels_per_minute,
            })
        finish_group()
        days.append({"date": day, "is_today": day == today, "events": events})
    return {
        "days": days,
        "hours": [{"label": f"{hour:02d}:00", "top": (hour - start_hour) * 60 * pixels_per_minute}
                  for hour in range(start_hour, end_hour + 1)],
        "calendar_height": (end_hour - start_hour) * 60 * pixels_per_minute,
        "has_lessons": bool(entries),
    }


def weighted_gpa(rows):
    graded = [row for row in rows if row["points"] is not None]
    credits = sum(row["course"].credits for row in graded)
    if not credits:
        return None
    total = sum(row["points"] * row["course"].credits for row in graded)
    return (total / credits).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def student_transcript(student):
    enrollments = list(attendance_totals(Enrollment.objects.filter(student=student)
                       .select_related("course__grading_plan")).order_by("course__semester", "course__course_code"))
    progress = course_points(enrollments)
    rows = []
    for enrollment in enrollments:
        points_summary = progress.get(enrollment.pk)
        score = points_summary["total"] if points_summary and points_summary["ready"] else enrollment.final_score
        attendance_fail = score is not None and enrollment.absent * 10 > enrollment.marked * 3
        letter = points = None
        if score is not None:
            effective_score = 0 if attendance_fail else score
            letter, equivalent = next((letter, value) for lower, letter, value in GRADE_SCALE if effective_score >= lower)
            points = Decimal(equivalent)
        rows.append({"course": enrollment.course, "score": score, "letter": letter,
                     "points": points, "attendance_fail": attendance_fail,
                     "absence": absence_summary(enrollment.absent, enrollment.marked)})
    semesters = []
    for name, group in groupby(rows, key=lambda row: row["course"].semester):
        courses = list(group)
        semesters.append({"name": name, "rows": courses, "gpa": weighted_gpa(courses)})
    return semesters, weighted_gpa(rows)
