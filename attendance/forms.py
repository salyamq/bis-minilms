from datetime import timedelta

from django import forms
from django.utils import timezone


class GradeRosterForm(forms.Form):
    def __init__(self, enrollments, *args, scores=None, **kwargs):
        super().__init__(*args, **kwargs)
        for enrollment in enrollments:
            self.fields[f"grade_{enrollment.pk}"] = forms.IntegerField(
                label=f"Score for {enrollment.student.full_name}", required=False,
                min_value=0, max_value=100,
                initial=(scores or {}).get(enrollment.pk),
                widget=forms.NumberInput(attrs={"class": "grade-input", "min": 0, "max": 100, "step": 1}),
            )


class CheckInWindowForm(forms.Form):
    starts_at = forms.DateTimeField(
        label="Start time", required=False,
        input_formats=["%Y-%m-%dT%H:%M"],
        widget=forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"),
    )
    duration = forms.IntegerField(
        label="Duration (minutes)", min_value=1, max_value=240, initial=10,
        widget=forms.NumberInput(attrs={"min": 1, "max": 240}),
    )

    def clean(self):
        data = super().clean()
        starts_at = data.get("starts_at") or timezone.now()
        if data.get("duration") is not None:
            closes_at = starts_at + timedelta(minutes=data["duration"])
            if closes_at <= timezone.now():
                raise forms.ValidationError("This window would already be over. Choose a later start time.")
            data["opens_at"] = starts_at
            data["closes_at"] = closes_at
        return data
