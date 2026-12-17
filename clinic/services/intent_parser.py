import re
from datetime import datetime, timedelta
from django.utils import timezone


WEEKDAYS = {
    'monday': 0, 'tuesday': 1, 'wednesday': 2, 'thursday': 3,
    'friday': 4, 'saturday': 5, 'sunday': 6,
    'mon': 0, 'tue': 1, 'tues': 1, 'wed': 2, 'thu': 3, 'thur': 3, 'thurs': 3,
    'fri': 4, 'sat': 5, 'sun': 6,
}


def _next_weekday(from_date, weekday, include_today=False, next_week=False):
    days_ahead = weekday - from_date.weekday()
    if next_week:
        # "next Friday" means the Friday of next week if today is before/at Friday ambiguity;
        # common-sense: always at least 1 day ahead, and prefer next week's occurrence.
        if days_ahead <= 0:
            days_ahead += 7
        days_ahead += 7
        # but if that overshoots by 7 in a confusing way, normalize: we want the coming "next X"
        # Simpler: upcoming this week then +7
        return from_date + timedelta(days=days_ahead - 7) if False else from_date + timedelta(days=(weekday - from_date.weekday() + 7) % 7 + 7)
    if days_ahead < 0 or (days_ahead == 0 and not include_today):
        days_ahead += 7
    return from_date + timedelta(days=days_ahead)


def parse_date_from_text(text: str, today=None):
    today = today or timezone.localdate()
    t = text.lower().strip()

    if 'day after tomorrow' in t:
        return today + timedelta(days=2)
    if 'tomorrow' in t:
        return today + timedelta(days=1)
    if 'today' in t:
        return today

    # explicit YYYY-MM-DD or DD/MM/YYYY or DD-MM-YYYY
    m = re.search(r'\b(20\d{2})-(\d{1,2})-(\d{1,2})\b', t)
    if m:
        try:
            return datetime(int(m.group(1)), int(m.group(2)), int(m.group(3))).date()
        except ValueError:
            pass
    m = re.search(r'\b(\d{1,2})[/-](\d{1,2})[/-](20\d{2})\b', t)
    if m:
        try:
            return datetime(int(m.group(3)), int(m.group(2)), int(m.group(1))).date()
        except ValueError:
            pass

    # "next Friday" / "on Friday"
    m = re.search(r'\b(next\s+)?(monday|tuesday|wednesday|thursday|friday|saturday|sunday|mon|tue|tues|wed|thu|thur|thurs|fri|sat|sun)\b', t)
    if m:
        next_week = bool(m.group(1))
        wd = WEEKDAYS[m.group(2)]
        if next_week:
            # next week's that weekday
            days_ahead = (wd - today.weekday() + 7) % 7
            if days_ahead == 0:
                days_ahead = 7
            # "next Friday" usually means the one after this coming one if close; use +7 for clarity when already coming
            return today + timedelta(days=days_ahead + 7) if days_ahead <= 2 else today + timedelta(days=days_ahead)
        else:
            days_ahead = (wd - today.weekday() + 7) % 7
            if days_ahead == 0:
                days_ahead = 7
            return today + timedelta(days=days_ahead)

    return None


def parse_booking_intent_deterministic(message: str) -> dict:
    """Return structured intent from free text. No DB access."""
    text = (message or '').strip()
    lower = text.lower()

    # patient id
    pid_match = re.search(r'\b(PT-\d{3,})\b', text, re.IGNORECASE)
    patient_id = pid_match.group(1).upper() if pid_match else None

    # booking intent detection
    booking_keywords = ['appointment', 'book', 'serial', 'visit', 'schedule', 'doctor', 'slot']
    is_booking = any(k in lower for k in booking_keywords) and bool(parse_date_from_text(text) or 'appointment' in lower or 'book' in lower)

    requested_date = parse_date_from_text(text)
    # issue note: remove id and date phrases crudely
    issue_note = text
    if pid_match:
        issue_note = issue_note.replace(pid_match.group(0), '')
    issue_note = re.sub(r'\b(next\s+)?(monday|tuesday|wednesday|thursday|friday|saturday|sunday|mon|tue|tues|wed|thu|thur|thurs|fri|sat|sun)\b', '', issue_note, flags=re.IGNORECASE)
    issue_note = re.sub(r'\b(today|tomorrow|day after tomorrow)\b', '', issue_note, flags=re.IGNORECASE)
    issue_note = re.sub(r'\b(20\d{2}-\d{1,2}-\d{1,2}|\d{1,2}[/-]\d{1,2}[/-]20\d{2})\b', '', issue_note)
    issue_note = re.sub(r'\b(i am|i\'m|my id is|patient id|want|to|an|a|for|on|please|book|appointment|serial|visit|schedule|see doctor)\b', '', issue_note, flags=re.IGNORECASE)
    issue_note = re.sub(r'\s+', ' ', issue_note).strip(' .,-:')
    if len(issue_note) < 3:
        issue_note = ''

    return {
        'intent': 'book_appointment' if is_booking else 'general',
        'patient_id': patient_id,
        'requested_date': requested_date.isoformat() if requested_date else None,
        'issue_note': issue_note,
        'confidence': 0.75 if (is_booking and patient_id and requested_date) else (0.5 if is_booking else 0.2),
    }
