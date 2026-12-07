"""Reads a university timetable into plain rows.

Two inputs, one output shape:
  * the registrar's PDF (one page per programme/term/group: a grid of days x time columns, each cell a lecture,
    tutorial or lab with course, rooms, lecturers and the section number), and
  * an Excel sheet with one row per class (columns listed in XLSX_HEADERS).

A row is a dict: program, term, level, group, course_code, course_name, kind (lecture|tutorial|lab|online),
capacity, day_of_week (0=Mon), start_time, end_time ("HH:MM"), rooms [str], section_id, instructors [str].
Instructor names in the PDF come out of its Arabic font with some letters missing; they are only used as
labels to be matched by an admin (see schedule_import_service)."""
import datetime
import io
import re
import unicodedata

DAYS = {"mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6}
_DAY_ALIASES = {
    "monday": 0, "tuesday": 1, "tues": 1, "wednesday": 2, "thursday": 3, "thur": 3, "thurs": 3, "friday": 4,
    "saturday": 5, "sunday": 6, "الاثنين": 0, "الإثنين": 0, "الثلاثاء": 1, "الاربعاء": 2, "الأربعاء": 2,
    "الخميس": 3, "الجمعة": 4, "السبت": 5, "الاحد": 6, "الأحد": 6,
}
_KINDS = {"lec": "lecture", "lecture": "lecture", "tut": "tutorial", "tutorial": "tutorial", "lab": "lab",
          "online": "online"}
XLSX_HEADERS = ["Program", "Term", "Level", "Group", "Course Code", "Course Name", "Type", "Day", "Start", "End",
                "Room", "Section ID", "Lecturer"]
MAX_PAGES = 120

_AR = re.compile(r"[؀-ۿﭐ-﷿ﹰ-﻿]")
_TITLE_TOKENS = {"د", "م", "أ", "ا", "ا.د", "./", ".", "-", "/", "./د"}
_HEADER = re.compile(r"^\s*(?P<prog>\S+)\s+Sch\.?\s+Term:\s*\((?P<term>\d+)\)(?P<mid>.*?)Level:\s*\((?P<level>\d+)\)"
                     r"(?P<rest>.*)$", re.I)
_GROUP = re.compile(r"\(G(\d+)\)", re.I)
# Cross-listed courses are printed like "CIV110&211 Properties of ..."; the first code is the course's code.
_COURSE = re.compile(r"^([A-Z]{2,6}\s?\d{3,4}[A-Z]?)(?:\s?&\s?[A-Z]{0,6}\s?\d{3,4}[A-Z]?)*\s+(.+)$")
_TYPE = re.compile(r"^(Lec|Tut|Lab|Online)\.?\s*(?:\((\d+)\))?\s*-?\s*(.*)$", re.I)
_SECTION = re.compile(r"^\d{3,6}$")
_TIME_RANGES = re.compile(r"(\d{1,2}):(\d{2})-(\d{1,2}):(\d{2})")


def _to24(h, m):
    h = int(h)
    if 1 <= h <= 8:                       # the registrar's grid runs 9:00 to 4:00 in 12-hour style
        h += 12
    return datetime.time(h, int(m))


def clean_arabic(s: str) -> str:
    """Presentation forms -> normal letters; glyphs the font could not map (private use) become '?'."""
    out = []
    for ch in unicodedata.normalize("NFKC", s):
        cat = unicodedata.category(ch)
        out.append("?" if cat in ("Co", "Cn", "Cs") else ch)
    return re.sub(r"\s+", " ", "".join(out)).strip()


def _instructor_labels(frags):
    """frags: [(x, top, text)] of the Arabic lines in one cell -> list of person labels (titles removed)."""
    lines = {}
    for x, top, text in frags:
        lines.setdefault(round(top / 4), []).append((x, text))
    words = []
    for k in sorted(lines):
        for _, text in sorted(lines[k], key=lambda p: -p[0]):          # right to left
            words.append(clean_arabic(text))
    joined = " ".join(w for w in words if w)
    people = []
    for part in re.split(r"\s-\s|\s*-\s*(?=م|د|أ)", joined):
        toks = [t for t in re.split(r"\s+", part) if t and t not in _TITLE_TOKENS and not re.fullmatch(r"[./\-.أ-ي]{1,3}/?", t)]
        # drop title tokens such as "م./" "د./" "أ.م.د./"
        toks = [t for t in toks if not re.fullmatch(r"[أامد]?\.?[أامد]?\.?[د]?\.?/?", t)]
        name = " ".join(toks).strip(" ./-")
        if name:
            people.append(name)
    return people


def _staff_from_cell(chars, decoder):
    """Arabic lecturer names in one timetable cell -> [{ar, en, title, role, approx}] (English spelling)."""
    if decoder is None:
        return []
    try:
        from . import arabic_text, name_translate
        people = []
        for p in arabic_text.split_people(arabic_text.cell_lines(chars, decoder)):
            en, exact = name_translate.to_english(p["ar"])
            people.append({"ar": p["ar"], "en": en, "title": p["title"], "role": p["role"], "approx": not exact})
        return people
    except Exception:
        return []


def parse_pdf(data: bytes) -> list:
    import pdfplumber
    import pypdf
    from . import arabic_text
    reader = pypdf.PdfReader(io.BytesIO(data))
    font_cache = {}
    rows = []
    with pdfplumber.open(io.BytesIO(data)) as plumb:
        pages = plumb.pages[:MAX_PAGES]
        for idx, page in enumerate(pages):
            items = []

            def vis(text, cm, tm, fd, fs, _items=items):
                if not text.strip():
                    return
                x = tm[4] * cm[0] + tm[5] * cm[2] + cm[4]
                y = tm[4] * cm[1] + tm[5] * cm[3] + cm[5]
                if x < 1 and y < 1:
                    return                                              # lost-glyph markers
                _items.append((x, float(page.height) - y, text.strip()))

            reader.pages[idx].extract_text(visitor_text=vis)
            head = next((m for _, _, t in items for m in [_HEADER.match(t)] if m), None)
            if head is None:
                continue
            gm = _GROUP.search(head.group("mid") + " " + head.group("rest"))
            program, term, level = head.group("prog"), int(head.group("term")), int(head.group("level"))
            group = f"G{gm.group(1)}" if gm else ""
            ranges = []
            head_top = 0
            for _, top, t in items:
                found = _TIME_RANGES.findall(t)
                if len(found) >= 4:
                    ranges = [(_to24(a, b), _to24(c, d)) for a, b, c, d in found]
                    head_top = top
                    break
            day_cells = [r for r in page.rects if r["x0"] < 30 and r["x1"] < 120 and (r["x1"] - r["x0"]) > 50 and r["top"] > head_top + 8 and (r["bottom"] - r["top"]) > 30]
            if not ranges or not day_cells:
                continue
            day_cells.sort(key=lambda r: r["top"])
            days = []
            for r in day_cells:
                label = next((t for x, top, t in items if r["x0"] <= x <= r["x1"] and r["top"] <= top <= r["bottom"]), "")
                d = DAYS.get(label[:3].lower())
                if d is not None:
                    days.append((r["top"], r["bottom"], d))
            grid_left = min(r["x1"] for r in day_cells)
            grid_right = max((r["x1"] for r in page.rects if r["top"] > head_top + 8), default=grid_left)
            colw = (grid_right - grid_left) / max(1, len(ranges))
            # Colour fills merge neighbouring cells of the same type, so cell edges come from the thin black
            # vertical rules; a cell is any stretch between two edges in a day row that holds text.
            rule_rects = [r for r in page.rects if (r["x1"] - r["x0"]) < 3 and (r["bottom"] - r["top"]) > 30 and r["top"] > head_top + 8]
            # Coloured cell fills give edges too (a cell's colour block starts/ends at its borders).
            fill_rects = [r for r in page.rects if (r["x1"] - r["x0"]) >= 3 and (r["bottom"] - r["top"]) > 30
                          and r["top"] > head_top + 8 and r["x0"] > grid_left - 1]
            cells = []
            decoder = arabic_text.decoder_for_page(reader, idx, font_cache)
            for t0, t1, d in days:
                mid = (t0 + t1) / 2
                cand = {(r["x0"] + r["x1"]) / 2 for r in rule_rects if r["top"] - 2 <= mid <= r["bottom"] + 2}
                for r in fill_rects:
                    if r["top"] - 2 <= mid <= r["bottom"] + 2:
                        cand.update((r["x0"], r["x1"]))
                edges = sorted({grid_left, grid_right} | {e for e in cand if grid_left + 5 < e < grid_right - 5})
                # merge edges closer than 6pt (the same border seen as rule + fill edge)
                edges = [e for i, e in enumerate(edges) if i == 0 or e - edges[i - 1] > 6]
                for lo, hi in zip(edges, edges[1:]):
                    cell = [(x, top, t) for x, top, t in items if lo - 1 <= x < hi and t0 <= top <= t1]
                    if not cell:
                        continue
                    anchors = sorted(x for x, _, t in cell if _COURSE.match(t))
                    if len(anchors) > 1:
                        # same-coloured neighbours share one block: split at the column line between the titles
                        cuts = []
                        for a, b in zip(anchors, anchors[1:]):
                            m = (a + b) / 2
                            cuts.append(grid_left + round((m - grid_left) / colw) * colw)
                        bounds = [lo] + cuts + [hi]
                        for blo, bhi in zip(bounds, bounds[1:]):
                            part = [(x, top, t) for x, top, t in cell if blo - 1 <= x < bhi]
                            if part:
                                cells.append((d, blo, bhi, part, t0, t1))
                    else:
                        cells.append((d, lo, hi, cell, t0, t1))
            for d, lo, hi, cell, row_top, row_bottom in cells:
                c0 = max(0, int(round((lo - grid_left) / colw)))
                c1 = min(len(ranges) - 1, max(c0, int(round((hi - grid_left) / colw)) - 1))
                cell.sort(key=lambda p: (round(p[1] / 4), p[0]))
                course = kind = None
                cap = None
                rooms, section, ar = [], "", []
                for x, top, t in cell:
                    if course is None and (m := _COURSE.match(t)):
                        course = (m.group(1).replace(" ", ""), m.group(2).strip())
                    elif kind is None and (m := _TYPE.match(t)) and "(" in t:
                        kind, cap = _KINDS[m.group(1).lower()], int(m.group(2)) if m.group(2) else None
                        rooms = [x2.strip() for x2 in re.split(r"[|,/]", m.group(3)) if re.fullmatch(r"[A-Za-z0-9]{1,6}-[A-Za-z0-9]{2,8}", x2.strip())]
                    elif _SECTION.match(t):
                        section = t
                    elif _AR.search(t):
                        ar.append((x, top, t))
                    elif course is not None and kind is None and not _TYPE.match(t):
                        course = (course[0], f"{course[1]} {t}".strip())      # long names wrap onto more lines
                if not course or not kind:
                    continue
                staff = _staff_from_cell([c for c in page.chars if lo - 1 <= c["x0"] < hi
                                          and row_top <= c["top"] <= row_bottom], decoder)
                rows.append({"program": program, "term": term, "level": level, "group": group,
                             "course_code": course[0], "course_name": course[1], "kind": kind, "capacity": cap,
                             "day_of_week": d, "start_time": ranges[c0][0].strftime("%H:%M"),
                             "end_time": ranges[c1][1].strftime("%H:%M"), "rooms": rooms, "section_id": section,
                             "instructors": staff})
    return rows


# ------------------------------------------------------------------ Excel
def _t(v):
    if isinstance(v, datetime.datetime):
        return v.time().replace(second=0, microsecond=0)
    if isinstance(v, datetime.time):
        return v.replace(second=0, microsecond=0)
    m = re.fullmatch(r"\s*(\d{1,2})[:.](\d{2})(?::\d{2})?\s*", str(v or ""))
    if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
        raise ValueError(f"bad time '{v}' (use HH:MM)")
    return datetime.time(int(m.group(1)), int(m.group(2)))


def _d(v):
    if isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= int(v) <= 6:
        return int(v)
    k = str(v or "").strip().lower()
    if k[:3] in DAYS:
        return DAYS[k[:3]]
    if k in _DAY_ALIASES:
        return _DAY_ALIASES[k]
    raise ValueError(f"unknown day '{v}'")


def parse_xlsx(data: bytes):
    """-> (rows, errors[{row, message}])"""
    from openpyxl import load_workbook
    try:
        ws = load_workbook(io.BytesIO(data), read_only=True, data_only=True).active
        sheet = list(ws.iter_rows(values_only=True))
    except Exception:
        raise ValueError("Could not read this file. Use the .xlsx template.")
    if not sheet or [str(h or "").strip().lower() for h in sheet[0][:len(XLSX_HEADERS)]] != [h.lower() for h in XLSX_HEADERS]:
        raise ValueError("The first row must be: " + ", ".join(XLSX_HEADERS))
    rows, errors = [], []
    for i, r in enumerate(sheet[1:], start=2):
        if not any(c not in (None, "") for c in r):
            continue
        prog, term, level, group, code, name, typ, day, start, end, room, sec, lect = (list(r) + [None] * 13)[:13]
        try:
            if not str(code or "").strip():
                raise ValueError("missing course code")
            kind = _KINDS.get(str(typ or "lecture").strip().lower().rstrip("."))
            if kind is None:
                raise ValueError(f"unknown type '{typ}'")
            s, e = _t(start), _t(end)
            if e <= s:
                raise ValueError("end time must be after start time")
            rows.append({"program": str(prog or "").strip(), "term": int(term or 0) or None, "level": int(level or 0) or None,
                         "group": str(group or "").strip(), "course_code": str(code).strip().replace(" ", ""),
                         "course_name": str(name or code).strip(), "kind": kind, "capacity": None, "day_of_week": _d(day),
                         "start_time": s.strftime("%H:%M"), "end_time": e.strftime("%H:%M"),
                         "rooms": [x.strip() for x in re.split(r"[|,]", str(room or "")) if x.strip()],
                         "section_id": str(sec or "").strip().removesuffix(".0"),
                         "instructors": [x.strip() for x in re.split(r"\s*[;|]\s*", str(lect or "")) if x.strip()]})
        except (ValueError, TypeError) as exc:
            errors.append({"row": i, "message": str(exc)})
    return rows, errors
