from django.core.management.base import BaseCommand
from django.contrib.auth.models import User, Group
from django.utils import timezone
from django.db import transaction
from datetime import timedelta

from clinic.models import Patient, MedicalReport, Prescription, PrescriptionItem, Appointment


class Command(BaseCommand):
    help = 'Seed demo data for Clinova (idempotent).'

    def handle(self, *args, **options):
        with transaction.atomic():
            doctor_group, _ = Group.objects.get_or_create(name='Doctor')
            recep_group, _ = Group.objects.get_or_create(name='Receptionist')

            doctor, created = User.objects.get_or_create(username='doctor', defaults={
                'first_name': 'Demo', 'last_name': 'Doctor', 'email': 'doctor@clinova.local'
            })
            if created:
                doctor.set_password('doctor123')
                doctor.save()
            doctor.groups.add(doctor_group)

            receptionist, created = User.objects.get_or_create(username='reception', defaults={
                'first_name': 'Demo', 'last_name': 'Receptionist', 'email': 'reception@clinova.local'
            })
            if created:
                receptionist.set_password('reception123')
                receptionist.save()
            receptionist.groups.add(recep_group)

            # Patients
            p1, _ = Patient.objects.get_or_create(
                patient_id='PT-1001',
                defaults={
                    'name': 'Rahim Uddin',
                    'phone': '017110004567',
                    'age': 58,
                    'gender': 'male',
                    'district': 'Feni',
                    'address': 'Sadar, Feni, Bangladesh',
                    'blood_group': 'B+',
                    'chronic_conditions': 'Hypertension, Ischemic heart disease',
                    'allergies': 'Penicillin',
                    'emergency_contact': '017110009999 (Wife)',
                }
            )
            # ensure fields (in case existed)
            p1.name = 'Rahim Uddin'
            p1.phone = '017110004567'
            p1.age = 58
            p1.gender = 'male'
            p1.district = 'Feni'
            p1.chronic_conditions = 'Hypertension, Ischemic heart disease'
            p1.allergies = 'Penicillin'
            p1.save()

            p2, _ = Patient.objects.get_or_create(
                patient_id='PT-1002',
                defaults={
                    'name': 'Nasrin Akter',
                    'phone': '018220003210',
                    'age': 45,
                    'gender': 'female',
                    'district': 'Comilla',
                    'address': 'Laksham, Comilla, Bangladesh',
                    'blood_group': 'O+',
                    'chronic_conditions': 'Type 2 Diabetes, Hypothyroidism',
                    'allergies': '',
                    'emergency_contact': '018220008888 (Brother)',
                }
            )

            # Prescriptions for PT-1001
            if not p1.prescriptions.exists():
                rx1 = Prescription.objects.create(
                    patient=p1,
                    doctor=doctor,
                    symptoms='Chest discomfort on exertion, occasional headache',
                    diagnosis_or_assessment='Stable angina with uncontrolled hypertension (demo)',
                    advice='Low salt diet, regular BP monitoring, light walking as tolerated. Return if chest pain worsens.',
                    follow_up_date=timezone.localdate() + timedelta(days=30),
                )
                PrescriptionItem.objects.bulk_create([
                    PrescriptionItem(prescription=rx1, medicine_name='Amlodipine', dosage='5mg 1+0+0', timing='after meal', duration='30 days', instructions='Morning'),
                    PrescriptionItem(prescription=rx1, medicine_name='Aspirin', dosage='75mg 0+1+0', timing='after meal', duration='30 days', instructions=''),
                    PrescriptionItem(prescription=rx1, medicine_name='Atorvastatin', dosage='10mg 0+0+1', timing='after meal', duration='30 days', instructions='Night'),
                ])

                rx2 = Prescription.objects.create(
                    patient=p1,
                    doctor=doctor,
                    symptoms='Follow-up visit, BP better but occasional dizziness',
                    diagnosis_or_assessment='Hypertension follow-up (demo)',
                    advice='Continue medicines, hydrate adequately, avoid sudden standing. Bring BP log.',
                    follow_up_date=timezone.localdate() + timedelta(days=15),
                    source_prescription=rx1,
                )
                PrescriptionItem.objects.bulk_create([
                    PrescriptionItem(prescription=rx2, medicine_name='Amlodipine', dosage='5mg 1+0+0', timing='after meal', duration='15 days', instructions='Morning'),
                    PrescriptionItem(prescription=rx2, medicine_name='Aspirin', dosage='75mg 0+1+0', timing='after meal', duration='15 days', instructions=''),
                ])

            # Prescription for PT-1002
            if not p2.prescriptions.exists():
                rx = Prescription.objects.create(
                    patient=p2,
                    doctor=doctor,
                    symptoms='Increased thirst, fatigue',
                    diagnosis_or_assessment='Type 2 Diabetes follow-up (demo)',
                    advice='Diet control, walking 30 min/day, monitor fasting glucose.',
                    follow_up_date=timezone.localdate() + timedelta(days=14),
                )
                PrescriptionItem.objects.bulk_create([
                    PrescriptionItem(prescription=rx, medicine_name='Metformin', dosage='500mg 1+0+1', timing='after meal', duration='14 days', instructions=''),
                ])

            # Report metadata (no real file required) - create only if none exist
            if not p1.reports.exists():
                # create a tiny placeholder file in memory? easier to skip file creation; but FileField needs a file.
                # We'll create a simple text file as a placeholder PDF-named? No, extension validation applies to uploads via form, not model.
                # Safer to create an actual small .txt? model allows any name at DB level; but our form validates. We'll store a .pdf-like dummy content.
                from django.core.files.base import ContentFile
                report = MedicalReport(
                    patient=p1,
                    title='CBC Report (Demo metadata)',
                    report_type='lab',
                    notes='Demo placeholder report metadata. No real patient document.',
                    uploaded_by=receptionist,
                    ai_summary='Demo summary: CBC report metadata available. No abnormal values provided. This is not a diagnosis.',
                    ai_provider='seed',
                    ai_analyzed_at=timezone.now(),
                )
                report.report_file.save('demo_cbc_report.pdf', ContentFile(b'%PDF-1.4\n% Demo placeholder\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF'), save=True)

            # Appointments
            today = timezone.localdate()
            tomorrow = today + timedelta(days=1)
            yesterday = today - timedelta(days=1)

            def ensure_appt(patient, date, serial, status, note, source, created_by):
                Appointment.objects.get_or_create(
                    appointment_date=date,
                    serial_number=serial,
                    defaults={
                        'patient': patient,
                        'status': status,
                        'issue_note': note,
                        'booking_source': source,
                        'created_by': created_by,
                    }
                )

            ensure_appt(p1, yesterday, 1, Appointment.STATUS_COMPLETED, 'BP follow-up (past)', Appointment.SOURCE_STAFF, receptionist)
            ensure_appt(p1, today, 1, Appointment.STATUS_CONFIRMED, 'Chest discomfort follow-up', Appointment.SOURCE_STAFF, receptionist)
            ensure_appt(p2, today, 2, Appointment.STATUS_PENDING, 'Diabetes follow-up', Appointment.SOURCE_AI, None)
            ensure_appt(p2, tomorrow, 1, Appointment.STATUS_PENDING, 'Routine check', Appointment.SOURCE_STAFF, receptionist)

        self.stdout.write(self.style.SUCCESS('Demo data seeded successfully.'))
        self.stdout.write('Demo users: doctor/doctor123, reception/reception123')
        self.stdout.write('Demo patients: PT-1001 (Rahim Uddin, last4 4567), PT-1002 (Nasrin Akter, last4 3210)')
