import os
from pathlib import Path

from django.core.wsgi import get_wsgi_application

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'meditrack.settings')

# Vercel serverless filesystem is read-only except /tmp.
# Best-effort demo bootstrap: migrate + seed on cold start when using /tmp SQLite.
if os.environ.get('VERCEL'):
    try:
        import django

        django.setup()
        from django.core.management import call_command
        from django.conf import settings

        db_name = str(settings.DATABASES.get('default', {}).get('NAME', ''))
        if db_name.startswith('/tmp'):
            db_path = Path(db_name)
            db_path.parent.mkdir(parents=True, exist_ok=True)
            flag = Path('/tmp/.clinova_bootstrapped')

            if not flag.exists() or not db_path.exists():
                try:
                    call_command('migrate', '--noinput', verbosity=0)
                except Exception:
                    # Don't crash app import on read-only/DB issues.
                    pass
                try:
                    call_command('seed_demo')
                except Exception:
                    pass
                try:
                    flag.write_text('ok')
                except Exception:
                    pass
    except Exception:
        # Never crash the WSGI import on Vercel.
        pass

application = get_wsgi_application()

# Vercel Python runtime looks for `app`.
app = application
