from pathlib import Path
import os
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / '.env')

# Environment-driven settings (safe local defaults for development)
SECRET_KEY = os.environ.get('SECRET_KEY', 'django-insecure-dev-only-change-me')
DEBUG = os.environ.get('DEBUG', 'True').lower() in ('1', 'true', 'yes', 'on')

ALLOWED_HOSTS = [h.strip() for h in os.environ.get('ALLOWED_HOSTS', '127.0.0.1,localhost,.vercel.app').split(',') if h.strip()]
for host in ['127.0.0.1', 'localhost', '.vercel.app']:
    if host not in ALLOWED_HOSTS:
        ALLOWED_HOSTS.append(host)

# Vercel deployment hosts
VERCEL_URL = os.environ.get('VERCEL_URL', '')
VERCEL_PROJECT_PRODUCTION_URL = os.environ.get('VERCEL_PROJECT_PRODUCTION_URL', '')
for host in [VERCEL_URL, VERCEL_PROJECT_PRODUCTION_URL]:
    if host and host not in ALLOWED_HOSTS:
        ALLOWED_HOSTS.append(host)
if os.environ.get('VERCEL'):
    for h in ['.vercel.app', '.now.sh']:
        if h not in ALLOWED_HOSTS:
            ALLOWED_HOSTS.append(h)

CSRF_TRUSTED_ORIGINS = [o.strip() for o in os.environ.get('CSRF_TRUSTED_ORIGINS', '').split(',') if o.strip()]
for host in [VERCEL_URL, VERCEL_PROJECT_PRODUCTION_URL]:
    if host:
        origin = f'https://{host}'
        if origin not in CSRF_TRUSTED_ORIGINS:
            CSRF_TRUSTED_ORIGINS.append(origin)
if os.environ.get('VERCEL'):
    for origin in ['https://*.vercel.app', 'https://*.now.sh']:
        if origin not in CSRF_TRUSTED_ORIGINS:
            CSRF_TRUSTED_ORIGINS.append(origin)

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'clinic',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'meditrack.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'clinic.context_processors.clinic_context',
            ],
        },
    },
]

WSGI_APPLICATION = 'meditrack.wsgi.application'

# Local default: SQLite file in project. On Vercel we override NAME to /tmp below.
DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': BASE_DIR / 'db.sqlite3',
    }
}

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

LANGUAGE_CODE = 'en-us'
TIME_ZONE = 'Asia/Dhaka'
USE_I18N = True
USE_TZ = True

STATIC_URL = '/static/'
STATICFILES_DIRS = [BASE_DIR / 'clinic' / 'static']
STATIC_ROOT = BASE_DIR / 'staticfiles'
IS_VERCEL = bool(os.environ.get('VERCEL'))
STORAGES = {
    'default': {
        'BACKEND': 'django.core.files.storage.FileSystemStorage',
    },
    'staticfiles': {
        'BACKEND': 'whitenoise.storage.CompressedStaticFilesStorage',
    },
}

# Serve app static files directly via WhiteNoise on Vercel (no collectstatic build step required).
WHITENOISE_USE_FINDERS = IS_VERCEL or DEBUG
WHITENOISE_AUTOREFRESH = DEBUG
WHITENOISE_MANIFEST_STRICT = False

# Vercel serverless filesystem is read-only except /tmp.
# For demo deploy, use /tmp when running on Vercel (ephemeral; resets on cold starts).
MEDIA_URL = '/media/'
MEDIA_ROOT = Path('/tmp/media') if IS_VERCEL else (BASE_DIR / 'media')
try:
    MEDIA_ROOT.mkdir(parents=True, exist_ok=True)
except OSError:
    # Read-only filesystem on serverless; uploads may fail gracefully.
    pass

# Use /tmp sqlite DB on Vercel unless an external DB is configured later.
# NOTE: This is ephemeral and for hackathon demo only.
if IS_VERCEL and os.environ.get('USE_SQLITE_ON_VERCEL', 'True').lower() in ('1','true','yes','on'):
    DB_DIR = Path(os.environ.get('SQLITE_DIR', '/tmp'))
    try:
        DB_DIR.mkdir(parents=True, exist_ok=True)
        DATABASES['default']['NAME'] = DB_DIR / os.environ.get('SQLITE_NAME', 'db.sqlite3')
    except OSError:
        # Read-only filesystem fallback (best-effort for demo)
        pass

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

LOGIN_URL = 'login'
LOGIN_REDIRECT_URL = 'dashboard'
LOGOUT_REDIRECT_URL = 'login'

# File upload limits (5 MB)
MAX_UPLOAD_SIZE = 5 * 1024 * 1024
ALLOWED_REPORT_EXTENSIONS = {'.pdf', '.png', '.jpg', '.jpeg'}
ALLOWED_REPORT_CONTENT_TYPES = {
    'application/pdf',
    'image/png',
    'image/jpeg',
}

# AI settings
GEMINI_API_KEY = os.environ.get('GEMINI_API_KEY', '')
GEMINI_MODEL = os.environ.get('GEMINI_MODEL', 'gemini-2.5-flash')
GOOGLE_CLOUD_PROJECT = os.environ.get('GOOGLE_CLOUD_PROJECT', '')
OLLAMA_BASE_URL = os.environ.get('OLLAMA_BASE_URL', 'http://localhost:11434').rstrip('/')
OLLAMA_MODEL = os.environ.get('OLLAMA_MODEL', 'gemma3:4b')
AI_PROVIDER = os.environ.get('AI_PROVIDER', 'gemini').lower()
# Basic hardening toggles for demo
SESSION_COOKIE_HTTPONLY = True
CSRF_COOKIE_HTTPONLY = False
X_FRAME_OPTIONS = 'DENY'

# Production-style hardening toggles (off by default for local hackathon HTTP demo)
SESSION_COOKIE_SECURE = os.environ.get('SESSION_COOKIE_SECURE', 'False').lower() in ('1', 'true', 'yes', 'on')
CSRF_COOKIE_SECURE = os.environ.get('CSRF_COOKIE_SECURE', 'False').lower() in ('1', 'true', 'yes', 'on')
SECURE_SSL_REDIRECT = os.environ.get('SECURE_SSL_REDIRECT', 'False').lower() in ('1', 'true', 'yes', 'on')
SECURE_HSTS_SECONDS = int(os.environ.get('SECURE_HSTS_SECONDS', '0'))
SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
USE_X_FORWARDED_HOST = True
