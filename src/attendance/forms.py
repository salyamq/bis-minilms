from datetime import timedelta

from django import forms
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from .academics import MANUAL_GRADE_LABELS, PLAN_FIELDS, default_grading_limits
from .models import CourseGradingPlan


class GradeRosterForm(forms.Form):
    def __init__(self, enrollments, *args, scores=None, max_score=100, **kwargs):
        super().__init__(*args, **kwargs)
        for enrollment in enrollments:
            self.fields[f"grade_{enrollment.pk}"] = forms.IntegerField(
                label=_("Score for %(student)s") % {"student": enrollment.student.full_name}, required=False,
                min_value=0, max_value=max_score,
                initial=(scores or {}).get(enrollment.pk),
                widget=forms.NumberInput(attrs={"class": "grade-input", "min": 0, "max": max_score, "step": 1}),
            )


class GradingPlanForm(forms.ModelForm):
    class Meta:
        model = CourseGradingPlan
        fields = list(PLAN_FIELDS)
        labels = {"lessons": _("Weekly lessons (total)"), **MANUAL_GRADE_LABELS,
                  "assignments": _("Assignments"), "videos": _("Video lessons")}

    def __init__(self, *args, has_videos, weekly_lessons, **kwargs):
        super().__init__(*args, initial=default_grading_limits(has_videos, weekly_lessons), **kwargs)
        self.fields["videos"].disabled = not has_videos
        self.fields["lessons"].help_text = _("Split equally across %(count)s weekly lessons.") % {"count": weekly_lessons}
        self.has_videos = has_videos
        self.weekly_lessons = weekly_lessons

    def clean(self):
        data = super().clean()
        if len(data) == len(self.fields) and sum(data.values()) != 100:
            raise forms.ValidationError(_("The component limits must add up to 100 points."))
        if self.has_videos and data.get("videos") == 0:
            self.add_error("videos", _("Allocate points for the video lessons in this course."))
        lessons = data.get("lessons")
        if lessons and not self.weekly_lessons:
            self.add_error("lessons", _("This course has no weekly lessons. Set this component to 0."))
        elif lessons and lessons % self.weekly_lessons:
            self.add_error("lessons", _("Use a multiple of %(count)s so every weekly lesson gets the same whole number "
                                        "of points.") % {"count": self.weekly_lessons})
        return data


class SemesterGradeRosterForm(forms.Form):
    def __init__(self, enrollments, plan, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for enrollment in enrollments:
            for component, label in MANUAL_GRADE_LABELS.items():
                self.fields[f"grade_{enrollment.pk}_{component}"] = forms.IntegerField(
                    label=_("%(component)s for %(student)s") % {"component": label, "student": enrollment.student.full_name},
                    required=False, min_value=0, max_value=getattr(plan, component),
                    initial=getattr(enrollment, f"{component}_score"),
                    widget=forms.NumberInput(attrs={"class": "grade-input"}),
                )


class RoomAvailabilityForm(forms.Form):
    date = forms.DateField(label=_("Date"), input_formats=["%Y-%m-%d"],
                           widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}))
    time = forms.TimeField(label=_("Time"), input_formats=["%H:%M", "%H:%M:%S"],
                           widget=forms.TimeInput(format="%H:%M", attrs={"type": "time"}))


class CheckInWindowForm(forms.Form):
    starts_at = forms.DateTimeField(
        label=_("Start time"), required=False,
        input_formats=["%Y-%m-%dT%H:%M"],
        widget=forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"),
    )
    duration = forms.IntegerField(
        label=_("Duration (minutes)"), min_value=1, max_value=240, initial=10,
        widget=forms.NumberInput(attrs={"min": 1, "max": 240}),
    )

    def clean(self):
        data = super().clean()
        starts_at = data.get("starts_at") or timezone.now()
        if data.get("duration") is not None:
            closes_at = starts_at + timedelta(minutes=data["duration"])
            if closes_at <= timezone.now():
                raise forms.ValidationError(_("This window would already be over. Choose a later start time."))
            data["opens_at"] = starts_at
            data["closes_at"] = closes_at
        return data
