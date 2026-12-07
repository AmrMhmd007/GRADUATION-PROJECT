"""Preview + apply for a parsed timetable (PDF or Excel).

preview(): reads the file, matches what it can (departments, rooms, courses, lecturers) and keeps the parsed rows
under a short-lived token. apply(): the admin confirms the mapping; courses, rooms, class slots and the lecturers'
door timetables are created. Re-importing the same file adds nothing twice."""
import datetime
import difflib
import re
import secrets
import threading
import time

from .. import models, security
from . import schedule_parser as sp

TAG = "Timetable"
_CACHE: dict = {}
_LOCK = threading.Lock()
TTL = 1800
_DEPT_HINTS = {"arc": "architect", "bio": "bio", "civ": "civil", "ele": "electr", "mec": "mech", "petro": "petrol",
               "fresh": "fresh|general|prep|basic", "chem": "chem", "com": "comput", "ece": "electr"}


def _norm(s):
    return re.sub(r"[^\w\s]|[ً-ٰ]", "", (s or "").replace("أ", "ا").replace("إ", "ا").replace("آ", "ا")
                  .replace("ة", "ه").replace("ى", "ي")).lower().strip()


def _stash(rows, errors, filename, admin_id):
    token = secrets.token_urlsafe(16)
    with _LOCK:
        for k in [k for k, v in _CACHE.items() if v["t"] < time.time() - TTL]:
            _CACHE.pop(k, None)
        _CACHE[token] = {"rows": rows, "errors": errors, "filename": filename, "admin": admin_id, "t": time.time()}
    return token


def _take(token, admin_id):
    with _LOCK:
        item = _CACHE.get(token)
    if not item or item["admin"] != admin_id or item["t"] < time.time() - TTL:
        raise ValueError("This preview expired. Upload the file again.")
    return item


def _door(db, label):
    return db.query(models.Door).filter((models.Door.code == label) | (models.Door.name == label)).first()


def _semester(term):
    return None if not term else ("Fall" if term % 2 else "Spring")


def preview(db, admin, rows, errors, filename):
    depts = [d for d in db.query(models.Department).all()
             if _dept_ok(db, admin, d)]
    programs = {}
    for r in rows:
        programs.setdefault(r["program"], 0)
        programs[r["program"]] += 1

    def suggest(prog):
        key = _DEPT_HINTS.get(prog.lower(), prog.lower())
        for d in depts:
            if (d.code or "").lower() == prog.lower() or re.search(key, d.name.lower()):
                return d.department_id
        return None

    rooms = {}
    for r in rows:
        for room in r["rooms"]:
            rooms.setdefault(room, 0)
            rooms[room] += 1
    existing_codes = {c.code for c in db.query(models.Course.code).all()} if False else {
        c[0] for c in db.query(models.Course.code).all()}
    courses = {}
    for r in rows:
        courses.setdefault(r["course_code"], {"code": r["course_code"], "name": r["course_name"], "count": 0,
                                              "exists": r["course_code"] in existing_codes})
        courses[r["course_code"]]["count"] += 1
    staff = db.query(models.User).filter(models.User.role.in_(("doctor", "instructor"))).all()
    labels = {}
    for r in rows:
        for lb in r["instructors"]:
            labels[lb] = labels.get(lb, 0) + 1
    instructors = []
    for lb, n in sorted(labels.items(), key=lambda kv: -kv[1]):
        best, score = None, 0.0
        for u in staff:
            ratio = difflib.SequenceMatcher(None, _norm(lb), _norm(u.name)).ratio()
            if ratio > score:
                best, score = u, ratio
        match = None
        if lb.lower() in {u.email.lower() for u in staff}:
            match = next(u for u in staff if u.email.lower() == lb.lower()).user_id
        elif best is not None and score >= 0.8:
            match = best.user_id
        instructors.append({"label": lb, "count": n, "suggested_user_id": match})
    token = _stash(rows, errors, filename, admin.user_id)
    return {"token": token, "rows": len(rows), "errors": errors[:100],
            "programs": [{"program": p, "count": n, "suggested_department_id": suggest(p)} for p, n in programs.items()],
            "rooms": [{"room": k, "count": n, "exists": _door(db, k) is not None} for k, n in sorted(rooms.items())],
            "courses": sorted(courses.values(), key=lambda c: c["code"]),
            "instructors": instructors[:400],
            "sample": rows[:8]}


def _dept_ok(db, admin, dept):
    try:
        security.require_department_access(dept, admin, db)
        return True
    except Exception:
        return False


def apply(db, admin, token, dept_map, lecturer_map, create_rooms):
    item = _take(token, admin.user_id)
    rows = item["rows"]
    missing = sorted({r["program"] for r in rows if not dept_map.get(r["program"])})
    if missing:
        raise ValueError("Choose a department for: " + ", ".join(missing))
    depts = {}
    for prog, did in dept_map.items():
        d = db.get(models.Department, int(did))
        if not d:
            raise ValueError(f"Department not found for {prog}")
        security.require_department_access(d, admin, db)
        depts[prog] = d
    out = {"slots_created": 0, "slots_skipped": 0, "courses_created": 0, "rooms_created": 0, "windows_created": 0,
           "unmatched_lecturers": 0}
    course_cache, door_cache, staff_cache = {}, {}, {}

    def course_for(r):
        code = r["course_code"]
        if code in course_cache:
            return course_cache[code]
        c = db.query(models.Course).filter(models.Course.code == code).first()
        if c is None:
            c = models.Course(department_id=depts[r["program"]].department_id, code=code, name=r["course_name"],
                              level=str(r["level"]) if r["level"] else None, semester=_semester(r["term"]))
            db.add(c)
            db.flush()
            out["courses_created"] += 1
        course_cache[code] = c
        return c

    def door_for(label):
        if label in door_cache:
            return door_cache[label]
        d = _door(db, label)
        if d is None and create_rooms and 0 < len(label) <= 20:
            d = models.Door(code=label, name=f"Room {label}", building=label.split("-")[0][:80] or "Campus",
                            fail_mode="secure", online=False, locked=True)
            db.add(d)
            db.flush()
            out["rooms_created"] += 1
        door_cache[label] = d
        return d

    def staff_for(uid):
        if uid in staff_cache:
            return staff_cache[uid]
        u = db.get(models.User, int(uid))
        ok = bool(u and u.role in ("doctor", "instructor") and security.is_staff_authorized(u, admin, db))
        staff_cache[uid] = u if ok else None
        return staff_cache[uid]

    for r in rows:
        course = course_for(r)
        start = datetime.time.fromisoformat(r["start_time"])
        end = datetime.time.fromisoformat(r["end_time"])
        doors = [d for d in (door_for(x) for x in r["rooms"]) if d is not None]
        dup = (db.query(models.CourseSlot)
               .filter_by(course_id=course.course_id, kind=r["kind"], day_of_week=r["day_of_week"], start_time=start,
                          end_time=end, section_id=r["section_id"] or None, group_label=r["group"] or None).first())
        if dup:
            out["slots_skipped"] += 1
            continue
        lecturers = []
        for lb in r["instructors"]:
            uid = lecturer_map.get(lb)
            u = staff_for(uid) if uid else None
            if u is not None:
                lecturers.append(u)
            else:
                out["unmatched_lecturers"] += 1
        db.add(models.CourseSlot(
            course_id=course.course_id, kind=r["kind"], day_of_week=r["day_of_week"], start_time=start, end_time=end,
            door_id=doors[0].door_id if doors else None, room_label=" | ".join(r["rooms"])[:80] or None,
            section_id=r["section_id"] or None, group_label=r["group"] or None, program=r["program"] or None,
            term=r["term"], capacity=r["capacity"], instructor_label=" - ".join(r["instructors"])[:300] or None,
            lecturer_ids=",".join(str(u.user_id) for u in lecturers) or None, source="import"))
        out["slots_created"] += 1
        for u in lecturers:
            for d in doors:
                exists = db.query(models.AccessWindow).filter_by(
                    user_id=u.user_id, door_id=d.door_id, course_id=course.course_id, day_of_week=r["day_of_week"],
                    start_time=start, end_time=end, reason=TAG, recurring=True).first()
                if not exists:
                    db.add(models.AccessWindow(door_id=d.door_id, user_id=u.user_id, course_id=course.course_id,
                                               recurring=True, day_of_week=r["day_of_week"], start_time=start,
                                               end_time=end, reason=TAG, created_by_id=admin.user_id))
                    out["windows_created"] += 1
    db.commit()
    with _LOCK:
        _CACHE.pop(token, None)
    return out
