from datetime import timedelta
from unittest.mock import patch

from django.test import TestCase, Client, override_settings
from django.urls import reverse
from django.contrib.auth.models import User, Group
from django.utils import timezone
from django.core.files.uploadedfile import SimpleUploadedFile

from .models import Patient, Prescription, PrescriptionItem, MedicalReport, Appointment
from .services.appointment_service import book_appointment, AppointmentError
from .services import ai_router


class BaseSetup(TestCase):
    def setUp(self):
        self.doctor_group, _ = Group.objects.get_or_create(name='Doctor')
        self.recep_group, _ = Group.objects.get_or_create(name='Receptionist')

        self.doctor = User.objects.create_user(username='doc', password='pass12345')
        self.doctor.groups.add(self.doctor_group)
        self.reception = User.objects.create_user(username='rec', password='pass12345')
        self.reception.groups.add(self.recep_group)
        self.other = User.objects.create_user(username='other', password='pass12345')

        self.patient = Patient.objects.create(
            name='Test Patient',
            phone='017110004567',
            age=50,
            gender='male',
            district='Feni',
            chronic_conditions='Hypertension',
            allergies='Penicillin',
        )

    def login_doctor(self):
        self.client.login(username='doc', password='pass12345')

    def login_reception(self):
        self.client.login(username='rec', password='pass12345')


class PatientModelTests(BaseSetup):
    def test_patient_id_generated_and_unique(self):
        p2 = Patient.objects.create(
            name='Another', phone='01800000000', age=30, gender='female', district='Dhaka', chronic_conditions='Diabetes'
        )
        self.assertTrue(self.patient.patient_id.startswith('PT-'))
        self.assertTrue(p2.patient_id.startswith('PT-'))
        self.assertNotEqual(self.patient.patient_id, p2.patient_id)

    def test_phone_last4(self):
        self.assertEqual(self.patient.phone_last4, '4567')


class PermissionTests(BaseSetup):
    def test_dashboard_requires_login(self):
        resp = self.client.get(reverse('dashboard'))
        self.assertEqual(resp.status_code, 302)
        self.assertIn('/login/', resp.url)

    def test_reception_cannot_create_prescription(self):
        self.login_reception()
        resp = self.client.get(reverse('prescription_create', args=[self.patient.patient_id]))
        # redirected due to role check
        self.assertEqual(resp.status_code, 302)

    def test_doctor_can_access_prescription_create(self):
        self.login_doctor()
        resp = self.client.get(reverse('prescription_create', args=[self.patient.patient_id]))
        self.assertEqual(resp.status_code, 200)

    def test_unauthorized_user_cannot_access_patient_ehr(self):
        self.client.login(username='other', password='pass12345')
        resp = self.client.get(reverse('patient_detail', args=[self.patient.patient_id]))
        self.assertEqual(resp.status_code, 302)


class PatientSearchTests(BaseSetup):
    def test_search_by_patient_id(self):
        self.login_doctor()
        resp = self.client.get(reverse('dashboard'), {'q': self.patient.patient_id})
        self.assertContains(resp, self.patient.name)

    def test_search_by_phone(self):
        self.login_reception()
        resp = self.client.get(reverse('dashboard'), {'q': '4567'})
        self.assertContains(resp, self.patient.patient_id)


class PrescriptionTests(BaseSetup):
    def _create_prescription(self):
        rx = Prescription.objects.create(
            patient=self.patient,
            doctor=self.doctor,
            symptoms='Headache',
            diagnosis_or_assessment='Hypertension',
            advice='Rest',
            follow_up_date=timezone.localdate() + timedelta(days=7),
        )
        PrescriptionItem.objects.create(prescription=rx, medicine_name='Amlodipine', dosage='5mg 1+0+0', timing='after meal', duration='7 days')
        return rx

    def test_prescription_creation_view(self):
        self.login_doctor()
        url = reverse('prescription_create', args=[self.patient.patient_id])
        data = {
            'symptoms': 'Fever',
            'diagnosis_or_assessment': 'Viral',
            'advice': 'Drink water',
            'follow_up_date': (timezone.localdate() + timedelta(days=3)).isoformat(),
            'items-TOTAL_FORMS': '1',
            'items-INITIAL_FORMS': '0',
            'items-MIN_NUM_FORMS': '0',
            'items-MAX_NUM_FORMS': '1000',
            'items-0-medicine_name': 'Paracetamol',
            'items-0-dosage': '500mg 1+1+1',
            'items-0-timing': 'after meal',
            'items-0-duration': '3 days',
            'items-0-instructions': '',
        }
        resp = self.client.post(url, data)
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(Prescription.objects.count(), 1)
        self.assertEqual(PrescriptionItem.objects.count(), 1)

    def test_clone_prescription_creates_new_independent_copy(self):
        rx = self._create_prescription()
        self.login_doctor()
        url = reverse('prescription_clone', args=[self.patient.patient_id, rx.pk])
        # GET clone form
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Amlodipine')

        # POST cloned data
        data = {
            'symptoms': rx.symptoms,
            'diagnosis_or_assessment': rx.diagnosis_or_assessment,
            'advice': 'Updated advice',
            'follow_up_date': '',
            'items-TOTAL_FORMS': '1',
            'items-INITIAL_FORMS': '0',
            'items-MIN_NUM_FORMS': '0',
            'items-MAX_NUM_FORMS': '1000',
            'items-0-medicine_name': 'Amlodipine',
            'items-0-dosage': '10mg 1+0+0',
            'items-0-timing': 'after meal',
            'items-0-duration': '14 days',
            'items-0-instructions': 'increased',
        }
        resp = self.client.post(url, data)
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(Prescription.objects.filter(patient=self.patient).count(), 2)
        new_rx = Prescription.objects.exclude(pk=rx.pk).get()
        self.assertEqual(new_rx.source_prescription_id, rx.pk)
        self.assertEqual(new_rx.items.count(), 1)
        # original unchanged
        rx.refresh_from_db()
        self.assertEqual(rx.advice, 'Rest')
        self.assertEqual(rx.items.first().dosage, '5mg 1+0+0')


class AppointmentTests(BaseSetup):
    def test_appointment_serial_assignment(self):
        d = timezone.localdate() + timedelta(days=1)
        a1 = book_appointment(patient=self.patient, appointment_date=d, issue_note='A')
        p2 = Patient.objects.create(name='P2', phone='01800000001', age=40, gender='female', district='Dhaka', chronic_conditions='DM')
        a2 = book_appointment(patient=p2, appointment_date=d, issue_note='B')
        self.assertEqual(a1.serial_number, 1)
        self.assertEqual(a2.serial_number, 2)

    def test_duplicate_active_same_date_blocked(self):
        d = timezone.localdate() + timedelta(days=2)
        book_appointment(patient=self.patient, appointment_date=d, issue_note='A')
        with self.assertRaises(AppointmentError):
            book_appointment(patient=self.patient, appointment_date=d, issue_note='B')

    def test_appointment_booking_view(self):
        self.login_reception()
        d = timezone.localdate() + timedelta(days=3)
        resp = self.client.post(reverse('appointment_book'), {
            'patient': self.patient.pk,
            'appointment_date': d.isoformat(),
            'issue_note': 'Checkup',
        })
        self.assertEqual(resp.status_code, 302)
        appt = Appointment.objects.get(patient=self.patient, appointment_date=d)
        self.assertEqual(appt.serial_number, 1)


class AssistantTests(BaseSetup):
    def test_patient_verification_success(self):
        resp = self.client.post(reverse('assistant_verify'), {
            'patient_id': self.patient.patient_id,
            'phone_last4': '4567',
        })
        self.assertEqual(resp.status_code, 302)
        session = self.client.session
        self.assertEqual(session['assistant_patient']['patient_id'], self.patient.patient_id)

    def test_patient_verification_failure(self):
        resp = self.client.post(reverse('assistant_verify'), {
            'patient_id': self.patient.patient_id,
            'phone_last4': '0000',
        })
        self.assertEqual(resp.status_code, 302)
        session = self.client.session
        self.assertNotIn('assistant_patient', session)

    def test_assistant_requires_verification_for_chat(self):
        resp = self.client.post(reverse('assistant_chat'), {'message': 'hello'})
        self.assertEqual(resp.status_code, 302)
        # no crash, redirected

    def test_ai_booking_requires_confirmation_before_db_creation(self):
        # verify first
        self.client.post(reverse('assistant_verify'), {
            'patient_id': self.patient.patient_id,
            'phone_last4': '4567',
        })
        # send booking request
        msg = f"I am {self.patient.patient_id}. I want an appointment next Friday."
        resp = self.client.post(reverse('assistant_chat'), {'message': msg})
        self.assertEqual(resp.status_code, 302)
        # no appointment created yet
        self.assertEqual(Appointment.objects.count(), 0)
        session = self.client.session
        self.assertIn('assistant_pending_booking', session)

        # confirm
        resp = self.client.post(reverse('assistant_confirm_booking'))
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(Appointment.objects.count(), 1)
        appt = Appointment.objects.first()
        self.assertEqual(appt.booking_source, Appointment.SOURCE_AI)
        self.assertEqual(appt.patient_id, self.patient.id)


class AIFallbackTests(BaseSetup):
    @override_settings(GEMINI_API_KEY='')
    def test_missing_gemini_key_fallback(self):
        from clinic.services.gemini_service import analyze_report
        report = MedicalReport.objects.create(
            patient=self.patient,
            title='Test',
            report_type='lab',
            report_file=SimpleUploadedFile('test.pdf', b'%PDF-1.4 test', content_type='application/pdf'),
        )
        res = analyze_report(report)
        self.assertFalse(res.ok)
        self.assertIn('not configured', res.error.lower())

    @patch('clinic.services.ollama_service.requests.post')
    def test_ollama_unavailable_fallback(self, mock_post):
        from requests.exceptions import ConnectionError
        mock_post.side_effect = ConnectionError('nope')
        from clinic.services.ollama_service import _generate
        res = _generate('hello')
        self.assertFalse(res.ok)
        self.assertIn('ollama serve', res.error.lower())

    def test_ai_router_provider_switch(self):
        session = self.client.session
        session['ai_provider'] = 'ollama'
        session.save()
        # simulate request-like object
        from django.test import RequestFactory
        rf = RequestFactory()
        req = rf.get('/')
        req.session = self.client.session
        self.assertEqual(ai_router.get_provider(req), 'ollama')
