import json
import logging
from datetime import timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import logout
from django.contrib.auth.decorators import login_required
from django.db.models import Q, Count
from django.http import FileResponse, Http404, HttpResponseForbidden, JsonResponse
import os
from django.conf import settings as django_settings
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .decorators import doctor_required, staff_role_required
from .forms import (
    PatientForm, MedicalReportForm, PrescriptionForm, PrescriptionItemFormSet,
    AppointmentForm, AssistantVerifyForm,
)
from .models import Patient, MedicalReport, Prescription, PrescriptionItem, Appointment
from .services import ai_router
from .services.appointment_service import book_appointment, AppointmentError

logger = logging.getLogger(__name__)


def _is_doctor(user):
    return user.is_authenticated and (user.is_superuser or user.groups.filter(name='Doctor').exists())


def _is_receptionist(user):
    return user.is_authenticated and (user.is_superuser or user.groups.filter(name='Receptionist').exists())


def logout_view(request):
    """Allow GET logout for simplicity in demo (POST also works)."""
    if request.method in ('GET', 'POST'):
        logout(request)
        messages.success(request, 'You have been logged out.')
    return redirect('login')


@staff_role_required
def dashboard(request):
    q = (request.GET.get('q') or '').strip()
    patients = []
    if q:
        patients = Patient.objects.filter(
            Q(patient_id__icontains=q) | Q(name__icontains=q) | Q(phone__icontains=q)
        ).order_by('name')[:20]

    today = timezone.localdate()
    context = {
        'q': q,
        'patients': patients,
        'total_patients': Patient.objects.count(),
        'todays_appointments': Appointment.objects.filter(appointment_date=today).exclude(status=Appointment.STATUS_CANCELLED).count(),
        'pending_reports': MedicalReport.objects.filter(ai_summary='').count(),
        'today_appointments': Appointment.objects.filter(appointment_date=today).select_related('patient').exclude(status=Appointment.STATUS_CANCELLED).order_by('serial_number')[:15],
        'today': today,
    }
    return render(request, 'clinic/dashboard.html', context)


@staff_role_required
def patient_create(request):
    if request.method == 'POST':
        form = PatientForm(request.POST, request.FILES)
        if form.is_valid():
            try:
                patient = form.save()
            except OSError:
                messages.error(request, 'Storage is unavailable in this deployment environment (read-only filesystem). Patient could not be saved.')
                return render(request, 'clinic/patient_form.html', {'form': form, 'title': 'Register New Patient'})
            messages.success(request, f'Patient registered successfully. Patient ID: {patient.patient_id}')
            return render(request, 'clinic/patient_success.html', {'patient': patient})
    else:
        form = PatientForm()
    return render(request, 'clinic/patient_form.html', {'form': form, 'title': 'Register New Patient'})


@staff_role_required
def patient_detail(request, patient_id):
    patient = get_object_or_404(Patient, patient_id=patient_id)
    reports = patient.reports.select_related('uploaded_by').all()
    prescriptions = patient.prescriptions.select_related('doctor').prefetch_related('items').all()
    appointments = patient.appointments.select_related('created_by').all()[:20]
    briefing = request.session.get(f'briefing_{patient.patient_id}')
    context = {
        'patient': patient,
        'reports': reports,
        'prescriptions': prescriptions,
        'appointments': appointments,
        'can_prescribe': _is_doctor(request.user),
        'ai_provider': ai_router.get_provider(request),
        'ai_briefing': briefing,
    }
    return render(request, 'clinic/patient_detail.html', context)


@staff_role_required
def report_upload(request, patient_id):
    patient = get_object_or_404(Patient, patient_id=patient_id)
    if request.method == 'POST':
        form = MedicalReportForm(request.POST, request.FILES)
        if form.is_valid():
            report = form.save(commit=False)
            report.patient = patient
            report.uploaded_by = request.user
            try:
                report.save()
            except OSError:
                messages.error(request, 'File storage is unavailable in this deployment environment (read-only filesystem). Upload could not be saved.')
                return render(request, 'clinic/report_upload.html', {'form': form, 'patient': patient})
            messages.success(request, 'Report uploaded successfully. You can now run AI analysis if desired.')
            return redirect('patient_detail', patient_id=patient.patient_id)
    else:
        form = MedicalReportForm()
    return render(request, 'clinic/report_upload.html', {'form': form, 'patient': patient})


def _is_staff_role(user):
    return bool(user.is_authenticated and (user.is_superuser or user.groups.filter(name__in=['Doctor', 'Receptionist']).exists()))


@login_required
def protected_media(request, path):
    """Serve uploaded media only to authenticated staff roles."""
    if not _is_staff_role(request.user):
        return HttpResponseForbidden('Not allowed')
    from django.views.static import serve as static_serve
    return static_serve(request, path, document_root=django_settings.MEDIA_ROOT, show_indexes=False)


@login_required
def report_download(request, pk):
    """Protected report download - no public media exposure."""
    report = get_object_or_404(MedicalReport, pk=pk)
    user = request.user
    if not (user.is_superuser or user.groups.filter(name__in=['Doctor', 'Receptionist']).exists()):
        return HttpResponseForbidden('Not allowed')
    try:
        return FileResponse(report.report_file.open('rb'), as_attachment=False, filename=report.filename)
    except FileNotFoundError:
        raise Http404('File not found')


@staff_role_required
@require_POST
def report_analyze(request, pk):
    report = get_object_or_404(MedicalReport, pk=pk)
    provider = ai_router.get_provider(request)
    # explicit action only (button posts here)
    result = ai_router.analyze_report(report, provider)
    if result.ok:
        report.ai_summary = result.content
        report.ai_provider = result.provider
        report.ai_analyzed_at = timezone.now()
        report.save(update_fields=['ai_summary', 'ai_provider', 'ai_analyzed_at'])
        messages.success(request, f'AI summary generated using {result.provider.title()} mode.')
    else:
        messages.error(request, result.error)
    return redirect('patient_detail', patient_id=report.patient.patient_id)


@doctor_required
def prescription_create(request, patient_id):
    patient = get_object_or_404(Patient, patient_id=patient_id)
    if request.method == 'POST':
        form = PrescriptionForm(request.POST)
        formset = PrescriptionItemFormSet(request.POST)
        if form.is_valid() and formset.is_valid():
            prescription = form.save(commit=False)
            prescription.patient = patient
            prescription.doctor = request.user
            prescription.save()
            formset.instance = prescription
            items = formset.save(commit=False)
            # delete marked
            for obj in formset.deleted_objects:
                obj.delete()
            saved_any = False
            for item in items:
                # skip completely empty rows
                if not item.medicine_name.strip():
                    continue
                item.prescription = prescription
                item.save()
                saved_any = True
            # also handle existing items not changed (none here)
            if not saved_any and not prescription.items.exists():
                # ensure at least one item
                prescription.delete()
                messages.error(request, 'Add at least one medicine item.')
                return render(request, 'clinic/prescription_form.html', {
                    'form': form, 'formset': formset, 'patient': patient, 'title': 'New Prescription'
                })
            messages.success(request, 'Prescription saved successfully.')
            return redirect('prescription_detail', pk=prescription.pk)
        else:
            messages.error(request, 'Please correct the errors below.')
    else:
        form = PrescriptionForm()
        formset = PrescriptionItemFormSet()
    return render(request, 'clinic/prescription_form.html', {
        'form': form, 'formset': formset, 'patient': patient, 'title': 'New Prescription'
    })


@doctor_required
def prescription_clone(request, patient_id, prescription_pk):
    patient = get_object_or_404(Patient, patient_id=patient_id)
    source = get_object_or_404(Prescription.objects.prefetch_related('items'), pk=prescription_pk, patient=patient)

    if request.method == 'POST':
        form = PrescriptionForm(request.POST)
        formset = PrescriptionItemFormSet(request.POST)
        if form.is_valid() and formset.is_valid():
            prescription = form.save(commit=False)
            prescription.patient = patient
            prescription.doctor = request.user
            prescription.source_prescription = source
            prescription.save()
            formset.instance = prescription
            items = formset.save(commit=False)
            for obj in formset.deleted_objects:
                if obj.pk:
                    obj.delete()
            saved_any = False
            for item in items:
                if not item.medicine_name.strip():
                    continue
                item.prescription = prescription
                item.pk = None  # ensure new
                item.save()
                saved_any = True
            if not saved_any:
                prescription.delete()
                messages.error(request, 'Add at least one medicine item.')
                return render(request, 'clinic/prescription_form.html', {
                    'form': form, 'formset': formset, 'patient': patient,
                    'title': 'Clone Prescription', 'source': source
                })
            messages.success(request, f'Prescription cloned from #{source.pk} and saved as a new prescription.')
            return redirect('prescription_detail', pk=prescription.pk)
        else:
            messages.error(request, 'Please correct the errors below.')
    else:
        initial = {
            'symptoms': source.symptoms,
            'diagnosis_or_assessment': source.diagnosis_or_assessment,
            'advice': source.advice,
            'follow_up_date': source.follow_up_date,
        }
        form = PrescriptionForm(initial=initial)
        items_qs = source.items.all()
        initial_items = []
        for it in items_qs:
            initial_items.append({
                'medicine_name': it.medicine_name,
                'dosage': it.dosage,
                'timing': it.timing,
                'duration': it.duration,
                'instructions': it.instructions,
            })
        # Build a formset prefilled as "new" rows. Use prefix and management form override via initial data approach.
        PrescriptionItemFormSetClone = type('PrescriptionItemFormSetClone', (object,), {})  # placeholder
        from django.forms import inlineformset_factory
        from .forms import PrescriptionItemForm
        CloneFormSet = inlineformset_factory(
            Prescription, PrescriptionItem, form=PrescriptionItemForm,
            extra=max(len(initial_items), 1), can_delete=True
        )
        formset = CloneFormSet(initial=initial_items)
        # Mark as unsaved by ensuring no instance pk is bound
        for f in formset.forms:
            f.instance.pk = None
        return render(request, 'clinic/prescription_form.html', {
            'form': form, 'formset': formset, 'patient': patient,
            'title': f'Clone Prescription (from #{source.pk})', 'source': source
        })

    # POST invalid fallthrough
    return render(request, 'clinic/prescription_form.html', {
        'form': form, 'formset': formset, 'patient': patient,
        'title': f'Clone Prescription (from #{source.pk})', 'source': source
    })


@login_required
def prescription_detail(request, pk):
    prescription = get_object_or_404(Prescription.objects.select_related('patient', 'doctor').prefetch_related('items'), pk=pk)
    user = request.user
    if not (user.is_superuser or user.groups.filter(name__in=['Doctor', 'Receptionist']).exists()):
        return HttpResponseForbidden('Not allowed')
    return render(request, 'clinic/prescription_detail.html', {'prescription': prescription})


@staff_role_required
def appointment_list(request):
    date_str = (request.GET.get('date') or '').strip()
    today = timezone.localdate()
    try:
        selected_date = timezone.datetime.fromisoformat(date_str).date() if date_str else today
    except ValueError:
        selected_date = today
    appointments = Appointment.objects.filter(appointment_date=selected_date).select_related('patient', 'created_by').order_by('serial_number')
    return render(request, 'clinic/appointment_list.html', {
        'appointments': appointments,
        'selected_date': selected_date,
        'today': today,
    })


@staff_role_required
def appointment_book(request):
    initial = {}
    patient_id = (request.GET.get('patient') or '').strip()
    if patient_id:
        p = Patient.objects.filter(patient_id=patient_id).first()
        if p:
            initial['patient'] = p
    if request.method == 'POST':
        form = AppointmentForm(request.POST)
        if form.is_valid():
            try:
                appt = book_appointment(
                    patient=form.cleaned_data['patient'],
                    appointment_date=form.cleaned_data['appointment_date'],
                    issue_note=form.cleaned_data.get('issue_note', ''),
                    booking_source=Appointment.SOURCE_STAFF,
                    created_by=request.user,
                )
                messages.success(request, f'Appointment booked: {appt.patient.patient_id} on {appt.appointment_date} (Serial #{appt.serial_number}).')
                return redirect('appointment_list')
            except AppointmentError as e:
                messages.error(request, str(e))
    else:
        form = AppointmentForm(initial=initial)
    return render(request, 'clinic/appointment_book.html', {'form': form})


@staff_role_required
@require_POST
def appointment_update_status(request, pk):
    appt = get_object_or_404(Appointment, pk=pk)
    status = (request.POST.get('status') or '').strip()
    valid = {c[0] for c in Appointment.STATUS_CHOICES}
    if status not in valid:
        messages.error(request, 'Invalid status.')
    else:
        appt.status = status
        appt.save(update_fields=['status'])
        messages.success(request, f'Appointment #{appt.serial_number} marked as {appt.get_status_display()}.')
    next_url = request.POST.get('next') or request.META.get('HTTP_REFERER') or 'appointment_list'
    return redirect(next_url)


@doctor_required
@require_POST
def patient_briefing(request, patient_id):
    patient = get_object_or_404(Patient, patient_id=patient_id)
    provider = ai_router.get_provider(request)

    recent_prescriptions = []
    for rx in patient.prescriptions.prefetch_related('items').all()[:3]:
        recent_prescriptions.append({
            'date': rx.created_at.date().isoformat(),
            'symptoms': rx.symptoms[:200],
            'diagnosis_or_assessment': rx.diagnosis_or_assessment[:200],
            'medicines': [it.medicine_name for it in rx.items.all()[:8]],
        })
    recent_reports = []
    for r in patient.reports.all()[:3]:
        recent_reports.append({
            'date': r.uploaded_at.date().isoformat(),
            'title': r.title,
            'type': r.get_report_type_display(),
            'summary': (r.ai_summary or '')[:400],
        })
    recent_appointments = []
    for a in patient.appointments.all()[:3]:
        recent_appointments.append({
            'date': a.appointment_date.isoformat(),
            'status': a.get_status_display(),
            'issue': (a.issue_note or '')[:120],
        })

    context = {
        'patient': {
            'patient_id': patient.patient_id,
            'age': patient.age,
            'gender': patient.get_gender_display(),
            'chronic_conditions': patient.chronic_conditions,
            'allergies': patient.allergies or 'None reported',
        },
        'recent_prescriptions': recent_prescriptions,
        'recent_report_summaries': recent_reports,
        'recent_appointments': recent_appointments,
    }
    result = ai_router.generate_briefing(context, provider)
    if result.ok:
        # store in session for display (avoid DB write needed for this transient briefing)
        request.session[f'briefing_{patient.patient_id}'] = {
            'content': result.content,
            'provider': result.provider,
            'generated_at': timezone.now().isoformat(),
        }
        messages.success(request, f'AI briefing generated using {result.provider.title()} mode.')
    else:
        messages.error(request, result.error)
    return redirect('patient_detail', patient_id=patient.patient_id)


# -------------------- Patient Assistant (verification-gated) --------------------

EMERGENCY_KEYWORDS = [
    'chest pain', 'shortness of breath', 'breathing difficulty', "can't breathe", 'cannot breathe',
    'unconscious', 'fainted', 'stroke', 'face drooping', 'slurred speech', 'paralysis',
    'severe bleeding', 'heavy bleeding', 'suicidal', 'suicide', 'kill myself', 'heart attack',
    'বুকে ব্যথা', 'শ্বাসকষ্ট', 'অজ্ঞান', 'স্ট্রোক', 'রক্তপাত', 'আত্মহত্যা'
]


def _is_emergency(text: str) -> bool:
    t = (text or '').lower()
    return any(k in t for k in EMERGENCY_KEYWORDS)


def _assistant_session(request):
    return request.session.get('assistant_patient')


def _assistant_set_patient(request, patient):
    request.session['assistant_patient'] = {
        'patient_id': patient.patient_id,
        'name': patient.name,
        'verified_at': timezone.now().isoformat(),
    }


def _assistant_clear(request):
    for k in ['assistant_patient', 'assistant_messages', 'assistant_pending_booking']:
        request.session.pop(k, None)


def assistant_home(request):
    verified = _assistant_session(request)
    patient = None
    if verified:
        patient = Patient.objects.filter(patient_id=verified.get('patient_id')).first()
        if not patient:
            _assistant_clear(request)
            verified = None
    form = AssistantVerifyForm()
    messages_history = request.session.get('assistant_messages', [])
    pending_booking = request.session.get('assistant_pending_booking')
    return render(request, 'clinic/assistant.html', {
        'verified': verified,
        'patient': patient,
        'form': form,
        'chat_messages': messages_history,
        'pending_booking': pending_booking,
        'ai_provider': ai_router.get_provider(request),
    })


@require_POST
def assistant_verify(request):
    form = AssistantVerifyForm(request.POST)
    if not form.is_valid():
        for err in form.errors.values():
            messages.error(request, err.as_text())
        return redirect('assistant_home')
    patient_id = form.cleaned_data['patient_id']
    last4 = form.cleaned_data['phone_last4']
    patient = Patient.objects.filter(patient_id=patient_id).first()
    if not patient or patient.phone_last4 != last4:
        # generic message to avoid leaking which part failed
        messages.error(request, 'Verification failed. Please check Patient ID and last 4 phone digits.')
        return redirect('assistant_home')
    _assistant_clear(request)
    _assistant_set_patient(request, patient)
    request.session['assistant_messages'] = [{
        'role': 'assistant',
        'content': (
            f"Verified. Hello {patient.name} ({patient.patient_id}). "
            "I can share preliminary educational guidance based on your record summary. "
            "I cannot diagnose, prescribe new medicine, or change your dosage. "
            "How can I help you today? (আপনি কিভাবে সাহায্য চান?)"
        )
    }]
    messages.success(request, 'Patient verified successfully.')
    return redirect('assistant_home')


@require_POST
def assistant_chat(request):
    verified = _assistant_session(request)
    if not verified:
        messages.error(request, 'Please verify patient identity first.')
        return redirect('assistant_home')

    patient = get_object_or_404(Patient, patient_id=verified['patient_id'])
    user_message = (request.POST.get('message') or '').strip()
    if not user_message:
        messages.error(request, 'Please enter a message.')
        return redirect('assistant_home')
    if len(user_message) > 1000:
        messages.error(request, 'Message is too long. Please keep it under 1000 characters.')
        return redirect('assistant_home')

    history = request.session.get('assistant_messages', [])
    history.append({'role': 'user', 'content': user_message})

    provider = ai_router.get_provider(request)

    # Emergency handling (deterministic, no normal chat continuation)
    if _is_emergency(user_message):
        reply = (
            "This may be an emergency. Please seek immediate local emergency care now / এখনই নিকটস্থ জরুরি সেবায় যান। "
            "Call your local emergency number or go to the nearest hospital. "
            "Do not wait for online advice. Contact your treating doctor immediately if possible."
        )
        history.append({'role': 'assistant', 'content': reply, 'meta': 'safety'})
        request.session['assistant_messages'] = history[-12:]
        request.session.modified = True
        return redirect('assistant_home')

    # Booking intent detection (no DB write here)
    intent_res = ai_router.parse_booking_intent(user_message, provider)
    intent = intent_res.data if intent_res.ok and intent_res.data else {'intent': 'general'}
    if intent.get('intent') == 'book_appointment':
        # validate minimal required pieces
        requested_pid = (intent.get('patient_id') or patient.patient_id).upper()
        if requested_pid != patient.patient_id:
            reply = (
                f"I can only assist with the verified patient ({patient.patient_id}). "
                "For another patient, please reset and verify again."
            )
            history.append({'role': 'assistant', 'content': reply})
            request.session['assistant_messages'] = history[-12:]
            request.session.modified = True
            return redirect('assistant_home')

        requested_date = intent.get('requested_date')
        if not requested_date:
            reply = "I can help book an appointment. Please tell me the preferred date (e.g., next Friday or 2026-12-25)."
            history.append({'role': 'assistant', 'content': reply})
            request.session['assistant_messages'] = history[-12:]
            request.session.modified = True
            return redirect('assistant_home')

        # parse/validate date
        try:
            appt_date = timezone.datetime.fromisoformat(requested_date).date()
        except ValueError:
            appt_date = None
        if not appt_date:
            reply = "I couldn't understand the appointment date. Please use a clear date like 'next Friday' or YYYY-MM-DD."
            history.append({'role': 'assistant', 'content': reply})
            request.session['assistant_messages'] = history[-12:]
            request.session.modified = True
            return redirect('assistant_home')
        if appt_date < timezone.localdate():
            reply = "That date is in the past. Please choose today or a future date."
            history.append({'role': 'assistant', 'content': reply})
            request.session['assistant_messages'] = history[-12:]
            request.session.modified = True
            return redirect('assistant_home')

        pending = {
            'patient_id': patient.patient_id,
            'patient_name': patient.name,
            'appointment_date': appt_date.isoformat(),
            'issue_note': (intent.get('issue_note') or 'Requested via AI assistant').strip()[:255],
            'provider': provider,
        }
        request.session['assistant_pending_booking'] = pending
        reply = (
            f"Appointment request understood (not booked yet).\n"
            f"- Patient: {patient.patient_id} ({patient.name})\n"
            f"- Requested date: {appt_date.isoformat()}\n"
            f"- Issue: {pending['issue_note']}\n\n"
            "Please confirm below to create this appointment. I will only book it after your confirmation."
        )
        history.append({'role': 'assistant', 'content': reply, 'meta': 'booking_preview'})
        request.session['assistant_messages'] = history[-12:]
        request.session.modified = True
        return redirect('assistant_home')

    # Normal safety-aware assistant reply (minimal context only)
    context = {
        'patient': {
            'patient_id': patient.patient_id,
            'age': patient.age,
            'gender': patient.get_gender_display(),
            'chronic_conditions': patient.chronic_conditions,
            'allergies': patient.allergies or 'None reported',
        },
        'recent_prescriptions': [
            {
                'date': rx.created_at.date().isoformat(),
                'diagnosis': rx.diagnosis_or_assessment[:150],
                'medicines': [it.medicine_name for it in rx.items.all()[:5]],
            }
            for rx in patient.prescriptions.prefetch_related('items').all()[:2]
        ],
        'recent_report_summaries': [
            {'date': r.uploaded_at.date().isoformat(), 'title': r.title, 'summary': (r.ai_summary or '')[:250]}
            for r in patient.reports.all()[:2]
        ],
    }
    result = ai_router.assistant_reply(user_message, context, provider)
    if result.ok:
        reply = result.content
    else:
        reply = result.error + " If this is urgent, please contact your doctor or local emergency services."

    history.append({'role': 'assistant', 'content': reply, 'provider': provider})
    request.session['assistant_messages'] = history[-12:]
    request.session.modified = True
    return redirect('assistant_home')


@require_POST
def assistant_confirm_booking(request):
    verified = _assistant_session(request)
    if not verified:
        messages.error(request, 'Please verify patient identity first.')
        return redirect('assistant_home')
    pending = request.session.get('assistant_pending_booking')
    if not pending:
        messages.error(request, 'No pending appointment request to confirm.')
        return redirect('assistant_home')
    if pending.get('patient_id') != verified.get('patient_id'):
        messages.error(request, 'Pending booking does not match verified patient.')
        request.session.pop('assistant_pending_booking', None)
        return redirect('assistant_home')

    patient = get_object_or_404(Patient, patient_id=pending['patient_id'])
    try:
        appt_date = timezone.datetime.fromisoformat(pending['appointment_date']).date()
    except Exception:
        messages.error(request, 'Invalid pending appointment date. Please try again.')
        request.session.pop('assistant_pending_booking', None)
        return redirect('assistant_home')

    try:
        appt = book_appointment(
            patient=patient,
            appointment_date=appt_date,
            issue_note=pending.get('issue_note', 'Requested via AI assistant'),
            booking_source=Appointment.SOURCE_AI,
            created_by=None,
        )
        history = request.session.get('assistant_messages', [])
        history.append({
            'role': 'assistant',
            'content': (
                f"Appointment confirmed.\n"
                f"- Patient: {patient.patient_id} ({patient.name})\n"
                f"- Date: {appt.appointment_date.isoformat()}\n"
                f"- Serial: #{appt.serial_number}\n"
                f"- Status: {appt.get_status_display()}\n\n"
                "Please bring your previous reports/medicines if available. This is administrative booking support, not medical advice."
            ),
            'meta': 'booking_confirmed'
        })
        request.session['assistant_messages'] = history[-12:]
        request.session.pop('assistant_pending_booking', None)
        request.session.modified = True
        messages.success(request, f'Appointment booked. Serial #{appt.serial_number} for {appt.appointment_date}.')
    except AppointmentError as e:
        messages.error(request, str(e))
    return redirect('assistant_home')


@require_POST
def assistant_reset(request):
    _assistant_clear(request)
    messages.info(request, 'Assistant session cleared.')
    return redirect('assistant_home')


@require_POST
def set_ai_provider(request):
    provider = ai_router.set_provider(request, request.POST.get('provider'))
    messages.success(request, f'AI provider switched to {provider.title()} mode.')
    next_url = request.POST.get('next') or request.META.get('HTTP_REFERER') or '/'
    return redirect(next_url)
