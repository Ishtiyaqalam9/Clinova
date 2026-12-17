from django.contrib import admin
from .models import Patient, MedicalReport, Prescription, PrescriptionItem, Appointment


class PrescriptionItemInline(admin.TabularInline):
    model = PrescriptionItem
    extra = 0


@admin.register(Patient)
class PatientAdmin(admin.ModelAdmin):
    list_display = ('patient_id', 'name', 'phone', 'district', 'blood_group', 'created_at')
    search_fields = ('patient_id', 'name', 'phone', 'district')
    list_filter = ('district', 'blood_group', 'gender')


@admin.register(MedicalReport)
class MedicalReportAdmin(admin.ModelAdmin):
    list_display = ('title', 'patient', 'report_type', 'uploaded_at', 'ai_provider')
    search_fields = ('title', 'patient__patient_id', 'patient__name')
    list_filter = ('report_type', 'ai_provider')


@admin.register(Prescription)
class PrescriptionAdmin(admin.ModelAdmin):
    list_display = ('id', 'patient', 'doctor', 'created_at', 'follow_up_date')
    search_fields = ('patient__patient_id', 'patient__name', 'doctor__username')
    inlines = [PrescriptionItemInline]


@admin.register(Appointment)
class AppointmentAdmin(admin.ModelAdmin):
    list_display = ('appointment_date', 'serial_number', 'patient', 'status', 'booking_source')
    list_filter = ('status', 'booking_source', 'appointment_date')
    search_fields = ('patient__patient_id', 'patient__name')
