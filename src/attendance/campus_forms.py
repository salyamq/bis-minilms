from pathlib import Path

from django import forms
from django.utils.translation import gettext_lazy as _

from .files import matches_file_signature
from .models import Course, FluorographyCertificate, NewsPost

CERTIFICATE_MIME_TYPES = {'.pdf': 'application/pdf', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.png': 'image/png'}


class NewsForm(forms.Form):
    audience = forms.ChoiceField(label=_("Audience"), choices=[('', _('Select an audience'))])
    course = forms.ModelChoiceField(label=_("Course"), queryset=Course.objects.none())
    title = forms.CharField(label=_("Title"), max_length=150)
    body = forms.CharField(label=_("Announcement"), max_length=5000, widget=forms.Textarea(attrs={'rows': 5}))

    def __init__(self, *args, person, role, **kwargs):
        super().__init__(*args, **kwargs)
        if role == 'teacher':
            self.fields.pop('audience')
            self.fields['course'].queryset = person.courses.all()
        else:
            self.fields.pop('course')
            self.fields['audience'].choices += [choice for choice in NewsPost.Audience.choices
                                                if choice[0] != NewsPost.Audience.COURSE]


class FluorographyUploadForm(forms.ModelForm):
    class Meta:
        model = FluorographyCertificate
        fields = ['examined_on', 'document']
        labels = {'examined_on': _("Examination date"), 'document': _("Certificate file")}
        help_texts = {'document': _("PDF, JPEG or PNG, up to 10 MB.")}
        widgets = {
            'examined_on': forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'}),
            'document': forms.FileInput(attrs={'accept': 'application/pdf,image/jpeg,image/png,.pdf,.jpg,.jpeg,.png'}),
        }

    def __init__(self, *args, today, **kwargs):
        super().__init__(*args, **kwargs)
        self.today = today
        self.fields['examined_on'].widget.attrs['max'] = today.isoformat()

    def clean_examined_on(self):
        examined_on = self.cleaned_data['examined_on']
        if examined_on > self.today:
            raise forms.ValidationError(_("Enter a date on or before today."))
        if FluorographyCertificate.expiry_date(examined_on) <= self.today:
            raise forms.ValidationError(_("The examination date must be less than one year ago."))
        return examined_on

    def clean_document(self):
        document = self.cleaned_data['document']
        if document.size > 10 * 1024 * 1024:
            raise forms.ValidationError(_("The certificate must be 10 MB or smaller."))
        mime = CERTIFICATE_MIME_TYPES.get(Path(document.name).suffix.lower())
        if not matches_file_signature(document, mime):
            raise forms.ValidationError(_("Choose a PDF, JPEG or PNG certificate."))
        return document


class FluorographyReviewForm(forms.Form):
    status = forms.ChoiceField(label=_("Decision"), choices=[('', _('Select a decision'))] + [
        choice for choice in FluorographyCertificate.Status.choices if choice[0] != FluorographyCertificate.Status.PENDING
    ])
    review_note = forms.CharField(label=_("Note for the student"), required=False, max_length=500,
                                  widget=forms.Textarea(attrs={'rows': 3}))

    def clean(self):
        data = super().clean()
        if data.get('status') == FluorographyCertificate.Status.RETURNED and not data.get('review_note'):
            self.add_error('review_note', _("Explain what the student needs to correct."))
        return data
