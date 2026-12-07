"""Preview + apply for a parsed timetable (registrar PDF or Excel).

What is taken from the file: programmes (-> departments of ONE college), courses (code, name, study year, term),
rooms (labs / lecture halls / tutorial rooms) and the weekly class slots students' timetables are built from.
Lecturer names are NOT read from the PDF (its Arabic text is unreliable); lecturers are attached afterwards from a
course's schedule. Re-importing the same file adds nothing twice."""
import datetime
import re
import secrets
import threading
import time

from .. import models, security

TAG = "Timetable"
_CACHE: dict = {}
_LOCK = threading.Lock()
TTL = 1800
# programme code in the registrar's file -> (words that identify an existing department, name to create)
_PROGRAMS = {
    "arc": ("architect", "Architecture Engineering"),
    "bio": ("bio", "Biomedical Engineering"),
    "civ": ("civil", "Civil Engineering"),
    "ele": ("electr", "Electrical Engineering"),
    "mec": ("mechan", "Mechanical Engineering"),
    "petro": ("petrol", "Petroleum Engineering"),
    "fresh": ("fresh|general|prep|basic", "Freshman (Common First Year)"),
}
_KIND_ORDER = {"lab": 0, "lecture": 1, "tutorial": 2, "online": 3}
_ROOM_LABEL = {"lab": "Lab", "lecture": "Lecture hall", "tutorial": "Tutorial room", "online": "Room"}


def _stash(rows, errors, admin_id, faculty_id):
    token = secrets.token_urlsafe(16)
    with _LOCK:
        for k in [k for k, v in _CACHE.items() if v["t"] < time.time() - TTL]:
            _CACHE.pop(k, None)
        _CACHE[token] = {"rows": rows, "errors": errors, "admin": admin_id, "faculty": faculty_id, "t": time.time()}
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


def room_types(rows):
    """room label -> 'lab' | 'lecture' | 'tutorial' | 'online' (the most specific use wins: a lab is a lab)."""
    kinds = {}
    for r in rows:
        for room in r["rooms"]:
            kinds.setdefault(room, set()).add(r["kind"])
    return {room: sorted(k, key=lambda x: _KIND_ORDER[x])[0] for room, k in kinds.items()}


def preview(db, admin, rows, errors, faculty_id):
    fac = db.get(models.Faculty, faculty_id)
    if not fac:
        raise ValueError("College not found")
    security.require_faculty_access(faculty_id, admin, db)
    depts = db.query(models.Department).filter(models.Department.faculty_id == faculty_id).all()

    progs = {}
    for r in rows:
        p = progs.setdefault(r["program"], {"program": r["program"], "classes": 0, "courses": {}})
        p["classes"] += 1
        p["courses"].setdefault(r["course_code"], {"code": r["course_code"], "name": r["course_name"],
                                                   "level": r["level"], "term": r["term"]})
    programs = []
    for name, p in progs.items():
        hint = _PROGRAMS.get(name.lower())
        match = next((d for d in depts if (d.code or "").lower() == name.lower()
                      or (hint and re.search(hint[0], d.name.lower()))), None)
        programs.append({"program": name, "classes": p["classes"], "department_id": match.department_id if match else None,
                         "new_name": None if match else (hint[1] if hint else name),
                         "courses": sorted(p["courses"].values(), key=lambda c: (c["level"] or 0, c["code"]))})

    types = room_types(rows)
    usage = {}
    for r in rows:
        for room in r["rooms"]:
            usage[room] = usage.get(room, 0) + 1
    rooms = [{"room": room, "type": t, "building": room.split("-")[0], "classes": usage[room],
              "exists": _door(db, room) is not None} for room, t in sorted(types.items())]
    existing = {c[0] for c in db.query(models.Course.code).all()}
    token = _stash(rows, errors, admin.user_id, faculty_id)
    return {"token": token, "college": fac.name, "rows": len(rows), "errors": errors[:100], "programs": programs,
            "rooms": rooms, "courses_total": len({r["course_code"] for r in rows}),
            "courses_new": len({r["course_code"] for r in rows} - existing)}


def apply(db, admin, token, departments, create_rooms):
    """departments: programme -> existing department id (int) or the name of a new department (str)."""
    item = _take(token, admin.user_id)
    rows, faculty_id = item["rows"], item["faculty"]
    missing = sorted({r["program"] for r in rows if departments.get(r["program"]) in (None, "", 0)})
    if missing:
        raise ValueError("Choose or name a department for: " + ", ".join(missing))
    security.require_faculty_access(faculty_id, admin, db)
    out = {"departments_created": 0, "courses_created": 0, "rooms_created": 0, "slots_created": 0, "slots_skipped": 0}
    dept_for = {}
    for prog, val in departments.items():
        if isinstance(val, int) or (isinstance(val, str) and val.isdigit()):
            d = db.get(models.Department, int(val))
            if not d or d.faculty_id != faculty_id:
                raise ValueError(f"Department for {prog} is not in this college")
            security.require_department_access(d, admin, db)
        else:
            name = str(val).strip()[:160]
            d = (db.query(models.Department).filter(models.Department.faculty_id == faculty_id,
                                                    models.Department.name == name).first())
            if d is None:
                d = models.Department(faculty_id=faculty_id, name=name, code=prog[:20] if prog.isalpha() else None)
                db.add(d)
                db.flush()
                out["departments_created"] += 1
        dept_for[prog] = d

    types = room_types(rows)
    door_cache, course_cache = {}, {}

    def door_for(label):
        if label in door_cache:
            return door_cache[label]
        d = _door(db, label)
        if d is None and create_rooms and 0 < len(label) <= 20:
            d = models.Door(code=label, name=f"{_ROOM_LABEL[types.get(label, 'online')]} {label}"[:80],
                            building=label.split("-")[0][:80] or "Campus", fail_mode="secure", online=False, locked=True)
            db.add(d)
            db.flush()
            out["rooms_created"] += 1
        door_cache[label] = d
        return d

    def course_for(r):
        code = r["course_code"]
        if code in course_cache:
            return course_cache[code]
        c = db.query(models.Course).filter(models.Course.code == code).first()
        if c is None:
            c = models.Course(department_id=dept_for[r["program"]].department_id, code=code, name=r["course_name"][:160],
                              level=str(r["level"]) if r["level"] else None, semester=_semester(r["term"]))
            db.add(c)
            db.flush()
            out["courses_created"] += 1
        course_cache[code] = c
        return c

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
        db.add(models.CourseSlot(
            course_id=course.course_id, kind=r["kind"], day_of_week=r["day_of_week"], start_time=start, end_time=end,
            door_id=doors[0].door_id if doors else None, room_label=" | ".join(r["rooms"])[:80] or None,
            section_id=r["section_id"] or None, group_label=r["group"] or None, program=r["program"] or None,
            term=r["term"], capacity=r["capacity"], source="import"))
        out["slots_created"] += 1
    db.commit()
    with _LOCK:
        _CACHE.pop(token, None)
    return out
