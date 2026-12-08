from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP
from itertools import groupby

from django.conf import settings
from django.db.models import Count, F, Q, Sum
from django.db.models.functions import Trim, Upper
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from .models import (Assignment, AttendanceRecord, Enrollment, Grade, Lesson, QuizAttempt, Schedule, Submission,
                     VideoLecture)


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
# Midterm and endterm points are stored on the enrollment and can be entered on the exam lesson.
MANUAL_GRADE_LABELS = {
    "midterm_one": _("Midterm"),
    "final_exam": _("Endterm"),
}
EXAM_FIELDS = {Lesson.Kind.MIDTERM: "midterm_one", Lesson.Kind.ENDTERM: "final_exam"}
PLAN_FIELDS = ("lessons", "midterm_one", "final_exam", "assignments", "videos")


def default_grading_limits(has_videos, weekly_lessons=13):
    """13 weekly lessons x 2 points, midterm 20, endterm 30; assignments and videos share the rest."""
    lessons = (26 // weekly_lessons) * weekly_lessons if weekly_lessons else 0
    videos = 10 if has_videos else 0
    return {"lessons": lessons, "midterm_one": 20, "final_exam": 30, "videos": videos,
            "assignments": 50 - lessons - videos}


def course_weeks(course):
    """All lessons of a course in date order; lesson.week is its number in the semester."""
    lessons = list(course.lessons.order_by("lesson_date", "lesson_id"))
    for week, lesson in enumerate(lessons, 1):
        lesson.week = week
    return lessons


MIDTERM_WEEK = 8
SEASONS = {"spring": _("Spring"), "summer": _("Summer"), "fall": _("Fall"), "autumn": _("Fall")}


def week_ribbon(week):
    """15 segments for the semester strip: finished weeks, this week, and the two exam weeks."""
    return [{"number": number, "exam": number in (MIDTERM_WEEK, settings.SEMESTER_WEEKS),
             "state": "now" if number == week else "done" if week and number < week else "todo"}
            for number in range(1, settings.SEMESTER_WEEKS + 1)]


def current_week(today=None):
    week = ((today or timezone.localdate()) - settings.SEMESTER_START).days // 7 + 1
    return week if 1 <= week <= settings.SEMESTER_WEEKS else None


def grading_limits(course):
    """Maximum points per component; the saved plan wins, otherwise the suggested plan is used."""
    weekly = course.lessons.filter(kind=Lesson.Kind.LESSON).count()
    plan = getattr(course, "grading_plan", None)
    if plan is None:
        limits = default_grading_limits(VideoLecture.objects.filter(lesson__course=course).exists(), weekly)
    else:
        limits = {name: getattr(plan, name) for name in PLAN_FIELDS}
    limits["weekly_lessons"] = weekly
    limits["per_lesson"] = limits["lessons"] // weekly if weekly else 0
    return limits


def lesson_limit(lesson, limits):
    field = EXAM_FIELDS.get(lesson.kind)
    return limits[field] if field else limits["per_lesson"]


def letter_grade(score):
    return next((letter, Decimal(value)) for lower, letter, value in GRADE_SCALE if score >= lower)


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
    lesson_totals = Grade.objects.filter(enrollment__in=planned, lesson__kind=Lesson.Kind.LESSON).order_by().values(
        "enrollment_id").annotate(total=Sum("score"))
    passing_totals = passing_attempts().filter(enrollment__in=planned).order_by().values("enrollment_id").annotate(
        total=Count("video_id", distinct=True),
    )
    assignments = {row["course_id"]: row for row in assignment_counts}
    reviews = {row["enrollment_id"]: row for row in submission_totals}
    video_counts = dict(video_totals.values_list("lesson__course_id", "total"))
    passed = dict(passing_totals.values_list("enrollment_id", "total"))
    lesson_points = dict(lesson_totals.values_list("enrollment_id", "total"))
    results = {}
    for enrollment in planned:
        plan = enrollment.course.grading_plan
        assignment = assignments.get(enrollment.course_id, {"total": 0, "upcoming": 0})
        review = reviews.get(enrollment.pk, {"score_total": 0, "pending": 0, "upcoming": 0})
        lecture_count = video_counts.get(enrollment.course_id, 0)
        assignment_points = Decimal(plan.assignments * review["score_total"]) / (100 * (assignment["total"] or 1))
        video_points = Decimal(plan.videos * passed.get(enrollment.pk, 0)) / (lecture_count or 1)
        components = {"lessons": {"label": _("Weekly lessons"), "maximum": plan.lessons,
                                  "score": Decimal(min(plan.lessons, lesson_points.get(enrollment.pk) or 0))}}
        components.update({
            name: {"label": label, "maximum": getattr(plan, name), "score": getattr(enrollment, f"{name}_score")}
            for name, label in MANUAL_GRADE_LABELS.items()
        })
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


def semester_key(name):
    """Order "Spring 2026" before "Fall 2026" instead of alphabetically."""
    words = name.split()
    year = int(words[-1]) if words and words[-1].isdigit() else 0
    season = {"spring": 1, "summer": 2, "fall": 3, "autumn": 3}.get(words[0].lower() if words else "", 0)
    return year, season, name


def lesson_progress(enrollment):
    """Running (earned, possible) points after each week from weekly lessons, midterm and endterm."""
    limits = grading_limits(enrollment.course)
    grades = dict(Grade.objects.filter(enrollment=enrollment).values_list("lesson_id", "score"))
    earned = possible = 0
    steps = {}
    for lesson in course_weeks(enrollment.course):
        exam_field = EXAM_FIELDS.get(lesson.kind)
        score = getattr(enrollment, f"{exam_field}_score") if exam_field else grades.get(lesson.pk)
        if score is None:
            continue
        earned += score
        possible += lesson_limit(lesson, limits)
        steps[lesson.week] = (earned, possible)
    return steps


def gpa_trend(student):
    """Credit-weighted GPA after each week, using only the points recorded so far.

    Returns the trend points and the current standing of each enrollment (percentage, letter, GPA points).
    """
    enrollments = list(Enrollment.objects.filter(student=student).exclude(enrollment_status=Enrollment.Status.WITHDRAWN)
                       .select_related("course__grading_plan"))
    timelines = {enrollment: lesson_progress(enrollment) for enrollment in enrollments}
    standings = {}
    for enrollment, steps in timelines.items():
        if steps:
            earned, possible = steps[max(steps)]
            if possible:
                percent = (Decimal(100 * earned) / possible).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
                letter, points = letter_grade(percent)
                standings[enrollment.pk] = {"percent": percent, "letter": letter, "points": points,
                                            "earned": earned, "possible": possible}
    trend = []
    for week in sorted({week for steps in timelines.values() for week in steps}):
        credits = weighted = 0
        for enrollment, steps in timelines.items():
            past = [step for step in steps if step <= week]
            if not past:
                continue
            earned, possible = steps[max(past)]
            if possible:
                weighted += letter_grade(Decimal(100 * earned) / possible)[1] * enrollment.course.credits
                credits += enrollment.course.credits
        if credits:
            trend.append({"week": week, "gpa": (weighted / credits).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)})
    return trend, standings


def semester_trend(semesters):
    """GPA of each semester. Finished courses use their final grade; courses in progress use the points so far."""
    trend = []
    for semester in semesters:
        credits = 0
        weighted = Decimal(0)
        in_progress = False
        for row in semester["rows"]:
            points = row["points"]
            if points is None and row["current"]:
                points, in_progress = row["current"]["points"], True
            if points is None:
                continue
            weighted += points * row["course"].credits
            credits += row["course"].credits
        if credits:
            trend.append({"label": semester["name"], "in_progress": in_progress,
                          "gpa": (weighted / credits).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)})
    return trend


def trend_chart(trend, width=640, height=150):
    """SVG coordinates for the GPA line (0.00 at the bottom, 4.00 at the top)."""
    if not trend:
        return None
    step = width / max(len(trend) - 1, 1)
    points = []
    for index, item in enumerate(trend):
        words = item["label"].split()
        season = SEASONS.get(words[0].lower(), words[0]) if words else ""
        year = words[-1] if len(words) > 1 else ""
        x = round(width / 2 if len(trend) == 1 else index * step, 1)
        y = round(10 + (height - 20) * (1 - float(item["gpa"]) / 4), 1)
        points.append({**item, "x": x, "y": y, "season": season, "year": year})
    line = " ".join(f"{point['x']},{point['y']}" for point in points)
    area = f"M{points[0]['x']},{height} L" + " L".join(f"{p['x']},{p['y']}" for p in points) + f" L{points[-1]['x']},{height} Z"
    return {"points": points, "line": line, "area": area, "width": width, "height": height,
            "latest": trend[-1]["gpa"], "latest_in_progress": trend[-1]["in_progress"]}


def student_transcript(student):
    enrollments = list(attendance_totals(Enrollment.objects.filter(student=student)
                       .select_related("course__grading_plan")).order_by("course__semester", "course__course_code"))
    enrollments.sort(key=lambda enrollment: (semester_key(enrollment.course.semester), enrollment.course.course_code))
    progress = course_points(enrollments)
    standings = gpa_trend(student)[1]
    rows = []
    for enrollment in enrollments:
        points_summary = progress.get(enrollment.pk)
        score = points_summary["total"] if points_summary and points_summary["ready"] else enrollment.final_score
        attendance_fail = score is not None and enrollment.absent * 10 > enrollment.marked * 3
        letter = points = None
        if score is not None:
            letter, points = letter_grade(0 if attendance_fail else score)
        rows.append({"course": enrollment.course, "score": score, "letter": letter,
                     "points": points, "attendance_fail": attendance_fail,
                     "current": standings.get(enrollment.pk) if score is None else None,
                     "absence": absence_summary(enrollment.absent, enrollment.marked)})
    semesters = []
    for name, group in groupby(rows, key=lambda row: row["course"].semester):
        courses = list(group)
        semesters.append({"name": name, "rows": courses, "gpa": weighted_gpa(courses)})
    return semesters, weighted_gpa(rows), semester_trend(semesters)
