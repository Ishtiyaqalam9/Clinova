from django.conf import settings
from django.db import models, transaction, IntegrityError
from django.utils import timezone
from django.core.validators import MinValueValidator, MaxValueValidator
import random
import string


class Patient(models.Model):
    GENDER_CHOICES = [
        ('male', 'Male'),
        ('female', 'Female'),
        ('other', 'Other'),
    ]
    BLOOD_GROUP_CHOICES = [
        ('A+', 'A+'), ('A-', 'A-'), ('B+', 'B+'), ('B-', 'B-'),
        ('AB+', 'AB+'), ('AB-', 'AB-'), ('O+', 'O+'), ('O-', 'O-'),
    ]

    patient_id = models.CharField(max_length=20, unique=True, db_index=True, editable=False)
    name = models.CharField(max_length=150)
    phone = models.CharField(max_length=20, db_index=True)
    date_of_birth = models.DateField(null=True, blank=True)
    age = models.PositiveIntegerField(null=True, blank=True, validators=[MinValueValidator(0), MaxValueValidator(130)])
    gender = models.CharField(max_length=10, choices=GENDER_CHOICES)
    district = models.CharField(max_length=100)
    address = models.TextField(blank=True)
    blood_group = models.CharField(max_length=3, choices=BLOOD_GROUP_CHOICES, blank=True)
    chronic_conditions = models.TextField(help_text='Comma-separated or free text')
    allergies = models.TextField(blank=True)
    emergency_contact = models.CharField(max_length=100, blank=True)
    photo = models.ImageField(upload_to='patients/', blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.patient_id} - {self.name}"

    @property
    def phone_last4(self):
        digits = ''.join(ch for ch in (self.phone or '') if ch.isdigit())
        return digits[-4:] if len(digits) >= 4 else digits

    def save(self, *args, **kwargs):
        if not self.patient_id:
            self.patient_id = self._generate_unique_patient_id()
        # derive age roughly if dob provided and age missing
        if self.date_of_birth and not self.age:
            today = timezone.localdate()
            self.age = max(0, today.year - self.date_of_birth.year - ((today.month, today.day) < (self.date_of_birth.month, self.date_of_birth.day)))
        super().save(*args, **kwargs)

    @staticmethod
    def _generate_unique_patient_id():
        # Safe unique generation: PT-XXXX based on max numeric suffix + random retry on collision.
        prefix = 'PT-'
        for _ in range(20):
            with transaction.atomic():
                last = Patient.objects.select_for_update().order_by('-id').first()
                base_num = 1000
                if last and last.patient_id.startswith(prefix):
                    try:
                        base_num = max(base_num, int(last.patient_id.split('-', 1)[1]))
                    except (ValueError, IndexError):
                        pass
                # add small random offset to reduce collision in rare race + also handles gaps
                candidate_num = base_num + 1
                candidate = f"{prefix}{candidate_num}"
                if not Patient.objects.filter(patient_id=candidate).exists():
                    return candidate
                # fallback random
            candidate = prefix + ''.join(random.choices(string.digits, k=4))
            if not Patient.objects.filter(patient_id=candidate).exists():
                return candidate
        # last resort
        return prefix + timezone.now().strftime('%H%M%S%f')[-6:]


class MedicalReport(models.Model):
    REPORT_TYPE_CHOICES = [
        ('lab', 'Lab Report'),
        ('imaging', 'Imaging'),
        ('prescription_scan', 'Prescription Scan'),
        ('discharge', 'Discharge Summary'),
        ('other', 'Other'),
    ]

    patient = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name='reports')
    title = models.CharField(max_length=200)
    report_type = models.CharField(max_length=30, choices=REPORT_TYPE_CHOICES, default='lab')
    report_file = models.FileField(upload_to='reports/%Y/%m/')
    notes = models.TextField(blank=True)
    ai_summary = models.TextField(blank=True)
    ai_provider = models.CharField(max_length=30, blank=True)
    ai_analyzed_at = models.DateTimeField(null=True, blank=True)
    uploaded_at = models.DateTimeField(auto_now_add=True)
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='uploaded_reports')

    class Meta:
        ordering = ['-uploaded_at']

    def __str__(self):
        return f"{self.title} ({self.patient.patient_id})"

    @property
    def filename(self):
        return (self.report_file.name or '').split('/')[-1]

    @property
    def is_image(self):
        name = (self.report_file.name or '').lower()
        return name.endswith(('.png', '.jpg', '.jpeg'))

    @property
    def is_pdf(self):
        return (self.report_file.name or '').lower().endswith('.pdf')


class Prescription(models.Model):
    patient = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name='prescriptions')
    doctor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='prescriptions')
    symptoms = models.TextField()
    diagnosis_or_assessment = models.TextField()
    advice = models.TextField()
    follow_up_date = models.DateField(null=True, blank=True)
    source_prescription = models.ForeignKey('self', null=True, blank=True, on_delete=models.SET_NULL, related_name='cloned_prescriptions')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"Rx #{self.pk} - {self.patient.patient_id} ({self.created_at:%Y-%m-%d})"


class PrescriptionItem(models.Model):
    prescription = models.ForeignKey(Prescription, on_delete=models.CASCADE, related_name='items')
    medicine_name = models.CharField(max_length=200)
    dosage = models.CharField(max_length=100, help_text='e.g. 1+0+1')
    timing = models.CharField(max_length=100, help_text='e.g. after meal')
    duration = models.CharField(max_length=100, help_text='e.g. 7 days')
    instructions = models.CharField(max_length=255, blank=True)

    def __str__(self):
        return f"{self.medicine_name} ({self.dosage})"


class Appointment(models.Model):
    STATUS_PENDING = 'pending'
    STATUS_CONFIRMED = 'confirmed'
    STATUS_COMPLETED = 'completed'
    STATUS_CANCELLED = 'cancelled'
    STATUS_CHOICES = [
        (STATUS_PENDING, 'Pending'),
        (STATUS_CONFIRMED, 'Confirmed'),
        (STATUS_COMPLETED, 'Completed'),
        (STATUS_CANCELLED, 'Cancelled'),
    ]
    SOURCE_STAFF = 'staff'
    SOURCE_AI = 'ai_assistant'
    SOURCE_CHOICES = [
        (SOURCE_STAFF, 'Staff'),
        (SOURCE_AI, 'AI Assistant'),
    ]

    patient = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name='appointments')
    appointment_date = models.DateField(db_index=True)
    serial_number = models.PositiveIntegerField()
    issue_note = models.TextField(blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_PENDING)
    booking_source = models.CharField(max_length=20, choices=SOURCE_CHOICES, default=SOURCE_STAFF)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='created_appointments')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['appointment_date', 'serial_number']
        constraints = [
            models.UniqueConstraint(fields=['appointment_date', 'serial_number'], name='uniq_appointment_date_serial'),
        ]

    def __str__(self):
        return f"{self.appointment_date} #{self.serial_number} - {self.patient.patient_id}"

    @property
    def is_active(self):
        return self.status in {self.STATUS_PENDING, self.STATUS_CONFIRMED}
