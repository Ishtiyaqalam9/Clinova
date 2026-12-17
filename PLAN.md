# Clinova MVP Plan

## 1. Architecture
- **Stack**: Django (server-rendered templates), SQLite, Bootstrap 5 CDN, vanilla JS, Pillow, python-dotenv.
- **Project**: `meditrack` (settings/urls/wsgi/asgi).
- **Main app**: `clinic` containing models, views, forms, urls, admin, services, templates, tests, management command.
- **AI services layer** (no AI logic in views):
  - `clinic/services/gemini_service.py` – Gemini calls via `google-genai` (structured JSON for booking, text/vision for report/briefing).
  - `clinic/services/ollama_service.py` – Ollama local HTTP API calls.
  - `clinic/services/ai_router.py` – provider selection (UI toggle + `AI_PROVIDER` env), graceful fallbacks, structured result objects.
  - `clinic/services/appointment_service.py` – safe serial assignment + booking creation (transactional).
- **Auth/Roles**: Django auth + groups `Doctor`, `Receptionist`. Staff pages protected by login + role checks. Patient assistant uses session-based verification (patient_id + last 4 phone digits) without Django login.
- **Media**: Uploaded reports stored under `media/reports/`; served via protected view (login-required) rather than public static listing.
- **Config**: `.env` loaded via python-dotenv in settings; secrets from env only.

## 2. Database Schema
### Patient
- `patient_id` (CharField, unique, indexed, e.g. `PT-1001`) – generated safely via DB transaction + retry on collision.
- `name`, `phone` (indexed), `date_of_birth` (nullable), `age` (nullable int), `gender`, `district`, `address` (optional), `blood_group` (optional),
- `chronic_conditions` (TextField), `allergies` (optional), `emergency_contact` (optional), `photo` (ImageField optional), `created_at`, `updated_at`.

### MedicalReport
- `patient` FK, `title`, `report_type` (choices), `report_file` (FileField), `notes` (optional),
- `ai_summary` (TextField blank), `ai_provider` (optional), `ai_analyzed_at` (nullable), `uploaded_at`, `uploaded_by` FK User.

### Prescription
- `patient` FK, `doctor` FK User, `symptoms`, `diagnosis_or_assessment`, `advice`, `follow_up_date` (nullable),
- `source_prescription` FK self (nullable, for clone lineage), `created_at`, `updated_at`.

### PrescriptionItem
- `prescription` FK (related_name=`items`), `medicine_name`, `dosage`, `timing`, `duration`, `instructions` (optional).

### Appointment
- `patient` FK, `appointment_date`, `serial_number` (PositiveInt), `issue_note`,
- `status` (Pending/Confirmed/Completed/Cancelled), `booking_source` (Staff/AI Assistant), `created_by` FK User nullable, `created_at`.
- **Constraint**: `UniqueConstraint(fields=['appointment_date','serial_number'])`.
- **Business rule**: prevent duplicate active (non-cancelled) appointment for same patient on same date (app-level validation).

## 3. URL Map
- `/` – Doctor/Staff dashboard (login required)
- `/login/`, `/logout/` – auth
- `/patients/new/` – register patient (Doctor/Receptionist)
- `/patients/<patient_id>/` – patient EHR (Doctor/Receptionist; Doctor sees full clinical actions)
- `/patients/<patient_id>/reports/upload/` – upload report
- `/reports/<pk>/download/` – protected report file download
- `/reports/<pk>/analyze/` – POST analyze report with AI
- `/patients/<patient_id>/prescriptions/new/` – create prescription (Doctor only)
- `/patients/<patient_id>/prescriptions/<pk>/clone/` – clone previous (Doctor only)
- `/prescriptions/<pk>/` – prescription detail/printable view
- `/appointments/` – appointment list/management
- `/appointments/book/` – book appointment (staff)
- `/appointments/<pk>/status/` – update status (POST)
- `/patients/<patient_id>/briefing/` – POST AI briefing (Doctor)
- `/assistant/` – patient safety assistant (public verification flow)
- `/assistant/verify/` – POST verify
- `/assistant/chat/` – POST chat message (AJAX/POST)
- `/assistant/confirm-booking/` – POST confirm AI-proposed booking
- `/assistant/reset/` – clear assistant session

## 4. Implementation Phases
1. **Foundation**: venv, deps, Django project/app, settings (.env, static/media, auth), models, migrations, admin, auth templates, base template, role decorators.
2. **Core workflows**: dashboard, patient registration/search, EHR, report upload + protected download.
3. **Prescriptions**: formset create/edit-like-new, clone previous, printable view.
4. **Appointments**: booking form, safe serial assignment service, list/status management.
5. **AI services**: gemini/ollama/router services, provider toggle, report analyzer, doctor briefing.
6. **Assistant**: verification flow, safety-aware chat, conversational booking with confirmation (no direct DB by AI).
7. **Polish & delivery**: seed_demo command, tests, UI polish, README, final verification.

## 5. Acceptance Checklist
- [ ] App starts without Django errors
- [ ] Migrations apply cleanly
- [ ] Tests pass
- [ ] `seed_demo` idempotent
- [ ] Patient search & EHR work
- [ ] Prescription create + clone (independent copy) work
- [ ] Appointment booking assigns unique serial safely
- [ ] Gemini features fail gracefully without key
- [ ] Ollama mode fails gracefully when offline
- [ ] No real secrets in tracked files
- [ ] README has reproducible setup/demo instructions
