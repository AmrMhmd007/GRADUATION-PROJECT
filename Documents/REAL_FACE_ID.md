# Real Face ID: phone enrollment and Raspberry Pi door recognition

Branch `feature/real-face-id`. Extends the existing Face ID implementation; no schema change, no new auth.

## Model
`dlib-resnet-v1-128d`: dlib HOG face detector, 5-point landmark alignment, dlib ResNet v1 embedding (128 floats, L2-normalised), from the PyPI packages `dlib-bin` + `face-recognition-models` (prebuilt wheels for macOS Apple Silicon, Linux x86_64 and Raspberry Pi OS aarch64; no compiler, no model download at runtime).
Chosen over InsightFace/ArcFace because it needs no separate model download, runs on a Pi 4 on CPU, has one pure-Python code path, and its weights ship inside a PyPI wheel. Trade-off: lower accuracy than modern ArcFace-class models, hence the conservative threshold below. To change model later, add a new `MODEL_VERSION`; templates of other models are never compared.
**Enrollment (backend) and door recognition (Pi) use the same file**: `face_node/aiu_face_core.py` is byte-identical to `backend/app/services/aiu_face_core.py` (test `test_face_core_sync.py`; sync with `python face_node/sync_core.py`).

## Matching
Cosine similarity on unit vectors, model-specific: `FACE_DLIB_MATCH_THRESHOLD=0.92` (just stricter than dlib's published 0.6 cut-off = cosine 0.91; impostors are ~0.85-0.90; it was 0.94, which rejected the same person under different lighting), `FACE_DLIB_AMBIGUITY_MARGIN=0.02` (best vs next-best different person). Existing `FACE_MATCH_THRESHOLD`/`FACE_AMBIGUITY_MARGIN` still govern legacy/simulated templates. **These defaults are unvalidated on campus data.** Measure with `python -m scripts.face_calibrate <dir>` (from `backend/`) using real captures of several people, then set the env vars.

## Enrollment workflow (phone or desktop browser)
1. Dashboard > Face ID card > **Set Up Face ID** (enabled when `/api/face/capabilities` reports `real_enrollment_available`).
2. Consent screen (versioned `FACE_CONSENT_VERSION`; must be accepted).
3. `getUserMedia` front camera, live preview with oval guide, **Take photo**, preview, **Retake / Use this photo**.
4. `POST /api/face/me/enroll-image` (multipart `file`, `consent`, `consent_version`, JWT session). User = session user only; any `user_id` field is ignored.
5. Server: size cap (4 MB), magic-byte + full decode check (JPEG/PNG only, pixel cap), EXIF rotate, exactly one face (HOG score >= 0.8, second face >= 25% area rejected), quality = min(size, sharpness, brightness, contrast, pose) >= `FACE_MIN_QUALITY`, embedding (3 jitters averaged), `face_service.enroll(source="REAL", trusted_pipeline=True, liveness_attested=True)`: existing Fernet encryption, revoke-and-supersede on re-enrollment, audit rows `face_enroll`/`face_consent`.
6. The image exists only in memory and is discarded; response is status metadata only. Per-user limit 10 attempts/hour.
Existing checks kept: `POST /api/face/me/enroll` still creates SIMULATED only; `face_service.enroll(REAL)` still raises without `trusted_pipeline`.

## Door recognition workflow
Pi (`face_node/face_door_node.py`): sync templates, detect face -> 4 s blink liveness -> pick best frame -> embedding on the Pi -> `POST /api/face/node/verify` with `X-Node-Key` (embedding, quality, liveness_passed, model_version, door_code; **no image/video**) -> backend identifies the user from the embedding alone, checks status, liveness, threshold/ambiguity, door assignment, schedule, overrides -> GRANT/DENY/UNAVAILABLE. Pi unlocks only on an exact GRANT with an event id, then `POST /api/face/node/ack` with whether the relay was actually driven. Timeout/network/bad reply/camera failure/low quality/multiple faces/anything else = door stays locked.
Liveness honesty: blink detection stops a printed photo or still screen, **not** a video replay or 3-D mask. Enrollment liveness is not verifiable from one still image; it is recorded as "not checked" (not faked as passed).

## Template sync to the Pi (hybrid recognition)
`GET /api/face/node/templates` (node key) returns the REAL, ENROLLED, current-model templates of ACTIVE users (`user_id`, `name`, embedding) plus the thresholds, with an `etag`; the Pi polls every `AIU_SYNC_SECONDS` (60) with `known_etag` and gets `{unchanged:true}` when nothing changed. The Pi caches them encrypted (Fernet key derived from the node key, file mode 0600, atomic writes; enable full-disk encryption on the Pi too), matches the live face locally and sends `claimed_user_id` **together with the embedding**. The claim is a hint: the backend still identifies the face itself and answers DENY ("Identity claimed by the door node does not match the face") if its own match differs, and always DENIES when there is no matching face. A claim without an embedding yields UNAVAILABLE, never a grant. So a stale cache, a poisoned cache, or a stolen node key cannot open a door as someone else. A person enrolled a moment ago who is not cached yet is still recognised: the Pi sends the embedding without a claim and the backend decides. Revocations take effect at the next verify (the backend never trusts the cache).
Why the embedding is still sent: it is 128 numbers (about 1 KB, no image), adds no noticeable delay, and is what lets the backend refuse a forged "I am Dr. X".

## Profiles on the Pi (automatic) and the enrollment photo
Every active Doctor/TA account gets an automatic **profile code** from role + id (`TA-00007`, `DR-00012`; no schema change; shown on the Face ID card). The sync reply carries a `profiles` list, so the Pi creates `profiles/TA-00007/profile.json` **as soon as the account exists** (before enrollment) and removes the folder when the account is deactivated/removed. After enrollment the folder also gets `photo.enc`: the ONE enrollment photo (downscaled to 480 px, metadata-free JPEG), Fernet-encrypted on the Pi and on the backend (`FACE_PROFILE_DIR`, default `backend/data/face_profiles`, not the public `/media` folder, mode 0600). It is replaced on re-enrollment and **deleted on revoke/disable** (also on the Pi at the next sync). It is opt-in (`FACE_STORE_ENROLLMENT_PHOTO=true`, set by `start_face.sh`), and the consent text (version `2026-11-v2`, shown only when enabled) says so. Door attempts never capture, send or store images.

## Configuration
Backend (`.env`): `FACE_EMBEDDING_PROVIDER=dlib`, `FACE_NODE_API_KEY=<generated>`, `FACE_ALLOW_SIMULATED_AT_DOOR=false` (recommended once real enrollment is used), `FACE_STORE_ENROLLMENT_PHOTO`, `FACE_PROFILE_DIR`, optional `FACE_ENROLL_MAX_IMAGE_BYTES`, `FACE_ENROLL_MAX_ATTEMPTS_PER_HOUR`, `FACE_ENROLL_JITTERS`, `FACE_CONSENT_VERSION`, `FACE_DLIB_*`, `FACE_MIN_QUALITY`, `FACE_REQUIRE_LIVENESS=true`.
Dependencies: `pip install -r requirements-face.txt` (backend), `pip install -r face_node/requirements.txt` (Pi). Migrations: none.

## Run it (Mac): one command
```
cd "$HOME/Desktop/TOP PR/GRADUATION PROJECT" && ./start_face.sh
```
Starts backend (port 8000, `FACE_EMBEDDING_PROVIDER=dlib`) and dashboard (5173), installs missing packages on first run, uses https automatically when `mkcert` is installed (`brew install mkcert && mkcert -install`, once), prints the phone and Pi addresses, Ctrl+C stops both. Manual commands:
```
cd "Source Code/backend" && source venv/bin/activate
pip install -r requirements-face.txt
# .env: FACE_EMBEDDING_PROVIDER=dlib  (and FACE_NODE_API_KEY already set)
uvicorn app.main:app --host 0.0.0.0 --port 8000
cd ../dashboard && npm run dev -- --host      # http only works on this Mac (localhost)
```
**Phone camera needs HTTPS** (browsers block `getUserMedia` on plain `http://<ip>`). With mkcert:
```
brew install mkcert && mkcert -install
mkdir -p ~/aiu-certs && cd ~/aiu-certs && mkcert -cert-file lan.pem -key-file lan-key.pem 172.20.10.4 localhost
# trust the CA on the phone: send "$(mkcert -CAROOT)/rootCA.pem" to the phone, install the profile, then enable full trust
# (iPhone: Settings > General > About > Certificate Trust Settings)
cd "Source Code/backend" && uvicorn app.main:app --host 0.0.0.0 --port 8000 --ssl-keyfile ~/aiu-certs/lan-key.pem --ssl-certfile ~/aiu-certs/lan.pem
cd "Source Code/dashboard" && VITE_API_BASE_URL=https://172.20.10.4:8000 VITE_DEV_HTTPS_CERT=$HOME/aiu-certs/lan.pem VITE_DEV_HTTPS_KEY=$HOME/aiu-certs/lan-key.pem npm run dev -- --host
```
Open `https://172.20.10.4:5173` on the phone. The Pi must also trust that CA when the backend is https: copy `rootCA.pem` to the Pi and set `REQUESTS_CA_BUNDLE=/etc/aiu-face-node/rootCA.pem`.

## Install the Pi node: one step
```
# on the Mac (Pi reachable at 172.20.10.2, SSH enabled):
scp -r "Source Code/face_node" pi@172.20.10.2:~/
# on the Pi:
cd ~/face_node && sudo ./install.sh
```
It asks for the backend address, door code, camera (Pi Camera = `picamera2`), lock mode (`dryrun` is the safe default) and the node key (hidden input), installs everything, checks the backend and key, and starts the service. The Pi then pulls the profile list every 15 s: a folder `TA-00007/` appears for each new Doctor/TA account, and `photo.enc` + the face template appear after Face ID setup (check with `sudo ls -R /var/lib/aiu-face-node/profiles`, log with `sudo journalctl -u aiu-face-node -f`).

## Run the Pi node manually (alternative)
```
sudo mkdir -p /opt/aiu-face-node /etc/aiu-face-node && sudo useradd -r -m aiu 2>/dev/null; sudo usermod -aG video,gpio aiu
# copy Source Code/face_node/* to /opt/aiu-face-node (scp)
cd /opt/aiu-face-node && python3 -m venv venv --system-site-packages && ./venv/bin/pip install -r requirements.txt
sudo apt install -y python3-picamera2        # Pi camera module only
# key: type it in, do not paste into shell history
sudo sh -c 'umask 077; cat > /etc/aiu-face-node/node.key'      # paste key, Ctrl+D
sudo cp node.env.example /etc/aiu-face-node/node.env && sudo nano /etc/aiu-face-node/node.env   # URL, door code, camera
sudo chown -R aiu /etc/aiu-face-node && sudo chmod 600 /etc/aiu-face-node/node.key
# dry run in the foreground first (lock driver = dryrun: nothing is driven)
sudo -u aiu env $(grep -v '^#' /etc/aiu-face-node/node.env | xargs) ./venv/bin/python face_door_node.py
# production: set AIU_LOCK_DRIVER=gpio, then
sudo cp aiu-face-node.service /etc/systemd/system/ && sudo systemctl enable --now aiu-face-node
```

## Test it
1. Enrollment: log in on the phone (https), Face ID card, Set Up Face ID, accept, capture, upload; card shows ENROLLED/REAL. Admin > Face ID tab lists status only.
2. Door: the user must be assigned to the door (Doors > assignments) and within schedule. Stand in front of the Pi camera, blink once. Dashboard access log shows a `face` event; `dryrun` logs "door would unlock". Try a different person, a photo of the person, no blink: all must DENY; unplug the camera: `camera_error` -> UNAVAILABLE, door stays locked.
3. Automated: `cd backend && pytest tests` (face tests need `requirements-face.txt` + `scikit-image`); `cd face_node && pytest tests`; `cd dashboard && npm test`.

## Known limits
Enrollment liveness not verified; blink liveness is weak; thresholds uncalibrated; dlib accuracy below ArcFace-class models (more false rejects on masks, glasses, side lighting); shared single node key (SEC-05); HTTP on a LAN exposes the key and embeddings to sniffing (use https); rate limit and capture-session state are per-process; hardware (Pi camera, relay, phone camera, mkcert phone trust) is **not verified by automated tests**.

## Weekly timetable -> door access (admin)

Admin dashboard -> Academic -> Doctor/TA profile -> **Weekly Timetable -> Door Access**: add every slot (day, room/door, from-to, optional course) and press *Save timetable*. One save replaces the whole timetable atomically and creates one recurring `AccessWindow` per slot (tagged `reason="Timetable"`), so the doctor can open each room only during its time. A weekly timeline shows all slots; overlaps are flagged. Manual/temporary windows are never touched. No permanent door assignment is created.

- API: `GET/PUT /api/staff/{user_id}/timetable` (admin + college scope, staff only, audited as `timetable_update`, max 80 rows, all rows validated before anything is written).
- **Time zone:** weekly (recurring) windows are interpreted in `CAMPUS_TIMEZONE` (default `Africa/Cairo`, DST-aware; `tzdata` in requirements). One-off windows and `valid_from/valid_until` stay UTC instants. NOTE: recurring windows created before this change were read as UTC; review them (Cairo is UTC+2/+3).
- The door authorization check is unchanged (the backend stays the authority at the door).

## Door Monitor (admin live view of a door node)

Admin -> Doors -> a door card -> **Live camera**. Shows the door node's online status, its events (face detected, attempt, granted/denied, camera error) and, on demand, the live camera.

- The Pi sends camera frames **only while an admin watches** (the open dialog renews the watch every 10 s; it expires 30 s after the last renewal; closing the dialog stops it). **Auto** mode (default on in the dialog) opens the camera as soon as the Pi reports a detected face.
- Frames are kept in backend memory only (newest one per door, discarded after 6 s), served only to unrestricted admins, never written to disk or database. Starting a watch is audited (`live_view_start`).
- Kill switches: `DOOR_LIVE_VIEW_ENABLED=false` on the backend, or `AIU_LIVE_VIEW=off` in `/etc/aiu-face-node/node.env` on the Pi (then only status events are sent).
- Node endpoints (X-Node-Key): `POST /api/face/node/monitor`, `POST /api/face/node/monitor/frame`. Admin: `GET /api/monitor/doors/{id}`, `POST .../watch`, `POST .../stop`, `GET .../frame`.

## Housekeeping
- Deleting a door now also removes its history (access events/windows/readings) and its room (zone) in Campus Intelligence. For rooms left over from earlier deletions: `python scripts/remove_zones.py` (list) and `python scripts/remove_zones.py 1 2 3` (remove).
- Doctors/TAs now see the rooms and today's classes from their weekly timetable on their own dashboard.

## Self-service timetable (Doctor/TA -> admin approval)
A Doctor/TA opens their dashboard -> **My timetable & room access**, adds slots (day, room, from-to, course) and presses *Send for approval*. Admins see **Timetable requests** at the top of Academic Administration and *Approve & give access* (the timetable becomes recurring access windows, audited) or *Reject* with a note. One pending request per person (a new one replaces it); nothing opens a door until approved. API: `GET /api/timetable-requests/mine`, `POST /api/timetable-requests`, `DELETE /api/timetable-requests/{id}`; admin: `GET /api/timetable-requests`, `POST .../{id}/approve|reject`.

## Door camera is always on; requests go to the admin
The Pi watches the door all the time. A face at the door is verified by the backend:
- **Allowed now** (timetable slot / window / permanent assignment): the door opens.
- **Known person, not allowed now** (e.g. before their slot): the attempt is denied and logged **and becomes a request** for the admin (`access_requested` alert with the person's name). The admin's live camera feed opens by itself (frames only for a minute, in memory).
- **Unknown face**: an `unknown_face_request` alert (at most one per minute per door), same camera feed.
The alert banner then offers **Live camera / Let in / Reject** (admin only). *Let in* makes the node unlock **once** for its normal unlock time; it needs a pending request, expires after 60 s, and is audited (`remote_entry_approved` / `remote_entry_rejected`). Liveness/quality failures are not requests. The schedule (`GET /api/face/node/schedule`) is now informational only (the node reports "slot active/not active" to the monitor; it never switches the camera off).

## Door tolerance (less strict capture checks)
At the door the capture gates are looser than at enrollment: quality >= 0.35 (backend `FACE_DOOR_MIN_QUALITY`; node `AIU_MIN_QUALITY=0.4`), face width >= 70 px, 2 consecutive detections to start an attempt, easier blink test (5 s window). The identity match threshold was lowered from 0.94 to 0.92 (`FACE_DLIB_MATCH_THRESHOLD`); going lower than ~0.91 starts accepting look-alikes. A failed liveness check is now logged against the person it looked like, and every access event stores its match score for calibration (`scripts/face_calibrate.py`). Nodes pick the new threshold up on their next template sync (15 s).

## Camera colour order and liveness requests
Picamera2's "RGB888" frames are BGR in memory; `camera.bgr_to_rgb` fixes that (otherwise faces look blue in the live view and recognition is degraded). A known person whose blink check fails is still denied, but the admin gets a request with the live camera (`Let in` / `Reject`); unknown faces failing liveness create no request.
