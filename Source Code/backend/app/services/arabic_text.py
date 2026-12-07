"""Reads Arabic from registrar PDFs whose font has no usable ToUnicode map.

The PDF embeds the whole font. Many glyphs are dotless skeletons ("ٮ", "ٯ", "ں", ...) followed by separate zero-width
dot glyphs, so plain text extraction loses them ("(cid:6293)"). We rebuild the letters from the embedded font's own
tables (cmap + GSUB give each glyph's skeleton letters, the dot glyphs' outlines tell how many dots and where),
then place each dot on the skeleton letter it sits above/below. Pure data from the file; no OCR.
"""
import io
import re
import unicodedata

try:
    from fontTools.pens.boundsPen import BoundsPen
    from fontTools.ttLib import TTFont
except Exception:                                                        # pragma: no cover
    TTFont = None

def decoder_for_page(reader, page_index, cache):
    """FontDecoder for the page's main embedded font (cached per font file); None if it can't be read."""
    if TTFont is None:
        return None
    try:
        fonts = reader.pages[page_index]["/Resources"]["/Font"]
        for key in fonts:
            fobj = fonts[key].get_object()
            if "/DescendantFonts" not in fobj:
                continue
            fd = fobj["/DescendantFonts"][0].get_object()["/FontDescriptor"].get_object()
            ff = fd.get("/FontFile2")
            if ff is None:
                continue
            ref = getattr(ff, "idnum", None) or id(ff)
            if ref not in cache:
                cache[ref] = FontDecoder(ff.get_object().get_data())
            dec = cache[ref]
            if len(dec.glyphs) > 3000:                           # the big text font, not a small symbol font
                return dec
    except Exception:
        return None
    return None


_ARABIC = re.compile(r"[؀-ۿݐ-ݿࢠ-ࣿﭐ-﷿ﹰ-﻿]")
_DOT_CHOICES = {            # skeleton -> {(side, count): letter}
    "ٮ": {("above", 1): "ن", ("above", 2): "ت", ("above", 3): "ث", ("below", 1): "ب", ("below", 2): "ي"},
    "ٯ": {("above", 1): "ف", ("above", 2): "ق"},
    "ں": {("above", 1): "ن"},
    "ى": {("below", 2): "ي"},
    "ر": {("above", 1): "ز"},
    "د": {("above", 1): "ذ"},
    "س": {("above", 3): "ش"},
    "ص": {("above", 1): "ض"},
    "ط": {("above", 1): "ظ"},
    "ع": {("above", 1): "غ"},
    "ح": {("above", 1): "خ", ("below", 1): "ج"},
    "ڡ": {("above", 1): "ف"},
}
_DEFAULT = {"ٮ": "ى", "ٯ": "ق", "ں": "ن"}      # skeleton with no dots (rare): closest real letter


class FontDecoder:
    def __init__(self, font_bytes: bytes):
        t = TTFont(io.BytesIO(font_bytes))
        self.glyphs = t.getGlyphOrder()
        self.cmap = t.getBestCmap()
        self.hmtx = t["hmtx"]
        gs = t.getGlyphSet()
        self._rev = {}
        for u, g in self.cmap.items():
            self._rev.setdefault(g, chr(u))
        self._single, self._lig = {}, {}
        gsub = t["GSUB"].table if "GSUB" in t else None
        for lk in (gsub.LookupList.Lookup if gsub else []):
            for st in lk.SubTable:
                lt = lk.LookupType
                if lt == 7:
                    st, lt = st.ExtSubTable, st.ExtSubTable.LookupType
                if lt == 1:
                    for a, b in st.mapping.items():
                        self._single.setdefault(b, a)
                elif lt == 3:
                    for a, al in st.alternates.items():
                        for b in al:
                            self._single.setdefault(b, a)
                elif lt == 4:
                    for first, ls in st.ligatures.items():
                        for lig in ls:
                            self._lig.setdefault(lig.LigGlyph, [first] + list(lig.Component))
        self._gs = gs
        self._dot = {}
        self._parts_cache = {}

    def _skeleton(self, name, depth=0):
        if name in self._rev:
            return self._rev[name]
        if depth > 6:
            return ""
        if name in self._single:
            return self._skeleton(self._single[name], depth + 1)
        if name in self._lig:
            return "".join(self._skeleton(c, depth + 1) for c in self._lig[name])
        return ""

    def parts(self, cid):
        """Skeleton letters of a glyph, with a relative width for each."""
        if cid in self._parts_cache:
            return self._parts_cache[cid]
        name = self.glyphs[cid] if cid < len(self.glyphs) else None
        raw = self._skeleton(name) if name else ""
        letters = [c for c in unicodedata.normalize("NFKC", raw) if _ARABIC.match(c) or c in "ٮٯں"]
        letters = [c for c in letters if not unicodedata.category(c).startswith("M")]
        if not letters and name and self.hmtx[name][0] > 0:
            # This registrar font ships no cmap/GSUB route for the kaf glyphs (only an empty placeholder), so any
            # visible glyph we cannot resolve is read as kaf - the only letter observed missing in practice.
            bp = BoundsPen(self._gs)
            self._gs[name].draw(bp)
            if bp.bounds:
                letters = ["ك"]
        widths = []
        for c in letters:
            g = self.cmap.get(ord(c))
            widths.append(max(self.hmtx[g][0], 200) if g else 600)
        self._parts_cache[cid] = (letters, widths)
        return letters, widths

    def dot_kind(self, cid):
        """('above'|'below', count) for a zero-width dot glyph, else None."""
        if cid in self._dot:
            return self._dot[cid]
        res = None
        name = self.glyphs[cid] if cid < len(self.glyphs) else None
        if name and self.hmtx[name][0] == 0 and not self._skeleton(name):
            bp = BoundsPen(self._gs)
            self._gs[name].draw(bp)
            if bp.bounds:
                x0, y0, x1, y1 = bp.bounds
                if y1 - y0 < 900 and x1 - x0 < 700:
                    width = x1 - x0
                    count = 3 if (y1 - y0) > 400 else (2 if width > 360 or self._contours(name) == 2 else 1)
                    count = self._contours(name) or count
                    res = ("above" if (y0 + y1) / 2 > 150 else "below", count)
        self._dot[cid] = res
        return res

    def _contours(self, name):
        try:
            return self._gs._glyfTable[name].numberOfContours      # noqa
        except Exception:
            return 0


def _cid_of(text):
    m = re.fullmatch(r"\(cid:(\d+)\)", text)
    return int(m.group(1)) if m else None


def decode_chars(chars, decoder):
    """chars: pdfplumber char dicts of ONE Arabic line (any order). -> text in reading order (logical)."""
    items = []                 # (x0, x1, letters[list], widths[list])
    marks = []                 # (x, kind)
    for c in chars:
        cid = _cid_of(c["text"])
        if cid is not None and decoder is not None:
            kind = decoder.dot_kind(cid)
            if kind:
                marks.append((c["x0"], kind))
                continue
            letters, widths = decoder.parts(cid)
            if letters:
                items.append([c["x0"], c["x1"], list(letters), widths])
            continue
        norm = unicodedata.normalize("NFKC", c["text"])
        letters = [ch for ch in norm if _ARABIC.match(ch) and not unicodedata.category(ch).startswith("M")]
        if letters:
            items.append([c["x0"], c["x1"], letters, [1] * len(letters)])
    # a mark goes to the letter of its glyph that can carry it; fewest-choice marks first so two-letter
    # clusters ("ن" + "ي") each get their own dots
    assign = {}
    for mx, (side, count) in marks:
        best = None
        for it in items:
            if it[0] - 2 <= mx <= it[1] + 2:
                best = it if best is None or abs((it[0] + it[1]) / 2 - mx) < abs((best[0] + best[1]) / 2 - mx) else best
        if best is not None:
            assign.setdefault(id(best), (best, []))[1].append((mx, side, count))
    for it, ms in assign.values():
        x0, x1, letters, widths = it
        total = float(sum(widths)) or 1.0
        used = set()
        def eligible(side, count):
            return [j for j, sk in enumerate(letters) if (side, count) in _DOT_CHOICES.get(sk, {}) and j not in used]
        for mx, side, count in sorted(ms, key=lambda m: len(eligible(m[1], m[2])) or 99):
            cand = eligible(side, count)
            if not cand:
                continue
            if len(cand) > 1:
                pos = (x1 - mx) / max(x1 - x0, 0.01) * total
                acc, idx = 0.0, len(letters) - 1
                for i, w in enumerate(widths):
                    acc += w
                    if pos <= acc:
                        idx = i
                        break
                j = min(cand, key=lambda c: abs(c - idx))
            else:
                j = cand[0]
            used.add(j)
            letters[j] = _DOT_CHOICES[letters[j]][(side, count)]
    out = []
    for x0, x1, letters, widths in sorted(items, key=lambda it: -(it[0] + it[1]) / 2):
        out.append("".join(_DEFAULT.get(ch, ch) for ch in letters))
    return out, sorted(items, key=lambda it: -(it[0] + it[1]) / 2)


# ------------------------------------------------------------------ names in a timetable cell
_TITLES = {                          # letters before the "/" -> (English title, staff role)
    "اد": ("Prof.", "doctor"), "امد": ("Assoc. Prof.", "doctor"), "د": ("Dr.", "doctor"),
    "م": ("Lecturer", "doctor"), "مم": ("Asst. Lecturer", "instructor"), "معيد": ("Teaching Assistant", "instructor"),
}


def _is_arabic_char(c):
    return bool(_ARABIC.match(c["text"])) or _cid_of(c["text"]) is not None


def cell_lines(chars, decoder):
    """chars: pdfplumber chars of one timetable cell. -> list of Arabic lines (logical order, spaces, '-', '/', '.')."""
    base = [c for c in chars if _is_arabic_char(c) and not (_cid_of(c["text"]) is not None and decoder is not None
                                                            and decoder.dot_kind(_cid_of(c["text"])))]
    if not base:
        return []
    base.sort(key=lambda c: c["top"])
    rows = []
    for c in base:
        if rows and abs(c["top"] - rows[-1][0]) <= 2.5:
            rows[-1][1].append(c)
        else:
            rows.append([c["top"], [c]])
    marks = [c for c in chars if _cid_of(c["text"]) is not None and decoder is not None and decoder.dot_kind(_cid_of(c["text"]))]
    lines = []
    for top, row in rows:
        xs0, xs1 = min(c["x0"] for c in row), max(c["x1"] for c in row)
        punct = [c for c in chars if c["text"] in ("-", "/", ".", " ") and abs(c["top"] - top) <= 2.5 and xs0 - 1 <= c["x0"] <= xs1 + 1
                 and c not in row]
        mine = [m for m in marks if -9 <= m["top"] - top <= 9 and xs0 - 3 <= m["x0"] <= xs1 + 3]
        # a mark belongs to the nearest line only
        mine = [m for m in mine if all(abs(m["top"] - top) <= abs(m["top"] - other[0]) for other in rows)]
        letters, items = decode_chars(row + mine, decoder)
        entries = [(it[0], it[1], "".join(_DEFAULT.get(ch, ch) for ch in it[2])) for it in items]
        entries += [(c["x0"], c["x1"], c["text"]) for c in punct]
        entries.sort(key=lambda e: -(e[0] + e[1]) / 2)
        out = "".join(txt for _, _, txt in entries)
        out = re.sub(r"\s+", " ", out).strip()
        lines.append(out)
    return lines


_TITLE_BODY = r"(?:[أاإ]\s?\.\s?)?(?:[مد]\s?\.?\s?){1,2}"
_TITLE_SLASH = re.compile(r"^\s*(" + _TITLE_BODY + r")\s*/\s*")
_TITLE_DOTS = re.compile(r"^\s*((?:[أاإ]\s?\.\s?)?(?:[مد]\s?\.\s?){1,2})(?=\S)")
_TITLE_DOTTED = r"(?:[أاإ]\s?\.\s?)?[مد]\s?\.\s?(?:[مد]\s?\.?\s?)?/"
_SPLIT = re.compile(r"\s+-\s*|\s*-\s+|(?<!\.)(?<!\.\s)(?=" + _TITLE_DOTTED + r")")


def split_people(lines):
    """Cell lines -> [{'ar': name, 'title': 'Dr.', 'role': 'doctor'|'instructor'}]. One person per title / line."""
    people = []
    for line in lines:
        for part in _SPLIT.split(re.sub(r"\s+", " ", line).strip()):
            part = part.strip()
            m = _TITLE_SLASH.match(part) or _TITLE_DOTS.match(part)
            raw = m.group(1) if m else ""
            name = part[m.end():] if m else part
            key = re.sub(r"[.\s]", "", raw).replace("أ", "ا").replace("إ", "ا")
            title, role = _TITLES.get(key, ("", "doctor"))
            name = name.strip(" ./-")
            if len(name) >= 3 and re.search(r"[؀-ۿ]", name):
                people.append({"ar": name, "title": title, "role": role})
    return people
