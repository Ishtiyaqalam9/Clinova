import json
import logging
import os
from django.conf import settings
from django.utils import timezone
from .ai_router import AIResult

logger = logging.getLogger(__name__)


def is_configured() -> bool:
    return bool(getattr(settings, 'GEMINI_API_KEY', ''))


def _client():
    # import lazily so app works without package issues in some envs
    from google import genai
    kwargs = {'api_key': settings.GEMINI_API_KEY}
    project = getattr(settings, 'GOOGLE_CLOUD_PROJECT', '')
    if project:
        # Optional env for deployments that use Google Cloud project context.
        os.environ.setdefault('GOOGLE_CLOUD_PROJECT', project)
    return genai.Client(**kwargs)


def _model_name():
    return getattr(settings, 'GEMINI_MODEL', 'gemini-2.5-flash') or 'gemini-2.5-flash'


def _safe_text(resp) -> str:
    text = getattr(resp, 'text', None) or ''
    return text.strip()


def analyze_report(report) -> AIResult:
    provider = 'gemini'
    if not is_configured():
        return AIResult(ok=False, provider=provider, error='Gemini API key is not configured. Add GEMINI_API_KEY to .env to use Cloud Mode.')

    prompt = (
        "You are a careful medical report assistant. Analyze the attached medical report.\n"
        "Return a concise plain-text summary with these sections:\n"
        "1) Report type/date (if visible)\n"
        "2) Important findings\n"
        "3) Abnormal values (only if clearly present)\n"
        "4) Three-bullet short summary\n"
        "5) Final note: 'This is not a diagnosis.'\n"
        "Rules: Do NOT invent values that are not visible. If something is unclear, say 'Not clearly visible'. "
        "Keep it factual and concise."
    )

    try:
        client = _client()
        contents = [prompt]

        # Attach file when possible. google-genai supports uploading via files or inline bytes.
        file_path = report.report_file.path
        name_lower = (report.report_file.name or '').lower()
        if name_lower.endswith('.pdf'):
            # upload file for better handling
            uploaded = client.files.upload(file=file_path, config={'display_name': report.filename, 'mime_type': 'application/pdf'})
            contents = [prompt, uploaded]
        elif name_lower.endswith(('.png', '.jpg', '.jpeg')):
            mime = 'image/png' if name_lower.endswith('.png') else 'image/jpeg'
            with open(file_path, 'rb') as f:
                data = f.read()
            from google.genai import types
            contents = [prompt, types.Part.from_bytes(data=data, mime_type=mime)]
        else:
            return AIResult(ok=False, provider=provider, error='Unsupported file type for Gemini analysis.')

        resp = client.models.generate_content(
            model=_model_name(),
            contents=contents,
        )
        text = _safe_text(resp)
        if not text:
            return AIResult(ok=False, provider=provider, error='Gemini returned an empty response.')
        # Enforce disclaimer presence
        if 'not a diagnosis' not in text.lower():
            text += "\n\nNote: This is not a diagnosis."
        return AIResult(ok=True, provider=provider, content=text, meta={'model': _model_name()})
    except Exception as e:
        logger.exception('Gemini analyze_report error')
        msg = 'Gemini analysis failed. Please check API key/model availability.'
        # common helpful hints without leaking secrets
        err = str(e).lower()
        if 'api key' in err or 'permission' in err or 'unauthorized' in err:
            msg = 'Gemini API key is missing or invalid.'
        elif 'not found' in err and 'model' in err:
            msg = f'Gemini model "{_model_name()}" was not found. Check GEMINI_MODEL.'
        return AIResult(ok=False, provider=provider, error=msg)


def generate_briefing(context: dict) -> AIResult:
    provider = 'gemini'
    if not is_configured():
        return AIResult(ok=False, provider=provider, error='Gemini API key is not configured. Add GEMINI_API_KEY to .env to use Cloud Mode.')

    prompt = f"""
You are a clinical decision-support assistant for a doctor. Based ONLY on the provided patient context, produce:
1. Three-line clinical overview
2. Important trends (bullet points)
3. Items needing doctor attention (bullet points)

Rules:
- Do not diagnose definitively.
- Do not invent missing data.
- Be concise and practical.
- If information is insufficient, say so.
- End with: "Decision support only. Doctor remains responsible for clinical decisions."

PATIENT CONTEXT (minimal):
{json.dumps(context, ensure_ascii=False, indent=2)}
""".strip()
    try:
        client = _client()
        resp = client.models.generate_content(model=_model_name(), contents=prompt)
        text = _safe_text(resp)
        if not text:
            return AIResult(ok=False, provider=provider, error='Gemini returned an empty response.')
        return AIResult(ok=True, provider=provider, content=text, meta={'model': _model_name()})
    except Exception as e:
        logger.exception('Gemini briefing error')
        return AIResult(ok=False, provider=provider, error='Gemini briefing failed. Check API key/model and try again.')


def assistant_reply(message: str, context: dict) -> AIResult:
    provider = 'gemini'
    if not is_configured():
        return AIResult(ok=False, provider=provider, error='Gemini API key is not configured. Add GEMINI_API_KEY to .env to use Cloud Mode.')

    prompt = f"""
You are Clinova Patient Safety Assistant for a chronic patient in Bangladesh.
Respond in simple, calm Bengali-friendly language (you may mix short Bengali phrases with simple English if helpful).
The user message is: {message}

PATIENT CONTEXT (minimum necessary, may be partial):
{json.dumps(context, ensure_ascii=False, indent=2)}

STRICT SAFETY RULES:
- Never diagnose a disease definitively.
- Never prescribe a new medicine.
- Never change dosage or tell the patient to stop medication.
- Never claim to replace a doctor.
- Clearly label advice as preliminary educational guidance.
- If emergency red flags are present (severe chest pain, breathing difficulty, unconsciousness, stroke signs, severe bleeding, suicidal intent), tell them to seek immediate local emergency care NOW and stop normal advice.
- Recommend contacting the treating doctor when appropriate.
- Use cautious language when information is incomplete.
- Keep response concise and practical.
""".strip()
    try:
        client = _client()
        resp = client.models.generate_content(model=_model_name(), contents=prompt)
        text = _safe_text(resp)
        if not text:
            return AIResult(ok=False, provider=provider, error='Gemini returned an empty response.')
        return AIResult(ok=True, provider=provider, content=text, meta={'model': _model_name()})
    except Exception:
        logger.exception('Gemini assistant error')
        return AIResult(ok=False, provider=provider, error='Gemini assistant is unavailable right now. Please try again or switch to Privacy Mode.')


def parse_booking_intent(message: str) -> AIResult:
    provider = 'gemini'
    if not is_configured():
        return AIResult(ok=False, provider=provider, error='Gemini not configured.')
    prompt = f"""
Extract appointment booking intent from the message.
Return ONLY valid JSON with this exact schema:
{{
  "intent": "book_appointment" or "general",
  "patient_id": string or null,
  "requested_date": "YYYY-MM-DD" or null,
  "issue_note": string or null,
  "confidence": number between 0 and 1
}}

Rules:
- If the user wants to book/schedule an appointment, intent is "book_appointment".
- Parse relative dates like "next Friday", "tomorrow" relative to today: {timezone.localdate().isoformat()} (Asia/Dhaka).
- patient_id should look like PT-1001 if present.
- Do not include any extra keys or text.

Message: {message}
""".strip()
    try:
        client = _client()
        resp = client.models.generate_content(
            model=_model_name(),
            contents=prompt,
            config={'response_mime_type': 'application/json'},
        )
        text = _safe_text(resp)
        data = json.loads(text)
        # normalize
        out = {
            'intent': data.get('intent') if data.get('intent') in ('book_appointment', 'general') else 'general',
            'patient_id': (str(data.get('patient_id')).upper().strip() if data.get('patient_id') else None),
            'requested_date': data.get('requested_date') or None,
            'issue_note': (data.get('issue_note') or '').strip() or None,
            'confidence': float(data.get('confidence') or 0.5),
        }
        return AIResult(ok=True, provider=provider, data=out)
    except Exception:
        logger.exception('Gemini parse_booking_intent error')
        return AIResult(ok=False, provider=provider, error='Gemini intent parsing failed.')
