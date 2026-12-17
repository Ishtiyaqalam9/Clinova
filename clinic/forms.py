from django import forms
from django.conf import settings
from django.utils import timezone
from .models import Patient, MedicalReport, Prescription, PrescriptionItem, Appointment
import os


class BootstrapMixin:
    """Apply Bootstrap classes to form fields."""

    def _bootstrapify(self):
        for name, field in self.fields.items():
            widget = field.widget
            existing = widget.attrs.get('class', '')
            if isinstance(widget, (forms.CheckboxInput, forms.RadioSelect)):
                cls = 'form-check-input'
            elif isinstance(widget, forms.Select):
                cls = 'form-select'
            elif isinstance(widget, forms.FileInput):
                cls = 'form-control'
            else:
                cls = 'form-control'
            widget.attrs['class'] = (existing + ' ' + cls).strip()
            if not widget.attrs.get('placeholder') and isinstance(widget, (forms.TextInput, forms.NumberInput, forms.EmailInput, forms.DateInput)):
                widget.attrs['placeholder'] = field.label or name.replace('_', ' ').title()


class PatientForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = Patient
        fields = [
            'name', 'phone', 'date_of_birth', 'age', 'gender', 'district', 'address',
            'blood_group', 'chronic_conditions', 'allergies', 'emergency_contact', 'photo'
        ]
        widgets = {
            'date_of_birth': forms.DateInput(attrs={'type': 'date'}),
            'chronic_conditions': forms.Textarea(attrs={'rows': 3}),
            'allergies': forms.Textarea(attrs={'rows': 2}),
            'address': forms.Textarea(attrs={'rows': 2}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._bootstrapify()
        self.fields['date_of_birth'].required = False
        self.fields['age'].required = False

    def clean(self):
        cleaned = super().clean()
        dob = cleaned.get('date_of_birth')
        age = cleaned.get('age')
        if not dob and age is None:
            # allow, but encourage one; not hard error for demo
            pass
        if dob and dob > timezone.localdate():
            self.add_error('date_of_birth', 'Date of birth cannot be in the future.')
        phone = (cleaned.get('phone') or '').strip()
        digits = ''.join(ch for ch in phone if ch.isdigit())
        if len(digits) < 6:
            self.add_error('phone', 'Enter a valid phone number (at least 6 digits).')
        return cleaned


class MedicalReportForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = MedicalReport
        fields = ['title', 'report_type', 'report_file', 'notes']
        widgets = {
            'notes': forms.Textarea(attrs={'rows': 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._bootstrapify()
        self.fields['report_file'].widget.attrs['accept'] = '.pdf,.png,.jpg,.jpeg'

    def clean_report_file(self):
        f = self.cleaned_data.get('report_file')
        if not f:
            return f
        max_size = getattr(settings, 'MAX_UPLOAD_SIZE', 5 * 1024 * 1024)
        if f.size > max_size:
            raise forms.ValidationError(f'File is too large. Maximum size is {max_size // (1024 * 1024)} MB.')
        ext = os.path.splitext(f.name)[1].lower()
        allowed_exts = getattr(settings, 'ALLOWED_REPORT_EXTENSIONS', {'.pdf', '.png', '.jpg', '.jpeg'})
        if ext not in allowed_exts:
            raise forms.ValidationError('Unsupported file type. Allowed: PDF, PNG, JPG, JPEG.')
        content_type = getattr(f, 'content_type', '')
        allowed_types = getattr(settings, 'ALLOWED_REPORT_CONTENT_TYPES', set())
        # Some browsers send jpeg variations; be lenient but safe
        if content_type and allowed_types and content_type not in allowed_types:
            # allow common alias
            if not (content_type == 'image/jpg' and 'image/jpeg' in allowed_types):
                raise forms.ValidationError('Invalid file content type.')
        return f


class PrescriptionForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = Prescription
        fields = ['symptoms', 'diagnosis_or_assessment', 'advice', 'follow_up_date']
        widgets = {
            'symptoms': forms.Textarea(attrs={'rows': 3}),
            'diagnosis_or_assessment': forms.Textarea(attrs={'rows': 3}),
            'advice': forms.Textarea(attrs={'rows': 3}),
            'follow_up_date': forms.DateInput(attrs={'type': 'date'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._bootstrapify()
        self.fields['follow_up_date'].required = False

    def clean_follow_up_date(self):
        d = self.cleaned_data.get('follow_up_date')
        if d and d < timezone.localdate():
            raise forms.ValidationError('Follow-up date cannot be in the past.')
        return d


class PrescriptionItemForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = PrescriptionItem
        fields = ['medicine_name', 'dosage', 'timing', 'duration', 'instructions']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._bootstrapify()
        for f in ['medicine_name', 'dosage', 'timing', 'duration']:
            self.fields[f].required = False  # handled at formset level for extra rows
        self.fields['instructions'].required = False


PrescriptionItemFormSet = forms.inlineformset_factory(
    Prescription,
    PrescriptionItem,
    form=PrescriptionItemForm,
    extra=1,
    can_delete=True,
    min_num=1,
    validate_min=False,  # we validate manually to allow nicer messages
)


class AppointmentForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = Appointment
        fields = ['patient', 'appointment_date', 'issue_note']
        widgets = {
            'appointment_date': forms.DateInput(attrs={'type': 'date'}),
            'issue_note': forms.Textarea(attrs={'rows': 3, 'placeholder': 'Reason for visit / issue note'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._bootstrapify()
        self.fields['patient'].queryset = Patient.objects.order_by('name')
        self.fields['patient'].label_from_instance = lambda obj: f"{obj.patient_id} - {obj.name} ({obj.phone})"

    def clean_appointment_date(self):
        d = self.cleaned_data.get('appointment_date')
        if d and d < timezone.localdate():
            raise forms.ValidationError('Appointment date cannot be in the past.')
        return d


class AssistantVerifyForm(BootstrapMixin, forms.Form):
    patient_id = forms.CharField(max_length=20, label='Patient ID', widget=forms.TextInput(attrs={'placeholder': 'e.g. PT-1001'}))
    phone_last4 = forms.CharField(max_length=4, label='Last 4 digits of phone', widget=forms.TextInput(attrs={'placeholder': '1234'}))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._bootstrapify()

    def clean_patient_id(self):
        return (self.cleaned_data.get('patient_id') or '').strip().upper()

    def clean_phone_last4(self):
        v = (self.cleaned_data.get('phone_last4') or '').strip()
        if not (v.isdigit() and len(v) == 4):
            raise forms.ValidationError('Enter exactly the last 4 digits.')
        return v
