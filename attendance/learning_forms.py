from pathlib import Path

from django import forms
from django.utils.translation import gettext_lazy as _

from .models import AccountSettings, Assignment, Submission

MAX_FILE_SIZE = 25 * 1024 * 1024
ALLOWED_EXTENSIONS = {'.pdf', '.txt', '.csv', '.doc', '.docx', '.ppt', '.pptx', '.xls', '.xlsx', '.zip', '.png', '.jpg', '.jpeg', '.webp'}


def validate_upload(upload):
    if upload.size > MAX_FILE_SIZE:
        raise forms.ValidationError(_("Each file must be 25 MB or smaller."))
    if Path(upload.name).suffix.lower() not in ALLOWED_EXTENSIONS:
        raise forms.ValidationError(_("Use PDF, Office documents, text, CSV, ZIP or images."))
    return upload


class MultipleFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultipleFileField(forms.FileField):
    def __init__(self, **kwargs):
        super().__init__(widget=MultipleFileInput(), required=False, **kwargs)

    def clean(self, data, initial=None):
        uploads = data if isinstance(data, (list, tuple)) else [data] if data else []
        if len(uploads) > 10:
            raise forms.ValidationError(_("Upload at most 10 files at a time."))
        return [validate_upload(super(MultipleFileField, self).clean(item)) for item in uploads]


class AssignmentForm(forms.ModelForm):
    files = MultipleFileField(label=_("Attachments"))

    class Meta:
        model = Assignment
        fields = ['title', 'description', 'due_at']
        labels = {'title': _("Title"), 'description': _("Instructions"), 'due_at': _("Deadline (Almaty time)")}
        widgets = {'due_at': forms.DateTimeInput(attrs={'type': 'datetime-local'}, format='%Y-%m-%dT%H:%M'),
                   'description': forms.Textarea(attrs={'rows': 6})}


class SubmissionForm(forms.ModelForm):
    files = MultipleFileField(label=_("Files"))

    class Meta:
        model = Submission
        fields = ['text']
        labels = {'text': _("Your answer")}
        widgets = {'text': forms.Textarea(attrs={'rows': 6})}

    def clean(self):
        data = super().clean()
        existing_files = self.instance.pk and self.instance.attachments.exists()
        if not data.get('text', '').strip() and not data.get('files') and not existing_files:
            raise forms.ValidationError(_("Write an answer or attach at least one file."))
        return data


class ReviewForm(forms.Form):
    score = forms.IntegerField(label=_("Score (0–100)"), min_value=0, max_value=100)
    feedback = forms.CharField(label=_("Feedback"), required=False, max_length=5000,
                               widget=forms.Textarea(attrs={'rows': 3}))
    revision = forms.CharField(widget=forms.HiddenInput)


class ResourceForm(forms.Form):
    title = forms.CharField(label=_("Title"), max_length=150, required=False)
    files = MultipleFileField(label=_("Files"))

    def clean_files(self):
        files = self.cleaned_data['files']
        if not files:
            raise forms.ValidationError(_("Choose at least one file."))
        return files


class RenameForm(forms.Form):
    title = forms.CharField(label=_("Title"), max_length=150)


class ProfileForm(forms.ModelForm):
    full_name = forms.CharField(label=_("Full name"), max_length=120)
    email = forms.EmailField(label=_("Email"))
    remove_avatar = forms.BooleanField(label=_("Remove photo"), required=False)

    class Meta:
        model = AccountSettings
        fields = ['avatar', 'bio', 'group']
        labels = {'avatar': _("Photo"), 'bio': _("About me"), 'group': _("Group")}
        widgets = {'bio': forms.Textarea(attrs={'rows': 3}), 'avatar': forms.FileInput(attrs={'accept': 'image/png,image/jpeg,image/webp'})}

    def __init__(self, *args, person, role, **kwargs):
        super().__init__(*args, **kwargs)
        self.person = person
        self.fields['full_name'].initial = person.full_name
        self.fields['email'].initial = person.email
        if role != 'student':
            self.fields.pop('group')
        self.order_fields(['full_name', 'email', 'group', 'bio', 'avatar', 'remove_avatar'])

    def clean_email(self):
        email = self.cleaned_data['email']
        if type(self.person).objects.exclude(pk=self.person.pk).filter(email__iexact=email).exists():
            raise forms.ValidationError(_("This email is already in use."))
        return email

    def clean_avatar(self):
        avatar = self.cleaned_data.get('avatar')
        if not avatar or not hasattr(avatar, 'content_type'):
            return avatar
        if avatar.size > 5 * 1024 * 1024:
            raise forms.ValidationError(_("Photo must be 5 MB or smaller."))
        head = avatar.read(12)
        avatar.seek(0)
        suffix = Path(avatar.name).suffix.lower()
        valid = ((suffix == '.png' and head.startswith(b'\x89PNG\r\n\x1a\n')) or
                 (suffix in {'.jpg', '.jpeg'} and head.startswith(b'\xff\xd8\xff')) or
                 (suffix == '.webp' and head[:4] == b'RIFF' and head[8:12] == b'WEBP'))
        if not valid:
            raise forms.ValidationError(_("Choose a PNG, JPEG or WebP photo."))
        return avatar


class SettingsForm(forms.ModelForm):
    class Meta:
        model = AccountSettings
        fields = ['notify_assignments', 'notify_grades', 'notify_deadlines']
        labels = {'notify_assignments': _("New assignments"), 'notify_grades': _("Grades and feedback"),
                  'notify_deadlines': _("Upcoming deadlines")}
