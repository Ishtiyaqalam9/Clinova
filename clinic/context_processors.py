from django.conf import settings


def clinic_context(request):
    user = getattr(request, 'user', None)
    is_doctor = bool(user and user.is_authenticated and (user.groups.filter(name='Doctor').exists() or user.is_superuser))
    is_receptionist = bool(user and user.is_authenticated and (user.groups.filter(name='Receptionist').exists() or user.is_superuser))
    return {
        'is_doctor': is_doctor,
        'is_receptionist': is_receptionist,
        'AI_PROVIDER_DEFAULT': getattr(settings, 'AI_PROVIDER', 'gemini'),
        'GEMINI_MODEL': getattr(settings, 'GEMINI_MODEL', ''),
        'OLLAMA_MODEL': getattr(settings, 'OLLAMA_MODEL', ''),
    }
