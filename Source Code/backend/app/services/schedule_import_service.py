"""Preview + apply for a parsed timetable (registrar PDF or Excel).

What is taken from the file: programmes (-> departments of ONE college), courses (code, name, study year, term),
rooms (labs / lecture halls / tutorial rooms) and the weekly class slots students' timetables are built from.
Lecturers: the PDF's Arabic names are rebuilt from its embedded font (arabic_text) and spelled in English
(name_translate). Applying the import can create a Doctor / Teaching Assistant account for each one (random password,
must change at first sign-in) and gives each their classes, rooms and door access windows. Re-importing the same file
adds nothing twice."""
import datetime
import json
import random
import re
import secrets
import string
import threading
import time

from sqlalchemy import func

from .. import models, security

TAG = "Timetable"
EMAIL_DOMAIN = "aiu.is"          # same domain as the existing accounts (see routers/users.py STAFF_EMAIL_DOMAIN)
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


def _stash(rows, errors, admin_id, faculty_id, filename=None):
    token = secrets.token_urlsafe(16)
    with _LOCK:
        for k in [k for k, v in _CACHE.items() if v["t"] < time.time() - TTL]:
            _CACHE.pop(k, None)
        _CACHE[token] = {"rows": rows, "errors": errors, "admin": admin_id, "faculty": faculty_id, "t": time.time(),
                         "filename": filename}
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
    """The semester NUMBER as written in the timetable (Term 1..10); odd = autumn, even = spring."""
    return str(term) if term else None


def _building_of(room):
    return room.split("-")[0].strip()


def _floor_of(room):
    """B11-1008 -> '1' (first digit of the room number); B08-2100 -> '2'; no number -> None."""
    m = re.search(r"-(\d)\d{2,3}\b", room)
    return m.group(1) if m else None


def room_types(rows):
    """room label -> 'lab' | 'lecture' | 'tutorial' | 'online' (the most specific use wins: a lab is a lab)."""
    kinds = {}
    for r in rows:
        for room in r["rooms"]:
            kinds.setdefault(room, set()).add(r["kind"])
    return {room: sorted(k, key=lambda x: _KIND_ORDER[x])[0] for room, k in kinds.items()}


# أ.د = Professor, أ.م.د = Associate Professor, د = Doctor (all "doctor" accounts);
# م = TA (معيد), م.م = assistant TA (معيد مساعد) (both "instructor" accounts)
_ACADEMIC_TITLE = {"Prof.": "Professor", "Assoc. Prof.": "Associate Professor", "Dr.": None, "TA": "Teaching Assistant",
                   "Asst. TA": "Teaching Assistant"}


def _people(row):
    """A row's lecturers as dicts (PDF rows carry dicts; Excel rows carry names / e-mails)."""
    out = []
    for p in row.get("instructors") or []:
        if isinstance(p, dict):
            out.append(p)
        elif str(p).strip():
            txt = str(p).strip()
            out.append({"en": txt if "@" not in txt else txt.split("@")[0], "ar": "", "title": "", "role": "doctor",
                        "email": txt.lower() if "@" in txt else None, "approx": False})
    return out


def _name_key(en):
    """Spelling-insensitive key: 'Asmaa El-Sherif' == 'Asmaa Sherif' == 'asmaa sherif'."""
    t = re.sub(r"\b(el|al|abdel|abd)[- ]?", "", en.lower())
    t = t.replace("y", "i").replace("ou", "u").replace("ee", "i")
    return re.sub(r"[^a-z0-9]", "", t)


def duplicate_suggestions(people):
    """people: [{en, role, classes}] -> [{keep, merge: [names], score}] for names that are probably one person.
    Same role, same spelling-insensitive key (auto) or a very close spelling (>= 0.9)."""
    import difflib
    names = sorted(people, key=lambda p: (-p["classes"], p["en"]))
    groups, used = [], set()
    for i, a in enumerate(names):
        if a["en"] in used:
            continue
        mates = []
        for b in names[i + 1:]:
            if b["en"] in used or b["role"] != a["role"]:
                continue
            ka, kb = _name_key(a["en"]), _name_key(b["en"])
            score = 1.0 if ka == kb else difflib.SequenceMatcher(None, ka, kb).ratio()
            if score >= 0.9 and len(a["en"].split()) > 1 and len(b["en"].split()) > 1:
                mates.append((b["en"], round(score, 2)))
        if mates:
            used.update(m for m, _ in mates)
            groups.append({"keep": a["en"], "merge": [m for m, _ in mates], "score": min(sc for _, sc in mates)})
    return groups


def _canon_names(rows, merges=None):
    """key (lower English name) for every lecturer; a one-word name that is the start of exactly one longer name
    with the same title is the same person (the PDF sometimes drops a surname)."""
    names = {}
    for r in rows:
        for p in _people(r):
            names.setdefault(p["en"].strip(), p)
    full = [n for n in names if len(n.split()) > 1]
    canon = {}
    for n in names:
        if len(n.split()) == 1:
            hits = [f for f in full if f.split()[0] == n and (names[f]["title"] == names[n]["title"] or not names[n]["title"])]
            canon[n] = hits[0] if len(hits) == 1 else n
        else:
            canon[n] = n
    for alias, target in (merges or {}).items():          # admin-approved merges: alias -> person kept
        for k, v in list(canon.items()):
            if v == alias or k == alias:
                canon[k] = target
        if target not in names and alias in names:
            names[target] = names[alias]
    return canon, names


def lecturers_summary(db, rows, faculty_id, merges=None):
    canon, names = _canon_names(rows, merges)
    people = {}
    for r in rows:
        for p in _people(r):
            key = canon[p["en"].strip()]
            e = people.setdefault(key, {"en": key, "ar": names[key]["ar"], "title": names[key]["title"], "role": names[key]["role"],
                                        "approx": names[key].get("approx", False), "programs": set(), "courses": set(),
                                        "rooms": set(), "classes": 0})
            e["programs"].add(r["program"])
            e["courses"].add(r["course_code"])
            e["rooms"].update(r["rooms"])
            e["classes"] += 1
    existing = {u.name.lower(): u for u in db.query(models.User).filter(models.User.role.in_(["doctor", "instructor"]),
                                                                       models.User.faculty_id == faculty_id)}
    out = []
    for key, e in sorted(people.items(), key=lambda kv: kv[0]):
        out.append({**e, "programs": sorted(e["programs"]), "courses": sorted(e["courses"]), "rooms": sorted(e["rooms"]),
                    "exists": key.lower() in existing})
    return out


def _slug(name):
    return re.sub(r"[^a-z0-9]+", ".", name.lower().replace("el-", "el")).strip(".")


def _make_staff(db, admin, faculty_id, dept_id, p, name, password_len=10):
    base = _slug(name) or "staff"
    email, n = f"{base}@{EMAIL_DOMAIN}", 1
    while db.query(models.User).filter(models.User.email == email).first():
        n += 1
        email = f"{base}{n}@{EMAIL_DOMAIN}"
    pw = "".join(random.choice(string.ascii_letters + string.digits) for _ in range(password_len))
    u = models.User(name=name[:120], email=email, role=p.get("role") if p.get("role") in ("doctor", "instructor") else "doctor",
                    password_hash=security.hash_password(pw), must_change_password=True, faculty_id=faculty_id,
                    department_id=dept_id, academic_title=_ACADEMIC_TITLE.get(p.get("title") or ""))
    db.add(u)
    db.flush()
    return u, pw


def preview(db, admin, rows, errors, faculty_id, filename=None):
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
    rooms = [{"room": room, "type": t, "building": _building_of(room), "floor": _floor_of(room), "classes": usage[room],
              "exists": _door(db, room) is not None} for room, t in sorted(types.items())]
    known = {b.name for b in db.query(models.Building).all()}
    buildings = {}
    for rm in rooms:
        b = buildings.setdefault(rm["building"], {"building": rm["building"], "rooms": 0, "lab": 0, "lecture": 0,
                                                  "tutorial": 0, "online": 0, "floors": set(), "exists": rm["building"] in known})
        b["rooms"] += 1
        b[rm["type"]] += 1
        if rm["floor"]:
            b["floors"].add(rm["floor"])
    buildings = [{**b, "floors": sorted(b["floors"])} for b in sorted(buildings.values(), key=lambda b: b["building"])]
    existing = {(c.department_id, c.code) for c in db.query(models.Course).all()}
    dept_of = {p["program"]: p["department_id"] for p in programs}
    plan = {(dept_of.get(r["program"]), r["course_code"]) for r in rows}
    token = _stash(rows, errors, admin.user_id, faculty_id, filename)
    return {"token": token, "college": fac.name, "rows": len(rows), "errors": errors[:100], "programs": programs,
            "rooms": rooms, "buildings": buildings, "lecturers": lecturers_summary(db, rows, faculty_id),
            "duplicates": duplicate_suggestions(lecturers_summary(db, rows, faculty_id)), "courses_total": len(plan),
            "courses_new": len([k for k in plan if k not in existing])}


def apply(db, admin, token, departments, create_rooms, replace_import_id=None, create_staff=True, merges=None):
    """departments: programme -> existing department id (int) or the name of a new department (str)."""
    item = _take(token, admin.user_id)
    rows, faculty_id = item["rows"], item["faculty"]
    missing = sorted({r["program"] for r in rows if departments.get(r["program"]) in (None, "", 0)})
    if missing:
        raise ValueError("Choose or name a department for: " + ", ".join(missing))
    security.require_faculty_access(faculty_id, admin, db)
    out = {"departments_created": 0, "courses_created": 0, "rooms_created": 0, "slots_created": 0, "slots_skipped": 0,
           "staff_created": 0, "staff_matched": 0, "access_windows": 0, "buildings_created": 0, "course_assignments": 0}
    staff_accounts = []
    if replace_import_id:
        old = db.get(models.ScheduleImport, replace_import_id)
        if not old:
            raise ValueError("The upload to replace was not found")
        delete_import(db, admin, replace_import_id, remove_created=False)
    record = models.ScheduleImport(filename=(item.get("filename") or "")[:200] or None, faculty_id=faculty_id,
                                   created_by_id=admin.user_id)
    db.add(record)
    db.flush()
    new_courses, new_doors, new_depts = [], [], []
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
                new_depts.append(d.department_id)
                out["departments_created"] += 1
        dept_for[prog] = d

    types = room_types(rows)
    door_cache, course_cache = {}, {}
    building_seen = set()

    def door_for(label):
        if label in door_cache:
            return door_cache[label]
        d = _door(db, label)
        if d is None and create_rooms and 0 < len(label) <= 20:
            bname = _building_of(label)[:80] or "Campus"
            if bname not in building_seen:
                building_seen.add(bname)
                if db.query(models.Building).filter(models.Building.name == bname).first() is None:
                    db.add(models.Building(name=bname))
                    out["buildings_created"] += 1
            d = models.Door(code=label, name=f"{_ROOM_LABEL[types.get(label, 'online')]} {label}"[:80],
                            building=bname, floor=_floor_of(label), fail_mode="secure", online=False, locked=True)
            db.add(d)
            db.flush()
            new_doors.append(d.door_id)
            out["rooms_created"] += 1
        door_cache[label] = d
        return d

    def course_for(r):
        # A course belongs to the department (programme) whose study plan it is in: a shared code such as MAT312 is
        # its own row in every department that takes it, so each department lists its full year / semester plan.
        dept = dept_for[r["program"]]
        key = (dept.department_id, r["course_code"])
        if key in course_cache:
            return course_cache[key]
        c = (db.query(models.Course).filter(models.Course.code == r["course_code"],
                                            models.Course.department_id == dept.department_id).first())
        if c is not None:
            if r["level"]:                  # keep the study year / semester in step with the registrar's file
                c.level = str(r["level"])
            if r["term"]:
                c.semester = str(r["term"])
        else:
            c = models.Course(department_id=dept.department_id, code=r["course_code"], name=r["course_name"][:160],
                              level=str(r["level"]) if r["level"] else None, semester=_semester(r["term"]))
            db.add(c)
            db.flush()
            new_courses.append(c.course_id)
            out["courses_created"] += 1
        course_cache[key] = c
        return c

    canon, names = _canon_names(rows, merges)
    staff_cache = {}

    def staff_for(p):
        key = canon.get(p["en"].strip(), p["en"].strip())
        if key in staff_cache:
            return staff_cache[key]
        u = None
        if p.get("email"):
            u = db.query(models.User).filter(models.User.email == p["email"], models.User.role.in_(["doctor", "instructor"])).first()
        if u is None:
            u = (db.query(models.User).filter(func.lower(models.User.name) == key.lower(),
                                              models.User.role.in_(["doctor", "instructor"]),
                                              models.User.faculty_id == faculty_id).first())
        if u is not None:
            out["staff_matched"] += 1
        elif create_staff and not p.get("email"):
            base = names.get(key, p)
            progs = [rr["program"] for rr in rows if any(canon.get(q["en"].strip()) == key for q in _people(rr))]
            top = max(set(progs), key=progs.count) if progs else None
            u, pw = _make_staff(db, admin, faculty_id, dept_for[top].department_id if top in dept_for else None, base, key)
            out["staff_created"] += 1
            staff_accounts.append({"name": u.name, "email": u.email, "password": pw, "role": u.role,
                                   "title": base.get("title") or ""})
        staff_cache[key] = u
        return u

    for r in rows:
        course = course_for(r)
        start = datetime.time.fromisoformat(r["start_time"])
        end = datetime.time.fromisoformat(r["end_time"])
        doors = [d for d in (door_for(x) for x in r["rooms"]) if d is not None]
        lecturers = [u for u in (staff_for(p) for p in _people(r)) if u is not None]
        labels = ", ".join((f"{p['title']} " if p.get("title") else "") + canon.get(p["en"].strip(), p["en"].strip())
                           for p in _people(r))[:160]
        dup = (db.query(models.CourseSlot)
               .filter_by(course_id=course.course_id, kind=r["kind"], day_of_week=r["day_of_week"], start_time=start,
                          end_time=end, section_id=r["section_id"] or None, group_label=r["group"] or None).first())
        if dup:
            out["slots_skipped"] += 1
            if lecturers and not dup.lecturer_ids:      # re-importing the same file fills in lecturers added later
                dup.lecturer_ids = ",".join(str(u.user_id) for u in lecturers)
                dup.instructor_label = labels or dup.instructor_label
        else:
            db.add(models.CourseSlot(
                course_id=course.course_id, kind=r["kind"], day_of_week=r["day_of_week"], start_time=start, end_time=end,
                door_id=doors[0].door_id if doors else None, room_label=" | ".join(r["rooms"])[:80] or None,
                section_id=r["section_id"] or None, group_label=r["group"] or None, program=r["program"] or None,
                term=r["term"], capacity=r["capacity"], source="import", import_id=record.import_id,
                instructor_label=labels or None, lecturer_ids=",".join(str(u.user_id) for u in lecturers) or None))
            out["slots_created"] += 1
        for u in lecturers:                       # "Assigned courses" on the staff profile / list
            if not db.query(models.CourseAssignment).filter_by(course_id=course.course_id, user_id=u.user_id).first():
                db.add(models.CourseAssignment(course_id=course.course_id, user_id=u.user_id))
                out["course_assignments"] += 1
        if doors:                                 # the lecturer may open the room (and holds it) during the class
            for u in lecturers:
                if not (db.query(models.AccessWindow).filter_by(door_id=doors[0].door_id, user_id=u.user_id, day_of_week=r["day_of_week"],
                                                                start_time=start, end_time=end, reason=TAG).first()):
                    db.add(models.AccessWindow(door_id=doors[0].door_id, user_id=u.user_id, course_id=course.course_id,
                                               recurring=True, day_of_week=r["day_of_week"], start_time=start, end_time=end,
                                               reason=TAG, created_by_id=admin.user_id))
                    out["access_windows"] += 1
    record.slots_created = out["slots_created"]
    record.created_courses = json.dumps(new_courses)
    record.created_doors = json.dumps(new_doors)
    record.created_departments = json.dumps(new_depts)
    out["import_id"] = record.import_id
    out["staff_accounts"] = staff_accounts
    db.commit()
    with _LOCK:
        _CACHE.pop(token, None)
    return out


def _referenced(db, column_name, value, skip_tables):
    """True if any table (other than skip_tables) has a row pointing at this id through a column named column_name."""
    from sqlalchemy import func
    for table in models.Base.metadata.sorted_tables:
        if table.name in skip_tables or column_name not in table.c:
            continue
        if db.query(func.count()).select_from(table).filter(table.c[column_name] == value).scalar():
            return True
    return False


def delete_import(db, admin, import_id, remove_created=False):
    """Deletes the upload's classes. With remove_created, also the courses / rooms / departments that this upload
    created, but only those nothing else uses (students, assignments, events, other classes...)."""
    rec = db.get(models.ScheduleImport, import_id)
    if not rec:
        raise ValueError("Upload not found")
    security.require_faculty_access(rec.faculty_id, admin, db)
    out = {"slots_deleted": 0, "courses_deleted": 0, "rooms_deleted": 0, "departments_deleted": 0, "kept": 0}
    for sl in db.query(models.CourseSlot).filter(models.CourseSlot.import_id == import_id).all():
        for uid in [int(x) for x in (sl.lecturer_ids or "").split(",") if x]:
            db.query(models.AccessWindow).filter_by(user_id=uid, course_id=sl.course_id, day_of_week=sl.day_of_week,
                                                    start_time=sl.start_time, end_time=sl.end_time, reason=TAG).delete()
    pairs = set()
    for sl in db.query(models.CourseSlot).filter(models.CourseSlot.import_id == import_id).all():
        for uid in [int(x) for x in (sl.lecturer_ids or "").split(",") if x]:
            pairs.add((sl.course_id, uid))
    out["slots_deleted"] = db.query(models.CourseSlot).filter(models.CourseSlot.import_id == import_id).delete()
    db.flush()
    for cid, uid in pairs:
        still = any(str(uid) in (x.lecturer_ids or "").split(",") for x in
                    db.query(models.CourseSlot).filter(models.CourseSlot.course_id == cid).all())
        if not still:
            db.query(models.CourseAssignment).filter_by(course_id=cid, user_id=uid).delete()
    db.flush()
    if remove_created:
        for cid in json.loads(rec.created_courses or "[]"):
            c = db.get(models.Course, cid)
            if c is None:
                continue
            if _referenced(db, "course_id", cid, {"courses"}) or _referenced(db, "course_ref_id", cid, set()):
                out["kept"] += 1
            else:
                db.delete(c)
                out["courses_deleted"] += 1
        db.flush()
        for did in json.loads(rec.created_doors or "[]"):
            d = db.get(models.Door, did)
            if d is None:
                continue
            if _referenced(db, "door_id", did, {"doors"}):
                out["kept"] += 1
            else:
                db.delete(d)
                out["rooms_deleted"] += 1
        db.flush()
        for pid in json.loads(rec.created_departments or "[]"):
            p = db.get(models.Department, pid)
            if p is None:
                continue
            if _referenced(db, "department_id", pid, {"departments"}):
                out["kept"] += 1
            else:
                db.delete(p)
                out["departments_deleted"] += 1
    db.delete(rec)
    db.commit()
    return out
