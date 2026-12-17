# Clinova — Chronic Care MVP

Clinova is a Django-based, hackathon-ready MVP for patient management, digital health records, prescriptions, appointments, and privacy-aware AI assistance for chronic patients in Bangladesh.

> **Demo only:** All patients are fictional. AI output is decision support / preliminary educational guidance — **not a diagnosis**. Never use real patient data in this demo setup.

## Features

- Doctor & Receptionist staff roles (Django auth + groups)
- Patient registration with generated Patient ID (`PT-1001` etc.)
- Patient search and EHR timeline (reports, prescriptions, appointments, AI summaries)
- Report upload with PDF/PNG/JPG/JPEG + size validation, protected download
- Prescription creator with dynamic medicine rows (Django formset + vanilla JS)
- Clone previous prescription as a **new independent record**
- Appointment booking with safe, transactional serial number assignment
- AI services layer (Gemini cloud mode + Ollama local privacy mode):
  - Explicit report analyzer (no silent transmission)
  - Doctor's 30-second briefing
  - Patient Safety Assistant with verification gate
  - Conversational appointment booking with confirmation before DB write
  - Graceful fallback if Gemini key missing or Ollama offline

## Tech Stack

Python 3.10+, Django 5.x, SQLite, Bootstrap 5 CDN, Bootstrap Icons, Pillow, python-dotenv, `google-genai`, `requests`.

No React / DRF / Redis / Celery / Docker.

---

## Setup

### 1. Create and activate virtual environment

macOS/Linux:

```bash
cd /path/to/Clinova
python3 -m venv .venv
source .venv/bin/activate
```

Windows (PowerShell):

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
```

### 2. Install requirements

```bash
pip install -r requirements.txt
```

### 3. Environment variables

```bash
cp .env.example .env
```

Edit `.env` and add your Gemini key if you want Cloud Mode:

```env
SECRET_KEY=<generate-a-django-secret-key>
DEBUG=True
ALLOWED_HOSTS=127.0.0.1,localhost
GEMINI_API_KEY=
GEMINI_MODEL=gemini-2.5-flash
OLLAMA_BASE_URL=http://localhost:11434
OLLAMA_MODEL=gemma3:4b
AI_PROVIDER=gemini
```

> Never commit `.env` or any real API key. `.gitignore` excludes it.

Generate a SECRET_KEY if needed:

```bash
python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"
```

### 4. Migrations

```bash
python manage.py makemigrations --check
python manage.py migrate
python manage.py check
```

### 5. Create superuser (optional, for Django admin)

```bash
python manage.py createsuperuser
```

### 6. Load demo data

```bash
python manage.py seed_demo
```

This command is idempotent — safe to run multiple times.

Demo users:

| Role | Username | Password |
|---|---|---|
| Doctor | `doctor` | `doctor123` |
| Receptionist | `reception` | `reception123` |

Demo patients:

| Patient ID | Name | Phone last 4 |
|---|---|---|
| `PT-1001` | Rahim Uddin (Feni, cardiac/hypertension) | `4567` |
| `PT-1002` | Nasrin Akter (Comilla, diabetes) | `3210` |

### 7. Ollama (Privacy Mode, optional)

Install/start Ollama, then pull the configured model:

```bash
ollama serve
```

In another terminal:

```bash
ollama pull gemma3:4b
```

If Ollama is offline, the app shows:

> Local AI is unavailable. Start Ollama with: ollama serve

### 8. Start Django server

```bash
python manage.py runserver
```

Open: <http://127.0.0.1:8000/>

### 9. Tests

```bash
python manage.py test
```

---

## Demo URLs

| URL | Purpose |
|---|---|
| `/` | Staff dashboard (login required) |
| `/login/` | Staff login |
| `/patients/new/` | Register patient |
| `/patients/PT-1001/` | Patient EHR |
| `/patients/PT-1001/prescriptions/new/` | New prescription |
| `/appointments/` | Appointment management |
| `/assistant/` | Patient Safety Assistant (patient verification flow) |
| `/admin/` | Django admin (superuser) |

---

## Five-minute judge demo flow

1. **Login as doctor** at `/login/` (`doctor` / `doctor123`).
2. **Dashboard**: show total patients, today's appointments, and search `PT-1001`.
3. **Open EHR** `PT-1001`: show chronic conditions, allergies, reports, prescriptions, appointments.
4. **Upload a report** (optional) then click **Analyze with AI**. Toggle AI mode in navbar:
   - Cloud (Gemini) — requires `GEMINI_API_KEY`
   - Privacy (Ollama) — requires `ollama serve`
   - If unavailable, show graceful fallback message.
5. **Prescription**: click **New Prescription**, add a medicine row via JS, save. Then click **Clone Latest** and save — show a separate prescription ID created.
6. **Appointment**: book a date, show auto-assigned serial number; open `/appointments/` and confirm serial ordering.
7. **Doctor briefing**: click **Generate AI Briefing** on EHR and show three-line overview (or fallback message).
8. **Patient Assistant** `/assistant/`: verify `PT-1001` / `4567`, ask a safety question, then type `I am PT-1001. I want an appointment next Friday.` Show interpreted booking preview, click **Confirm booking**, and show assigned serial.
9. **Safety check**: type `severe chest pain` and show emergency red-flag guidance.

---

## AI Provider Rules

- Navbar toggle stores provider in session; env `AI_PROVIDER` is the default.
- `GEMINI_API_KEY` missing disables cloud actions gracefully.
- Ollama offline shows the friendly startup instruction.
- Report AI analysis is explicit — triggered only by the **Analyze with AI** POST button.
- No raw report contents, medical history, API keys, or full sensitive prompts are logged.
- AI output is escaped in templates and never rendered as unsafe HTML.

## Privacy & Security Notes

- Staff pages require authentication and role checks.
- Assistant requires Patient ID + phone last 4 verification in a session; only minimum context is fetched.
- CSRF is enabled for every POST form.
- Uploads validate extension, MIME type, and file size.
- Media is served only through protected staff views; no public listing.
- DEBUG is configurable via `.env`.

## Limitations / Remaining Risks

- SQLite + local file media are suitable for a hackathon demo, not production hosting.
- Local Ollama text mode cannot truly "read" image/PDF contents via this simple integration; it summarizes metadata/notes and states the limitation.
- AI output can still be imperfect; clinical staff must verify all recommendations.
- No SMS/email OTP is used — assistant verification uses demo Patient ID + phone last 4.
- Session-stored assistant chat is temporary and not encrypted at rest beyond Django session config.

---

## Project Structure (key files)

```
meditrack/
  settings.py, urls.py, wsgi.py, asgi.py
clinic/
  models.py, views.py, forms.py, urls.py, admin.py, decorators.py, context_processors.py, tests.py
  services/
    gemini_service.py, ollama_service.py, ai_router.py, appointment_service.py, intent_parser.py
  management/commands/seed_demo.py
  templates/clinic/*.html, templates/registration/login.html
  static/clinic/css/styles.css, static/clinic/js/main.js
.env.example, .gitignore, requirements.txt, PLAN.md, README.md, manage.py
```
