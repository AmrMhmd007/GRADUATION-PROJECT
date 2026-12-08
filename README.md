# AIU Smart Campus — Cyber-Physical Campus Management System

Graduation project, **Alamein International University (AIU)**. A smart-campus platform: secure door access with **Face ID**, a **student portal**, timetable-driven access and attendance, room occupancy counting, smart-building automation and energy monitoring. Stack: React dashboard, FastAPI backend, Raspberry Pi face-door node, ESP32 door nodes / RS-485 gateway and MQTT.

![FastAPI](https://img.shields.io/badge/backend-FastAPI-009688?logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/frontend-React%20%2B%20Vite-61DAFB?logo=react&logoColor=black)
![MQTT](https://img.shields.io/badge/messaging-MQTT-660066?logo=mqtt&logoColor=white)
![ESP32](https://img.shields.io/badge/firmware-ESP32-E7352C?logo=espressif&logoColor=white)

[![CI](https://github.com/AmrMhmd007/GRADUATION-PROJECT/actions/workflows/ci.yml/badge.svg)](https://github.com/AmrMhmd007/GRADUATION-PROJECT/actions/workflows/ci.yml)

> **Honest status:** the backend and dashboard are tested software. Real Face ID enrolment (phone camera) and Pi recognition code exist, but the **relay/lock on real hardware was not demonstrated** (the Pi lock runs in `dryrun`). ESP32 firmware and the RS-485 gateway are prototypes verified only in simulation. Occupancy and energy data in demos are **simulated and labelled**. The new UI has been checked by lint, build and server-side rendering, **not in a full browser/phone audit**. See [Known limitations](#known-limitations).

## Contents
[Capabilities](#verified-platform-capabilities) · [Architecture](#architecture) · [Tech stack](#technology-stack) · [Structure](#repository-structure) · [Install & run](#installation-and-startup) · [Configuration](#configuration) · [Daily workflows](#daily-workflows) · [Database](#database) · [Testing](#testing) · [API](#api-documentation) · [Hardware & MQTT](#hardware-integration-and-mqtt) · [Security](#security-and-privacy) · [Troubleshooting](#troubleshooting) · [Limitations](#known-limitations) · [Docs](#documentation-index)

## Verified platform capabilities

"Tested" = covered by backend automated tests that were run. In a clean environment (like CI) the suite collects **953 tests**; on 2026-12-08 about 835 of them were re-run in chunks with **0 failures** (a handful of optional Face ID tests skip when `dlib` is not installed); the last 9 test files could not be re-run in that session because the sandbox shell hung, so treat the full-suite count as **not re-confirmed this round** and see the CI badge. Evidence per feature: [`Documents/FEATURE_MATRIX.md`](./Documents/FEATURE_MATRIX.md) (written 2026-11-15, **predates the academic features below**).

- **Access & authorization:** scheduled/temporary access windows, WHO/WHEN checks, persisted access events with investigation detail, emergency overrides, anomaly indicators. *(tested)*
- **Accounts & RBAC:** admin / doctor / TA (instructor) / student roles with organizational scope, forced password change, lockout, audit log. *(tested)*
- **Administrators (new):** dedicated tab to add/delete admins, one unique e-mail per admin (case-insensitive), deletion needs the acting admin's e-mail + password, Excel export of the list (**no passwords**: they are stored hashed). *(tested)*
- **Timetable PDF import (new):** upload the university timetable PDF; the parser reads rooms, buildings, floors, courses per department and year, and lecturers' **Arabic names decoded from the PDF's embedded font** with English transliteration; duplicate-name merge, then creates courses, classes, door access windows and staff accounts (Dr. / Prof. = doctor, TA / Asst. TA = instructor). *(tested on the sample PDF; names should be skimmed in the preview)*
- **Accounts by activation code (new):** staff and students are created or imported with `@aiu.is` e-mails; each person activates with a one-time code and chooses their own password; admins can (re)issue codes from the Inbox. Destructive bulk actions (delete all doctors/TAs, clear semester data, remove a timetable) re-ask for the admin's password. *(tested)*
- **Student portal (new):** four ordered steps — Face ID, register for own-department courses, weekly timetable, own attendance. Students never open doors. *(tested backend; UI rendered and built)*
- **Doctor "Today" screen and weekly grid (new)**, **admin Inbox** (registration requests, students waiting at a door, password resets, non-activated accounts), **setup checklist and live overview numbers**, first-login onboarding. *(tested backend)*
- **Attendance (new):** the door is held open for a lecture by the lecturer; attendance is recorded per student for approved courses; Excel attendance report per lecture. *(tested)*
- **Real Face ID:** phone/laptop enrolment with consent, quality checks and encrypted templates; Pi door node recognition with blink liveness and template sync. Model, thresholds and limits: [`Documents/REAL_FACE_ID.md`](./Documents/REAL_FACE_ID.md). *(backend tested; Pi hardware not demonstrated)*
- **Smart Building, occupancy, energy:** buildings, rooms, zones, sensors, automation engine with decision log, anonymous people counts, simulated energy data and forecasting. *(tested; data simulated)*
- **Device trust (software only):** per-device identity registry, HMAC-signed MQTT messages in **warn-only** mode. *(not tested against a live broker)*
- **Operations extras (new):** system-health screen and password-protected database backup (SQLite); activation codes with expiry, "told?" tracking, department filters and printable cards; live "in the room now" list for lecturers with audited manual attendance corrections and a whole-course Excel report; student profile page and bulk activate/deactivate; rejection reasons shown to students; CSV export on the main tables; session-expiry warning with one-click extension; keyboard shortcuts and in-app help (`?`). *(backend tested; screens rendered and built, not browser-audited)*
- **Dashboard UX:** English/Arabic switch with RTL on the main screens, sortable/searchable tables, toasts, PWA install (production build over https), mobile bottom navigation, command palette (Ctrl/Cmd+K), readable activity log.

## Architecture

Full document with maturity labels: [`Documents/ARCHITECTURE.md`](./Documents/ARCHITECTURE.md). Documentation index: [`Documents/README.md`](./Documents/README.md).

```mermaid
flowchart LR
  PHONE["Phone / laptop browser<br/>React dashboard + student portal (PWA)"] -- "REST + JWT (same origin via Vite proxy in dev)" --> BE
  PI["Raspberry Pi face-door node<br/>camera, liveness, local template cache, relay"] -- "HTTPS + X-Node-Key<br/>(embedding only, no images)" --> BE
  ESP["ESP32 door node (prototype)"] -- "RS-485 / Wi-Fi" --> GW["Gateway (prototype)"]
  GW -- "site/{code}/..." --> MQ[("MQTT broker")]
  MQ <--> BE["FastAPI backend<br/>35 routers, 42 services"]
  BE --- DB[("SQLite default<br/>PostgreSQL via DATABASE_URL")]
  PDF["Timetable PDF / Excel imports"] --> BE
```

Request flow for a student at a door: Pi captures a face → blink liveness → 128-number embedding → backend identifies the person itself, checks status, door assignment, timetable window and overrides → GRANT/DENY → Pi unlocks only on an exact GRANT and reports back whether the relay moved. Any failure keeps the door locked.

## Technology stack

| Layer | Technology |
|---|---|
| Backend | Python 3.10+, FastAPI, SQLAlchemy 2, Pydantic 2, python-jose (JWT), bcrypt, paho-mqtt, openpyxl, Alembic, pdfplumber + pypdf + fonttools (timetable PDF and Arabic font decoding) |
| Database | SQLite by default; PostgreSQL via `DATABASE_URL` (CI job exists) |
| Dashboard | React 19, Vite 8, Leaflet (campus map), oxlint; PWA manifest + service worker; own i18n (EN/AR) |
| Face ID | dlib ResNet embeddings (`dlib-bin`, `face-recognition-models`), numpy, Pillow (optional: `requirements-face.txt`) |
| Pi node | Python (`Source Code/face_node`), camera, blink liveness, encrypted template cache |
| Firmware / gateway | ESP32 PlatformIO C++ (`door_node_firmware`); Python pyserial + PyYAML + paho-mqtt (`gateway`) |
| Messaging | MQTT (mosquitto) |
| CI | GitHub Actions: backend (SQLite), backend-postgres, dashboard lint+build, gateway syntax check |

## Repository structure

```
GRADUATION PROJECT/
├─ README.md
├─ start.sh, start_lan.sh, start_face.sh   hardware set-up scripts (mosquitto + backend)
├─ Source Code/
│  ├─ setup.sh, start.sh    one-time install / one-command start (backend + dashboard + tunnel)
│  ├─ face_node/            Raspberry Pi face-door node (Python)
│  ├─ backend/              FastAPI app, tests, scripts, migrations
│  ├─ dashboard/            React + Vite admin dashboard
│  ├─ door_node_firmware/   ESP32 firmware (PlatformIO)
│  ├─ gateway/              RS-485 to MQTT gateway (phase-6 source)
│  └─ Archive (phase snapshots)/   original zipped snapshots (kept)
├─ Documents/               SETUP, CONFIGURATION, ARCHITECTURE, design docs
├─ Reports and Audits/      phase 9-11 reports + 2026-10-09 audit
├─ Hardware/                bill of materials, integration, readiness
├─ Energy Impact Study/     energy model, report, presentation, charts
└─ Trailer and Media/       film scripts, reports, tooling (no media)
```

## Installation and startup

Full manual guide (MQTT, gateway, firmware, Pi, security checklist): [`Documents/SETUP.md`](./Documents/SETUP.md). Needs **Python 3.10+** and **Node 18+** (macOS: `brew install python node cloudflared`).

```bash
git clone https://github.com/AmrMhmd007/GRADUATION-PROJECT.git
cd "GRADUATION-PROJECT/Source Code"
./setup.sh      # once: creates backend/.venv, installs Python and npm packages
./start.sh      # every time: backend :8000 + dashboard :5173 (+ Cloudflare https tunnel if installed)
```

`start.sh` frees ports 8000/5173 from an old run, then prints the laptop URL (`http://localhost:5173`), the phone URL on the same Wi-Fi, and — if `cloudflared` is installed — an `https://….trycloudflare.com` URL for the **phone camera / Face ID** (browsers only allow the camera on https). `Ctrl+C` stops everything. Use `./start.sh --no-tunnel` to skip the tunnel. In development the dashboard calls the API through its own origin (`VITE_USE_PROXY=1`), so phones only need one port.

First start creates an empty SQLite database. To get sample logins and doors for a demo, run once from `Source Code/backend` with the venv active: `python -m scripts.seed_db` (prints the sample accounts). Interactive API docs: `http://localhost:8000/docs`.

Manual alternative (two terminals): backend `cd "Source Code/backend" && source .venv/bin/activate && uvicorn app.main:app --reload --port 8000`; dashboard `cd "Source Code/dashboard" && npm run dev`. The older root scripts `start.sh` / `start_lan.sh` / `start_face.sh` (MQTT + backend) remain for the hardware set-up.

## Configuration

Copy `Source Code/backend/.env.example` to `.env` (git-ignored). Every variable with its default is listed in [`Documents/CONFIGURATION.md`](./Documents/CONFIGURATION.md). Key variables: `DATABASE_URL`, `JWT_SECRET`, `JWT_EXPIRE_MINUTES`, `MQTT_BROKER_HOST/PORT/USE_TLS/USERNAME/PASSWORD`, `DISABLE_MQTT`, `ALLOWED_ORIGINS` (CORS; `*` is for local development only), `CREDENTIAL_ENCRYPTION_KEY` and `CREDENTIAL_INDEX_KEY` (must be persisted; an invalid encryption key stops start-up), `MQTT_AUTH_MODE` (`warn` by default), `FACE_NODE_API_KEY`, `FACE_EMBEDDING_PROVIDER`. The backend logs a warning at start-up for insecure defaults (never printing secret values). Firmware secrets live in `door_node_firmware/include/secrets.h` (git-ignored; template: `secrets_example.h`). The dashboard needs `VITE_API_BASE_URL` only for a non-default backend host.

Dashboard variables (`Source Code/dashboard/.env`): `VITE_USE_PROXY=1` (default in dev: same-origin API through the Vite proxy; needed for https/tunnel), `VITE_API_BASE_URL` (only for a backend on a different host), optional map-tile variables. Local HTTPS certificates (`*.pem`) are git-ignored; never commit them.

## Daily workflows

1. **Admin sign-in** → *Administrators* tab to add other admins (each with a different e-mail); *Academic Administration* to set colleges/departments.
2. **Import the timetable PDF** → review rooms, buildings and lecturer names (merge duplicates) → apply. Courses, classes, door windows and doctor/TA accounts are created.
3. **Invite people:** *Inbox → Accounts not activated yet → Generate codes*, copy the invitation messages. Each person opens the app → *First time here? Activate your account* → e-mail + code → own password.
4. **Students** follow the portal steps (Face ID on a phone over https, request courses); admins approve requests in the Inbox.
5. **Clean-ups** (delete all doctors/TAs, clear semester data, remove an imported timetable) ask for your e-mail and password again.

## Database

SQLAlchemy models create their missing tables at start-up (`Base.metadata.create_all`). Schema management uses **Alembic** with a conservative baseline (`python3 -m alembic upgrade head`, read-only `python3 schema_check.py`, run from `Source Code/backend`); it only creates missing tables and cannot be downgraded. Databases created by older versions may also need the idempotent SQLite-only `migrate_*.py` scripts for missing columns. Back up the database before migrating. PostgreSQL is supported through `DATABASE_URL` but has **never been executed**; its CI job exists and has not run. Details: [`Documents/DATABASE_MIGRATIONS.md`](./Documents/DATABASE_MIGRATIONS.md). `.db` files are git-ignored.

## Testing

```bash
cd "Source Code/backend" && source .venv/bin/activate
DISABLE_MQTT=true pytest -q          # ~15 min serial: the suite shares one SQLite file
cd ../dashboard && npm run lint && npm run build && npm test
```

Optional Face ID tests need `pip install -r requirements-face.txt` (they skip otherwise). Dashboard: lint 0 errors, build OK, unit tests passing (2026-12-08). Not run: PostgreSQL locally, a live MQTT broker, firmware compilation, any hardware. CI runs the backend on SQLite and PostgreSQL, the dashboard lint/build and a gateway syntax check. Details: [`Documents/TESTING_AND_VERIFICATION.md`](./Documents/TESTING_AND_VERIFICATION.md).

## API documentation

With the backend running: interactive docs at `http://localhost:8000/docs` (Swagger UI) and `/redoc`. Routers live in `Source Code/backend/app/routers/`.

## Hardware integration and MQTT

Details: [`Hardware/HARDWARE_INTEGRATION.md`](./Hardware/HARDWARE_INTEGRATION.md), [`Hardware/HARDWARE_BOM.md`](./Hardware/HARDWARE_BOM.md), [`Hardware/HARDWARE_READINESS_CHECKLIST.md`](./Hardware/HARDWARE_READINESS_CHECKLIST.md).

| Topic | Direction | Payload |
|---|---|---|
| `site/{code}/status` | node → backend | `"online"` / `"offline"` |
| `site/{code}/event`, `site/{code}/alert` | node → backend | JSON access event / alert |
| `site/{code}/cmd` | backend → node | `{"cmd": "lock"\|"unlock"}` |
| `site/{code}/ac\|light\|plug/…` | both | room devices |
| `site/{code}/occupancy/status` | node → backend | `{"occupied": bool}` |
| `university/{uid}/building/{bid}/zone/{zid}/…` | both | sensor telemetry / device commands |
| `…/face/verify`, `…/face/ack` | node ⇄ backend | face verification handshake |

Verified in simulation (no hardware): `Source Code/gateway/tests/run_e2e_simulation.sh` runs backend + a pure-Python MQTT broker + the gateway + a virtual RS-485 serial pair + fake nodes and checks status relay, an unlock command reaching the node, and the node's event landing in the backend (passed on 2026-10-09). The ESP32 firmware itself was not part of that run.

## Simulation mode

Occupancy rows carry a source (`REAL` or `SIMULATED`) and the UI labels simulated data. Energy current readings are simulated (no current sensors installed). Demo databases and recordings are kept out of git.

## Energy monitoring

Runtime: energy readings, waste leads and HVAC modelling in the backend (simulated inputs). Offline analysis: [`Energy Impact Study/`](./Energy%20Impact%20Study/) (model, report, presentation).

## Security and privacy

JWT authentication, bcrypt hashing, RBAC with scope enforcement, login lockout, encrypted credential storage, audit logging; secrets are read from the environment and `.env`/`secrets.h`/databases are git-ignored. Occupancy is anonymous counting; face templates are encrypted and never shown; the face embedding provider defaults to `none`. **Current limits** (full register: [`Documents/SECURITY_LIMITATIONS.md`](./Documents/SECURITY_LIMITATIONS.md)): MQTT device authentication is warn-only; the broker uses shared credentials; backend commands are unsigned; the encryption key cannot be rotated; Face ID has no real enrolment or liveness, and any legacy `REAL` Face ID credentials need a manual review. **Before any shared deployment:** set a strong `JWT_SECRET`, persist the encryption keys, restrict `ALLOWED_ORIGINS`, enable MQTT authentication/TLS, and use HTTPS. This repository has not had an external penetration test.

## Troubleshooting

- *Backend runs but MQTT errors repeat* — start mosquitto or set `DISABLE_MQTT=true`.
- *Phone says “cannot reach the server”* — open the dashboard URL printed by `./start.sh` (not `localhost`), on the same Wi-Fi; for the camera use the `trycloudflare.com` https URL. Dev mode calls the API through the dashboard origin (`VITE_USE_PROXY=1`).
- *Dashboard cannot reach the API* — check the backend is on port 8000 and `ALLOWED_ORIGINS` includes the dashboard origin; set `VITE_API_BASE_URL` for a different host.
- *Student portal blank after an update* — hard-refresh (the service worker only runs in production builds).
- *Someone lost their activation code* — Inbox → Accounts not activated yet → New activation code (the old code stops working).
- *Encrypted credentials unreadable after restart* — `CREDENTIAL_ENCRYPTION_KEY` was not persisted.
- *Port 8000 busy* — `start.sh` frees it only if it is a previous uvicorn backend; otherwise free the port or use uvicorn `--port`.

## Known limitations

1. Pi door node: code and tests exist, but the lock is in `dryrun` and no end-to-end relay test on real hardware was recorded. Blink liveness does not stop a video replay or 3-D mask.
2. Not implemented: two-factor sign-in, a list of signed-in devices, QR codes on activation cards, automatic reminders, e-mail/WhatsApp sending of codes.
3. Face matching thresholds are **unvalidated on campus data**; calibrate with `python -m scripts.face_calibrate`.
4. Firmware and gateway are prototypes (gateway verified only against simulated nodes; ESP32 firmware not compiled or run in the audits).
5. Timetable PDF parsing is tuned to the university's current PDF layout; Arabic names are decoded without OCR and must be skimmed in the preview. English spellings come from a dictionary and may need corrections.
6. Arabic/English covers login, onboarding, student portal, Today and Inbox; the rest of the admin dashboard is English only.
7. The UI has not had a full browser/phone audit in the latest round; the PWA only installs from a production build over https.
8. Admin passwords cannot be exported (hashed); encryption keys cannot be rotated; MQTT authentication is warn-only and the broker login is shared. `ALLOWED_ORIGINS` defaults to `*` (development only).
9. PostgreSQL is supported but was only ever run by the CI job; Alembic has a baseline only (column additions use start-up self-healing and legacy `migrate_*.py` scripts).
10. No undo for destructive deletes by design (they are guarded by password re-entry instead).
11. The AI engine, Copilot and Simulation Lab do not exist; the Digital Twin is a data skeleton. See [`Documents/ROADMAP.md`](./Documents/ROADMAP.md).

Full prioritised backlog: [`Reports and Audits/REPOSITORY_AUDIT_2026-10-09.md`](./Reports%20and%20Audits/REPOSITORY_AUDIT_2026-10-09.md).

## Documentation index

- **Start here:** [Documentation index](./Documents/README.md) · [Architecture](./Documents/ARCHITECTURE.md) · [Feature matrix](./Documents/FEATURE_MATRIX.md) · [Security limitations](./Documents/SECURITY_LIMITATIONS.md) · [Testing and verification](./Documents/TESTING_AND_VERIFICATION.md) · [Developer guide](./Documents/DEVELOPER_GUIDE.md) · [Roadmap](./Documents/ROADMAP.md) · [Device authentication](./Documents/DEVICE_AUTHENTICATION.md) · [Database migrations](./Documents/DATABASE_MIGRATIONS.md)
- [Manual setup guide](./Documents/SETUP.md) · [Configuration reference](./Documents/CONFIGURATION.md) · [System Design Document](./Documents/System_Design_Document.docx) · [Proposal](./Documents/Access_Control_System_Proposal_Revised.docx) · [Project timeline](./Documents/Access_Control_System_Project_Timeline.xlsx)
- [Security Review (phase 5)](./Documents/Phase5_Security_Review.pdf) · [Multi-node deployment guide](./Documents/Phase6_Multi_Node_Deployment_Guide.pdf) · [System test report (phase 7)](./Documents/Phase7_System_Test_Report.pdf) · [Wiring & bench test](./Documents/Phase2_Wiring_and_Bench_Test_Guide.docx) · [Study guide](./Documents/Study_Guide_Access_Control_Project.pdf)
- Import templates: `Documents/door_import_template.xlsx`, `Documents/staff_import_template.xlsx`

### Reports and audits (historical unless dated otherwise)
[Cyber-physical upgrade notes](./Reports%20and%20Audits/CYBER_PHYSICAL_UPGRADE.md) · [Phase 9 frontend/API audit](./Reports%20and%20Audits/PHASE_9_FRONTEND_API_AUDIT.md) · [Phase 10 final system audit](./Reports%20and%20Audits/PHASE_10_FINAL_SYSTEM_AUDIT.md) · [Phase 10.1 smoke-test checklist](./Reports%20and%20Audits/PHASE_10.1_MANUAL_SMOKE_TEST_CHECKLIST.md) · [Phase 11 hardening report](./Reports%20and%20Audits/PHASE_11_PRODUCTION_HARDENING_REPORT.md) · **[Repository audit 2026-10-09](./Reports%20and%20Audits/REPOSITORY_AUDIT_2026-10-09.md)**

## Graduation trailer

`Trailer and Media/AIU_SMART_CAMPUS_FINAL/` holds the production scripts, timeline, reports and tooling for the 115-second bilingual narrated film: Blender concept scenes (labelled), real screen recordings of this dashboard on an isolated demo database, and a supplied voice-over. The indoor attendance camera in the film is a **concept**. Videos, audio, renders, `.blend` files and demo databases are not stored in git. Older trailer material: `Trailer and Media/Earlier Versions/`.

## Archive

`Source Code/Archive (phase snapshots)/` keeps the original zipped phase snapshots (backend phase 7, dashboard phase 4, door-node firmware phase 6, gateway phase 6) unchanged; `Source Code/gateway/` is an extracted copy of the gateway snapshot.

## Author and credits

**Amr Mohamed** — [github.com/AmrMhmd007](https://github.com/AmrMhmd007), Alamein International University. 3D character assets in the film: Quaternius (CC0); see `Trailer and Media/AIU_SMART_CAMPUS_FINAL/assets/ASSET_LICENSES.md`.
