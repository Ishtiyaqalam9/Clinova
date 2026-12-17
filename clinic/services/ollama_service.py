import json
import logging
import requests
from django.conf import settings
from .ai_router import AIResult

logger = logging.getLogger(__name__)

TIMEOUT = 60


def base_url():
    return getattr(settings, 'OLLAMA_BASE_URL', 'http://localhost:11434').rstrip('/')


def model_name():
    return getattr(settings, 'OLLAMA_MODEL', 'gemma3:4b')


def check_availability() -> bool:
    try:
        r = requests.get(f"{base_url()}/api/tags", timeout=3)
        return r.status_code == 200
    except Exception:
        # Includes connection refused/unreachable (common on Vercel where localhost Ollama is not available).
        return False


def _unavailable():
    return AIResult(
        ok=False,
        provider='ollama',
        error='Local AI is unavailable. Start Ollama with: ollama serve'
    )


def _generate(prompt: str) -> AIResult:
    try:
        r = requests.post(
            f"{base_url()}/api/generate",
            json={'model': model_name(), 'prompt': prompt, 'stream': False},
            timeout=TIMEOUT,
        )
        if r.status_code != 200:
            # try to surface friendly error
            if r.status_code == 404:
                return AIResult(ok=False, provider='ollama', error=f'Ollama model "{model_name()}" not found. Run: ollama pull {model_name()}')
            return AIResult(ok=False, provider='ollama', error='Local AI request failed. Make sure Ollama is running and the model is pulled.')
        data = r.json()
        text = (data.get('response') or '').strip()
        if not text:
            return AIResult(ok=False, provider='ollama', error='Local AI returned an empty response.')
        return AIResult(ok=True, provider='ollama', content=text, meta={'model': model_name()})
    except requests.exceptions.ConnectionError:
        return _unavailable()
    except requests.exceptions.Timeout:
        return AIResult(ok=False, provider='ollama', error='Local AI timed out. Please try again.')
    except Exception:
        logger.exception('Ollama generate error')
        return AIResult(ok=False, provider='ollama', error='Local AI error. Please try again.')


def analyze_report(report) -> AIResult:
    # Privacy/local mode: do not upload report binary to cloud. Ollama gemma3:4b may not support file vision via this simple API.
    # We provide a safe local text-only summary based on metadata/notes; if it's an image/pdf we explain limitation.
    name_lower = (report.report_file.name or '').lower()
    is_binary_visual = name_lower.endswith(('.png', '.jpg', '.jpeg', '.pdf'))
    base_info = {
        'title': report.title,
        'report_type': report.get_report_type_display(),
        'filename': report.filename,
        'notes': report.notes or '',
        'patient_conditions': report.patient.chronic_conditions,
    }
    if is_binary_visual and not report.notes:
        # We can still give a cautious metadata summary and limitation note.
        prompt = f"""
You are a medical report assistant. You DO NOT have the file contents, only metadata.
Write a short, cautious summary stating that local text-only mode cannot read the image/PDF content.
Include:
- Report metadata
- What a doctor should review manually
- A 3-bullet checklist
- End with: "This is not a diagnosis."
Metadata: {json.dumps(base_info, ensure_ascii=False)}
""".strip()
        res = _generate(prompt)
        if res.ok:
            prefix = "Local Privacy Mode note: image/PDF vision is not supported in this local text-only flow; no file was uploaded to cloud.\n\n"
            res.content = prefix + res.content
        return res

    # If notes exist, summarize them locally.
    prompt = f"""
You are a careful medical report assistant. Summarize the report using ONLY the metadata/notes provided.
Do not invent lab values.
Return:
1) Report type/date (if visible)
2) Important findings from notes
3) Abnormal values (only if clearly present in notes, else say not provided)
4) Three-bullet short summary
5) Final note: "This is not a diagnosis."

Data: {json.dumps(base_info, ensure_ascii=False)}
""".strip()
    res = _generate(prompt)
    if res.ok and 'not a diagnosis' not in res.content.lower():
        res.content += "\n\nNote: This is not a diagnosis."
    return res


def generate_briefing(context: dict) -> AIResult:
    prompt = f"""
You are a clinical decision-support assistant. Based ONLY on the provided patient context, produce:
1. Three-line clinical overview
2. Important trends (bullet points)
3. Items needing doctor attention (bullet points)

Rules:
- Do not diagnose definitively.
- Do not invent missing data.
- Be concise and practical.
- If information is insufficient, say so.
- End with: "Decision support only. Doctor remains responsible for clinical decisions."

PATIENT CONTEXT:
{json.dumps(context, ensure_ascii=False, indent=2)}
""".strip()
    return _generate(prompt)


def assistant_reply(message: str, context: dict) -> AIResult:
    prompt = f"""
You are Clinova Patient Safety Assistant for a chronic patient in Bangladesh.
Reply in simple, calm Bengali-friendly language (mix short Bengali phrases with simple English if helpful).

User message: {message}

PATIENT CONTEXT (minimum necessary):
{json.dumps(context, ensure_ascii=False, indent=2)}

STRICT SAFETY RULES:
- Never diagnose a disease definitively.
- Never prescribe a new medicine.
- Never change dosage or tell the patient to stop medication.
- Never claim to replace a doctor.
- Clearly label advice as preliminary educational guidance.
- Emergency red flags (severe chest pain, breathing difficulty, unconsciousness, stroke signs, severe bleeding, suicidal intent): tell them to seek immediate local emergency care NOW.
- Recommend contacting the treating doctor when appropriate.
- Use cautious language when information is incomplete.
- Keep response concise.
""".strip()
    res = _generate(prompt)
    if res.ok:
        # Ensure label presence gently
        lower = res.content.lower()
        if 'preliminary' not in lower and 'educational' not in lower:
            res.content = "Preliminary educational guidance (not a diagnosis):\n\n" + res.content
    return res
