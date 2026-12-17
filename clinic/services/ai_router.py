import logging
from dataclasses import dataclass, field
from typing import Any, Optional
from django.conf import settings

logger = logging.getLogger(__name__)


@dataclass
class AIResult:
    ok: bool
    provider: str
    content: str = ''
    data: Optional[dict] = None
    error: str = ''
    meta: dict = field(default_factory=dict)


def get_provider(request=None) -> str:
    """Resolve provider: session override -> env default."""
    provider = None
    if request is not None:
        provider = (request.session.get('ai_provider') or '').strip().lower()
    if provider in ('gemini', 'ollama'):
        return provider
    default = getattr(settings, 'AI_PROVIDER', 'gemini').lower()
    return default if default in ('gemini', 'ollama') else 'gemini'


def set_provider(request, provider: str) -> str:
    provider = (provider or '').lower()
    if provider not in ('gemini', 'ollama'):
        provider = 'gemini'
    request.session['ai_provider'] = provider
    return provider


def provider_status() -> dict:
    from .gemini_service import is_configured as gemini_configured
    from .ollama_service import check_availability as ollama_available
    return {
        'gemini': {'configured': gemini_configured()},
        'ollama': {'available': ollama_available()},
    }


def _service_for(provider: str):
    if provider == 'ollama':
        from . import ollama_service as svc
    else:
        from . import gemini_service as svc
    return svc


def analyze_report(report, provider: str) -> AIResult:
    svc = _service_for(provider)
    try:
        return svc.analyze_report(report)
    except Exception as e:
        logger.exception('AI analyze_report failed provider=%s', provider)
        return AIResult(ok=False, provider=provider, error=f'AI analysis failed: {e.__class__.__name__}.')


def generate_briefing(context: dict, provider: str) -> AIResult:
    svc = _service_for(provider)
    try:
        return svc.generate_briefing(context)
    except Exception as e:
        logger.exception('AI briefing failed provider=%s', provider)
        return AIResult(ok=False, provider=provider, error=f'AI briefing failed: {e.__class__.__name__}.')


def assistant_reply(message: str, context: dict, provider: str) -> AIResult:
    svc = _service_for(provider)
    try:
        return svc.assistant_reply(message, context)
    except Exception as e:
        logger.exception('AI assistant_reply failed provider=%s', provider)
        return AIResult(ok=False, provider=provider, error=f'AI assistant failed: {e.__class__.__name__}.')


def parse_booking_intent(message: str, provider: str) -> AIResult:
    """Parse booking intent. Uses Gemini structured output when provider is gemini, else deterministic fallback."""
    if provider == 'gemini':
        from . import gemini_service as svc
        try:
            res = svc.parse_booking_intent(message)
            if res.ok:
                return res
            # fall back to deterministic parser
            logger.info('Gemini intent parse unavailable, using deterministic fallback: %s', res.error)
        except Exception:
            logger.exception('Gemini intent parse exception, falling back')
    # deterministic fallback (also used for ollama)
    from .intent_parser import parse_booking_intent_deterministic
    try:
        data = parse_booking_intent_deterministic(message)
        return AIResult(ok=True, provider=provider, data=data)
    except Exception as e:
        logger.exception('Deterministic intent parse failed')
        return AIResult(ok=False, provider=provider, error='Could not understand the booking request.')
