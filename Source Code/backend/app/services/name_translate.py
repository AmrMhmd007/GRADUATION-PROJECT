"""Arabic personal names -> the usual Egyptian English spelling (e.g. محمد -> Mohamed, يوسف -> Youssef).
A curated word list covers the names in AIU's timetables; anything unknown falls back to a letter-by-letter
transliteration so a new name still comes out readable (and is flagged `approx` for the admin to check)."""
import re

_W = """آدم Adam|آية Aya|أبو Abu|أبوليلة Abu Leila|أحمد Ahmed|أدهم Adham|أكرم Akram|أسامة Osama|أسماء Asmaa|أشرف Ashraf
أمنية Omnia|أميرة Amira|أنور Anwar|أيمن Ayman|إسكندر Iskandar|إسلام Islam|إنجي Engy|إيمان Eman|إيهاب Ehab|ابراهيم Ibrahim
الأشطوخي El-Ashtokhy|البرقي El-Borky|البكري El-Bakry|الثاني El-Thany|الجعيدي El-Gueidy|الجليل El-Galil|الجواد El-Gawad
الجوهري El-Gohary|الحضري El-Hodary|الخير El-Kheir|الدغيدي El-Deghedy|الكريم El-Karim|السعيد El-Said|السيد El-Sayed
الشرقاوي El-Sharkawy|الشريف El-Sherif|الشنيطي El-Shenety|الشيمي El-Shimy|العدوي El-Adawy|الغنيمي El-Ghonaimy
المعطي El-Moaty|المغربي El-Maghrabi|المنعم El-Moneim|النقيب El-Naqeeb|الهجان El-Haggan|الله Allah|اللطيف El-Latif
الحليم El-Halim|بيشوي Bishoy|تامر Tamer|جابر Gaber|جاهين Gahin|جمال Gamal|جمعة Gomaa|حاتم Hatem|حازم Hazem|حجازي Hegazy
حسام Hossam|حلا Hala|حمدي Hamdy|حميدو Hamido|خاطر Khater|خالد Khaled|خطاب Khattab|خليفة Khalifa|خليل Khalil|خميس Khamis
درويش Darwish|دياب Diab|رانيا Rania|ربيع Rabie|رزان Razan|رشا Rasha|روان Rawan|رونزا Ronza|رويدة Rowaida|رياض Riad
ريهام Reham|ريم Reem|ريمون Raymond|ريناد Rinad|زيان Zayan|سامي Samy|سعد Saad|سعيد Said|سليم Selim|سليمان Soliman|سمر Samar
سمير Samir|سندس Sondos|سهيلة Soheila|شحاتة Shehata|شروق Shorouk|شريف Sherif|شكري Shokry|شهد Shahd|شوقي Shawky|صابر Saber
صالح Saleh|صقر Saqr|صلاح Salah|طارق Tarek|طايل Tayel|عادل Adel|عباس Abbas|عبد Abdel|عبير Abeer|عزمي Azmy|عطالله Attallah
علا Ola|علوان Alwan|علي Ali|عمر Omar|عمرو Amr|عنتر Antar|عياد Ayad|فؤاد Fouad|فارس Fares|فاروق Farouk|فايد Fayed
فتحي Fathy|فرج Farag|فوزي Fawzy|قطب Qutb|كريم Karim|لميس Lamis|مجدي Magdy|محروس Mahrous|محسن Mohsen|محمد Mohamed
محمود Mahmoud|مدحت Medhat|مرداش Mardash|مريم Mariam|مسعود Masoud|مصطفي Mostafa|ملك Malak|منال Manal|منى Mona|مهدلي Mahdaly
مهند Mohannad|مي May|ميار Mayar|نبيل Nabil|نجاح Nagah|نجم Negm|ندي Nada|نرمين Nermine|نصيب Naseeb|نعيم Naeem|هاجر Hagar
هاني Hany|هبة Heba|هدير Hadeer|هشام Hesham|وئام Weam|وجيه Wagih|وسام Wesam|ياسر Yasser|يسر Yousr|يسري Yousry|يوسف Youssef
عبدالله Abdallah|عبدالمنعم Abdelmoneim|عبداللطيف Abdellatif|عبدالحليم Abdelhalim|عبدالكريم Abdelkarim|عبدالجليل Abdelgalil"""

_CHARS = {"ا": "a", "ب": "b", "ت": "t", "ث": "th", "ج": "g", "ح": "h", "خ": "kh", "د": "d", "ذ": "z", "ر": "r", "ز": "z",
          "س": "s", "ش": "sh", "ص": "s", "ض": "d", "ط": "t", "ظ": "z", "ع": "a", "غ": "gh", "ف": "f", "ق": "q", "ك": "k",
          "ل": "l", "م": "m", "ن": "n", "ه": "h", "و": "w", "ي": "y", "ى": "a", "ة": "a", "ء": "", "ئ": "e", "ؤ": "o"}


def norm(w: str) -> str:
    w = re.sub(r"[ً-ْـ]", "", w)
    return w.replace("أ", "ا").replace("إ", "ا").replace("آ", "ا").replace("ى", "ي").replace("ئ", "ي") \
            .replace("ؤ", "و").strip()


def _clean_key(w):
    return norm(w).replace("ي", "ي")


_DICT = {}
for item in _W.replace("\n", "|").split("|"):
    ar, en = item.strip().split(" ", 1)
    _DICT[norm(ar)] = en
# keep the original spelling distinctions that matter for normalisation collisions
_DICT[norm("مي")] = "May"
_DICT[norm("منى")] = "Mona"


def _fallback(word):
    w = norm(word)
    out = "".join(_CHARS.get(c, c) for c in w)
    return out.capitalize() if out else word


def _one(word):
    key = norm(word)
    if key in _DICT:
        return _DICT[key], True
    if key.startswith("ال") and key[2:] in _DICT:                   # a known name with the article added
        return "El-" + _DICT[key[2:]], True
    for i in range(2, len(key) - 1):                                # two words run together: "عمرحميدو"
        if key[:i] in _DICT and key[i:] in _DICT:
            return _DICT[key[:i]] + " " + _DICT[key[i:]], True
    if key.startswith("ال"):
        return "El-" + _fallback(key[2:]), False
    return _fallback(word), False


def to_english(arabic: str):
    """-> (english name, exact) ; exact is False when any word had to be transliterated by rule."""
    words = [w for w in re.split(r"\s+", arabic.strip()) if w]
    out, exact, i = [], True, 0
    while i < len(words):
        w = words[i]
        if norm(w) == "عبد" and i + 1 < len(words):
            nxt, ok = _one(words[i + 1])
            tail = re.sub(r"^El-", "", nxt)
            out.append("Abdallah" if tail == "Allah" else "Abdel" + tail.lower())
            exact = exact and ok
            i += 2
            continue
        en, ok = _one(w)
        out.append(en)
        exact = exact and ok
        i += 1
    return " ".join(out), exact
