from django.db import transaction
from django.utils import timezone
from django.db.models import Max
from ..models import Appointment, Patient


class AppointmentError(Exception):
    pass


def get_next_serial(appointment_date):
    """Return next serial for date. Must be called inside a transaction for safety."""
    last = (
        Appointment.objects.select_for_update()
        .filter(appointment_date=appointment_date)
        .aggregate(m=Max('serial_number'))
    )['m']
    return (last or 0) + 1


def has_active_appointment(patient: Patient, appointment_date):
    return Appointment.objects.filter(
        patient=patient,
        appointment_date=appointment_date,
        status__in=[Appointment.STATUS_PENDING, Appointment.STATUS_CONFIRMED],
    ).exists()


def book_appointment(*, patient: Patient, appointment_date, issue_note='', booking_source=Appointment.SOURCE_STAFF, created_by=None, allow_duplicate_active=False):
    if appointment_date < timezone.localdate():
        raise AppointmentError('Appointment date cannot be in the past.')

    with transaction.atomic():
        if not allow_duplicate_active and has_active_appointment(patient, appointment_date):
            raise AppointmentError('This patient already has an active appointment on that date.')

        # Retry loop for safety against race on unique constraint
        for _ in range(5):
            serial = get_next_serial(appointment_date)
            try:
                appt = Appointment.objects.create(
                    patient=patient,
                    appointment_date=appointment_date,
                    serial_number=serial,
                    issue_note=(issue_note or '').strip(),
                    status=Appointment.STATUS_PENDING,
                    booking_source=booking_source,
                    created_by=created_by,
                )
                return appt
            except Exception as e:
                # likely unique constraint race; retry
                from django.db import IntegrityError
                if isinstance(e, IntegrityError):
                    continue
                raise
        raise AppointmentError('Could not assign a serial number. Please try again.')
