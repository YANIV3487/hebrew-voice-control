# -*- coding: utf-8 -*-
"""
Hebrew voice control for Windows.

Portable folder: double-click start.bat.  Nothing to install.
With your own 64-bit Python instead (the tinyasr folder must be next to this file):
    python -m pip install sounddevice numpy rapidfuzz comtypes
    python voice.py

Hold Left Ctrl and speak.  Or tap it once (or click the talk button), speak,
and it stops by itself.
It says what it did, or what went wrong.  To close it, click the X on the left twice,
or say "סגור את העוזר" and then "כן".
Everything heard, and any error, is written to voice.log next to this file.
"""
import hashlib
import json
import logging
import os
import queue
import re
import signal
import subprocess
import sys
import threading
import time
import urllib.parse
from collections import deque

import numpy as np
from rapidfuzz import fuzz

VERSION = 13

# ============================== SETTINGS ==============================
# To change a setting on one PC, put it in settings.json next to this file, for
# example {"MUTE_WHILE_LISTENING": false}.  Updates replace this file, not that one.

# Speech models: TinyASR (the tinyasr folder) and every whisper.cpp model file
# (*.bin) in the models folder.  Switch with the model button or "החלף מודל".
SPEAK = True                # say what happened; False = only beeps
LISTENING_WORD = "מאזין"    # said when listening starts; "" = the chime
WORD_BOOST = 3.0            # push towards the command words; above 3.5 harms accuracy
ZIPFORMER_BOOST = 1.5       # the same for the Zipformer model
UPDATE_HOURS = 6            # how often to look for a new version
UPDATE_IDLE_MINUTES = 10    # install by itself after this long without use
TALK_KEY = 0xA2             # Left Ctrl.  Right Ctrl is 0xA3
MUTE_WHILE_LISTENING = True # silence music and videos while he speaks; False = never
CHIME_WHEN_LISTENING = True # a short sound when listening starts; False = no sound
MAX_SECONDS = 25            # longest single recording
SILENCE_TO_STOP = 1.3       # talk button: stop after this much silence
BAR_HEIGHT = 96             # at 100% scaling; grows with Windows scaling
MAGNIFIER_ZOOM = 200        # percent
BIG_CURSOR = 128            # pixels; normal is 32
MAX_NUMBERS = 150

# Spoken name -> words to look for in the installed program's name.
# If a program is not found, add a line here.
ALIASES = {
    "קיובייס": ["cubase"],
    "קובייס": ["cubase"],
    "קיובס": ["cubase"],
    "קובאס": ["cubase"],
    "ווינאמפ": ["winamp"],
    "וינאמפ": ["winamp"],
    "כרום": ["google chrome", "chrome"],
    "אדג'": ["microsoft edge"], "אג'": ["microsoft edge"], "אייג'": ["microsoft edge"],
    "ברייב": ["brave"], "בריי": ["brave"], "בריב": ["brave"], "ברייבי": ["brave"],
    "אודסיטי": ["audacity"], "ספוטיפיי": ["spotify"],
    "פיירפוקס": ["firefox"],
    "פנקס רשימות": ["notepad", "פנקס רשימות"],
    "נוטפד": ["notepad", "פנקס רשימות"],
    "מחשבון": ["calculator", "מחשבון"],
    "צייר": ["paint", "צייר"],
    "סייר הקבצים": ["file explorer", "סייר הקבצים"],
    "קבצים": ["file explorer", "סייר הקבצים"],
    "הגדרות": ["settings", "הגדרות"],
    "וורד": ["word"],
    "אקסל": ["excel"],
    "אאוטלוק": ["outlook"],
    "וואטסאפ": ["whatsapp"],
    "ווטסאפ": ["whatsapp"],
}

# Programs missing from the Start menu: English name -> full path.
EXTRA_APPS = {
    # "Winamp": r"C:\Program Files (x86)\Winamp\winamp.exe",
}

# Commands.  Each line: (ways to say it) -> keys, or "!name" for a function.
# These work everywhere.
GLOBAL = {
    ("מספרים", "הצג מספרים", "תראה מספרים"): "!numbers",
    ("הסתר מספרים", "הסתר", "סגור מספרים", "הורד מספרים", "מחק מספרים", "בטל", "ביטול", "תבטל"): "!cancel",
    ("הגדל", "תגדיל", "הגדל מסך", "הגדל תצוגה"): "!bigger",
    ("הקטן", "תקטין", "הקטן מסך", "הקטן תצוגה"): "!smaller",
    ("שמור", "תשמור"): "ctrl+s",
    ("אישור", "אנטר", "לחץ אנטר", "אשר"): "enter",
    ("אסקייפ", "צא", "לחץ אסקייפ"): "esc",
    ("בטל פעולה", "בטל פעולה אחרונה"): "ctrl+z",
    ("בצע שוב", "החזר פעולה"): "ctrl+y",
    ("העתק", "תעתיק"): "ctrl+c",
    ("הדבק", "תדביק"): "ctrl+v",
    ("גזור", "תגזור"): "ctrl+x",
    ("בחר הכל", "סמן הכל"): "ctrl+a",
    ("מחק", "תמחק"): "delete",
    ("מחק אחורה",): "backspace",
    ("טאב", "השדה הבא"): "tab",
    ("השדה הקודם",): "shift+tab",
    ("למעלה", "חץ למעלה"): "up",
    ("למטה", "חץ למטה"): "down",
    ("ימינה", "חץ ימינה"): "right",
    ("שמאלה", "חץ שמאלה"): "left",
    ("גלול למטה", "עמוד למטה"): "pagedown",
    ("גלול למעלה", "עמוד למעלה"): "pageup",
    ("חזור", "חזור אחורה"): "alt+left",
    ("שולחן עבודה", "הצג שולחן עבודה"): "win+d",
    ("החלף חלון", "חלון הבא"): "alt+tab",
    ("חלון מלא",): "win+up",
    ("סגור", "סגור חלון", "סגור תוכנה", "סגור תוכנית"): "!close_window",
    ("נגן", "תנגן", "פליי"): "mediaplay",
    ("עצור", "תעצור", "סטופ"): "mediastop",
    ("תפריט התחלה", "פתח תפריט התחלה", "תפריט התחל", "פתח תפריט התחל", "הצג תפריט התחלה",
     "סגור תפריט התחלה", "התחל",
     # Mishearings of the same
     "אתכם", "תפריט אתכם", "פתח תפריט אתכם"): "win",
    ("מזער חלון", "מזער"): "!minimize_window",
    ("נעל מחשב", "נעל מסך"): "win+l",
    ("צלם מסך", "צילום מסך"): "win+printscreen",
    ("מנהל המשימות", "פתח מנהל המשימות"): "ctrl+shift+esc",
    ("החלף שפה", "שנה שפה"): "win+space",
    ("לשונית חדשה", "פתח לשונית חדשה", "כרטיסייה חדשה", "פתח כרטיסייה חדשה"): "ctrl+t",
    ("סגור לשונית", "סגור כרטיסייה"): "ctrl+w",
    ("רענן", "רענן דף"): "f5",
    ("הדפס",): "ctrl+p",
    ("רווח", "לחץ רווח"): "space",
    ("מה השעה", "מה שעה"): "!time",
    ("מה התאריך", "איזה יום היום", "מה היום", "איזה תאריך היום", "מה התאריך היום"): "!date",
    ("החלף מודל", "מודל הבא"): "!next_model",
    ("התקן עדכון", "עדכן עכשיו", "עדכן את העוזר"): "!update",
    ("השווה מודלים", "השוואת מודלים"): "!compare",
    ("סגור את העוזר", "סגור עוזר קולי", "סגור את הסרגל", "סגור שליטה קולית",
     "סגור מסייע"): "!quit",
    ("השיר הבא",): "medianext",
    ("השיר הקודם",): "mediaprev",
}

# Extra commands for one program, used when its window is in front.  They win
# over the global ones.  The key is part of the program's .exe name.
# CHECK THESE in Cubase: Edit > Key Commands.  Written from memory.
PROGRAMS = {
    "cubase": {
        ("נגן", "תנגן", "פליי"): "numenter",
        ("עצור", "תעצור", "סטופ"): "num0",
        # The last ways are common mishearings of the first
        ("הקלט", "תקליט", "הקלטה", "הקלד"): "nummultiply",
        ("חזור להתחלה", "להתחלה"): "numdecimal",
        ("לופ", "הפעל לופ", "סייקל"): "numdivide",
        ("מטרונום", "קליק"): "c",
        ("מיקסר", "פתח מיקסר"): "f3",
        ("השתק ערוץ",): "m",
        ("סולו",): "s",
        ("התקרב", "זום פנימה"): "h",
        ("התרחק", "זום החוצה"): "g",
        ("בצע שוב", "החזר פעולה"): "ctrl+shift+z",
    },
}

# "Open ..." for folders and web sites.
FOLDERS = {"הורדות": "shell:Downloads", "מסמכים": "shell:Personal",
           "תמונות": "shell:My Pictures", "מוזיקה": "shell:My Music",
           "סרטונים": "shell:My Video", "המחשב": "shell:MyComputerFolder",
           "סל מיחזור": "shell:RecycleBinFolder", "לוח הבקרה": "shell:ControlPanelFolder",
           "קונטרול פאנל": "shell:ControlPanelFolder", "Control Panel": "shell:ControlPanelFolder",
           "CTRL פאנל": "shell:ControlPanelFolder"}
BROWSER = "https://www.google.com"      # opens in the browser that Windows uses
SITES = {"דפדפן": BROWSER, "בראוזר": BROWSER, "יוטיוב": "https://www.youtube.com", "גוגל": BROWSER,
         "אינטרנט": BROWSER, "ג'ימייל": "https://mail.google.com",
         "פייסבוק": "https://www.facebook.com", "ויקיפדיה": "https://he.wikipedia.org",
         "וואטסאפ": "https://web.whatsapp.com"}

# "Search ... in ...": the ways to say the place -> address, {} is what to search
SEARCH_IN = {
    ("ספוטיפיי", "ספוטיפי", "spotify"): "spotify:search:{}",
    ("יוטיוב", "youtube"): "https://www.youtube.com/results?search_query={}",
    ("גוגל", "google"): "https://www.google.com/search?q={}",
    ("ויקיפדיה", "wikipedia"): "https://he.wikipedia.org/w/index.php?search={}",
}

# Foreign names the way the Hebrew models write them -> the real name
NAMES = {
    "אבי רוד": "Abbey Road", "אבי ראוד": "Abbey Road", "אביי רוד": "Abbey Road",
    "abyroad": "Abbey Road", "abby road": "Abbey Road", "everyroad": "Abbey Road",
    "ביטלס": "The Beatles", "הביטלס": "The Beatles",
}

# Never run these on a "close enough" match, only on an exact one.
NO_WINDOW = ("win", "media", "alt+tab", "ctrl+shift+esc")
EXACT_ONLY = ("!quit", "!close_window", "!minimize_window", "delete", "ctrl+w", "win+l")

# "Save as" shortcut by program; everything else uses the default.
SAVE_AS_DEFAULT = "ctrl+shift+s"
SAVE_AS = {"winword": "f12", "excel": "f12", "powerpnt": "f12",
           "chrome": "ctrl+s", "msedge": "ctrl+s", "firefox": "ctrl+s"}

HERE = os.path.dirname(os.path.abspath(__file__))


def load_settings():
    try:
        with open(os.path.join(HERE, "settings.json"), encoding="utf-8-sig") as f:
            own = json.load(f)
        for name, value in own.items():
            old = globals().get(name)
            if not name.isupper() or old is None:
                print("settings.json: unknown setting", name)
            elif isinstance(old, dict):
                old.update(value)
            else:
                globals()[name] = value
    except FileNotFoundError:
        pass
    except Exception as e:
        print("settings.json was ignored:", e)


load_settings()

OPEN_VERBS = ["פתח", "תפתח", "תפתחי", "הפעל", "תפעיל", "תפעילי", "הרץ", "תריץ", "לפתוח", "להפעיל"]
CLICK_VERBS = ["לחץ", "תלחץ", "לחצי", "ללחוץ", "לחיצה", "הקש", "קליק"]
TYPE_VERBS = ["הקלד", "תקליד", "כתוב", "תכתוב"]
SEARCH_VERBS = ["חפש", "תחפש", "חיפוש", "לחפש"]
PLAY_VERBS = ["נגן", "תנגן", "תנגני", "לנגן", "השמע", "תשמיע", "תשמיעי"]
# First words that are heard wrongly -> what was said
MISHEARD_START = {"אף אל": "הפעל", "אפעל": "הפעל", "שטח": "פתח"}
POLITE = ["בבקשה", "אנא", "נא"]

# ========================= TEXT UNDERSTANDING =========================

FINALS = str.maketrans("ךםןףץ", "כמנפצ")


def norm(text):
    """Lower case, no vowel points or punctuation, no final letter forms."""
    text = re.sub(r"[\u0591-\u05bd\u05bf-\u05c7\u200e\u200f]", "", text.lower())
    text = re.sub(r"[\"'`׳״’‘“”]", "", text)
    text = re.sub(r"[^\w\s+]", " ", text).replace("_", " ")
    return " ".join(text.translate(FINALS).split())


def _nset(words):
    return {norm(w) for w in words}


OPEN_N, CLICK_N, TYPE_N, SEARCH_N, PLAY_N, POLITE_N = map(
    _nset, (OPEN_VERBS, CLICK_VERBS, TYPE_VERBS, SEARCH_VERBS, PLAY_VERBS, POLITE))
RECORD_N = norm("הקלט")

_UNITS = {}
for _i, _names in enumerate([
        "אפס", "אחת אחד", "שתיים שתים שניים שנים שתי שני", "שלוש שלושה",
        "ארבע ארבעה", "חמש חמישה חמשה", "שש שישה ששה", "שבע שבעה",
        "שמונה", "תשע תשעה"]):
    for _n in _names.split():
        _UNITS[norm(_n)] = _i
_TENS = {norm(n): v for n, v in {
    "עשרים": 20, "שלושים": 30, "ארבעים": 40, "חמישים": 50, "שישים": 60,
    "שבעים": 70, "שמונים": 80, "תשעים": 90}.items()}
_TEN = _nset(["עשר", "עשרה"])


def parse_number(text):
    """'7', 'שבע', 'עשרים ושלוש', 'מאה וחמש' -> int, otherwise None."""
    words = norm(text).split()
    if not words:
        return None
    if len(words) == 1 and words[0].isdecimal():
        return int(words[0])
    total, last = 0, None       # last = kind of the previous word
    for w in words:
        known = w in _UNITS or w in _TENS or w in _TEN or w in ("מאה", "מאתיים", "מאתימ")
        if not known and w.startswith("ו") and last:
            w = w[1:]
        if w == "מאה" and last is None:
            total, last = 100, "hundred"
        elif norm(w) in ("מאתיימ", "מאתימ") and last is None:
            total, last = 200, "hundred"
        elif w in _TENS and last in (None, "hundred"):
            total, last = total + _TENS[w], "tens"
        elif w in _TEN and last in (None, "hundred", "unit"):
            total, last = total + 10, "ten"
        elif w in _UNITS and last in (None, "hundred", "tens"):
            total, last = total + _UNITS[w], "unit"
        else:
            return None
    return total


# Every way to say a verb -> the way it is written in the tables
_VERBS = {}
for _line in """
פתח תפתח תפתחי פתחי לפתוח | הפעל תפעיל תפעילי הפעילי להפעיל | סגור תסגור תסגרי סגרי לסגור
שמור תשמור תשמרי לשמור | הגדל תגדיל תגדילי להגדיל | הקטן תקטין תקטיני להקטין
הגבר הגברת הגברה הגביר תגביר תגבירי הגבירי להגביר הרם תרים תרימי להרים העלה תעלה תעלי להעלות חזק תחזק
הנמך הנמכת הנמכה תנמיך תנמיכי להנמיך הורד תוריד תורידי הורידי להוריד החלש תחליש להחליש
שים תשים תשימי לשים קבע תקבע לקבוע שנה תשנה לשנות כוון תכוון לכוון
העתק תעתיק תעתיקי להעתיק | הדבק תדביק תדביקי להדביק | גזור תגזור לגזור | מחק תמחק תמחקי למחוק
בחר תבחר תבחרי לבחור סמן תסמן לסמן | גלול תגלול תגללי לגלול | חזור תחזור תחזרי לחזור
הצג תציג תציגי להציג תראה תראי הראה להראות | השתק תשתיק תשתיקי להשתיק
נגן תנגן תנגני לנגן | עצור תעצור תעצרי לעצור | הקלט תקליט תקליטי להקליט
בטל תבטל תבטלי לבטל | מזער תמזער למזער | החלף תחליף תחליפי להחליף | נעל תנעל לנעול
צלם תצלם תצלמי לצלם | רענן תרענן לרענן | הדפס תדפיס תדפיסי להדפיס
הסתר תסתיר להסתיר | בצע תבצע לבצע | החזר תחזיר להחזיר
""".strip().replace("\n", "|").split("|"):
    for _w in _line.split():
        _VERBS[norm(_w)] = norm(_line.split()[0])
_FILLER = _nset("את לי בבקשה נא אנא של שלי עכשיו בשבילי".split())
_LEAD = _nset("אני רוצה תוכל תוכלי אפשר אתה את יכול יכולה בוא אז אוקיי טוב היי צריך".split())
_VOLUME = _nset("ווליום וליום עוצמה עוצמת קול שמע סאונד צליל רמקול רמקולים".split())
ALL_VERBS = set(_VERBS) | OPEN_N | CLICK_N | TYPE_N | SEARCH_N | PLAY_N


def canon(text):
    """Different ways to say the same command -> one form."""
    out = []
    for w in norm(text).split():
        if w in _FILLER:
            continue
        if not out and w in _VERBS:
            w = _VERBS[w]
        elif w.startswith("ה") and len(w) > 3:
            w = w.lstrip("ה") or w
        out.append(w)
    return " ".join(out)


def parse_volume(spoken):
    """'הגבר ווליומ ל 60' -> ('set', 60).  ('change', -10), ('mute', True)..."""
    close = {"שישי": "60", "שישית": "60", "שלישי": "30", "רביעי": "40", "חמישי": "50"}
    words = []
    for w in canon(spoken).split():
        if w not in _VOLUME and len(w) >= 5 and fuzz.ratio(w, norm("ווליום")) >= 75:
            w = norm("ווליום")                      # "בוליום"
        words.append(close.get(w, w))
    if not words:
        return None
    up, down = norm("הגבר"), norm("הנמך")
    named = any(w in _VOLUME for w in words)
    verb = words[0]
    if verb == norm("הגדל") and named:
        verb = up
    elif verb == norm("הקטן") and named:
        verb = down
    if verb == norm("השתק") and (named or len(words) == 1):
        return ("mute", True)
    if verb == norm("בטל") and words[1:] in ([norm("השתקה")], [norm("שתקה")], [norm("השתק")]):
        return ("mute", False)
    if not named and verb not in (up, down):
        return None
    skip = _nset("הוא היא אחוז אחוזים עד קצת טיפה עוד יותר מערכת מחשב".split())
    rest = [w for i, w in enumerate(words)
            if w not in _VOLUME and w not in skip and not (i == 0 and w in _VERBS)]
    if not rest:
        if verb in (up, down):
            return ("change", 10 if verb == up else -10)
        return None
    full = {norm("מקסימום"): 100, norm("מלא"): 100, norm("מלאה"): 100, norm("חצי"): 50,
            norm("מינימום"): 0}
    prefix, tail = "", rest
    if rest[0] in ("ל", "ב", norm("על")):
        prefix, tail = rest[0], rest[1:]
    elif parse_number(rest[0]) is None and rest[0] not in full and rest[0][0] in "לב":
        prefix, tail = rest[0][0], [rest[0][1:]] + rest[1:]
    n = full.get(" ".join(tail))
    if n is None:
        n = parse_number(" ".join(tail))
    if n is None or n > 100:
        return None
    if prefix == "ב" and verb in (up, down):
        return ("change", n if verb == up else -n)
    return ("set", n)


def lookup(table, spoken, fuzzy=True):
    """Same command in other words first.  Then a close, unambiguous match."""
    spoken = canon(spoken)
    for phrases, action in table.items():
        if any(spoken == canon(p) for p in phrases):
            return action
    if not fuzzy or len(spoken) < 6:
        return None
    best = {}
    for phrases, action in table.items():
        best[action] = max([fuzz.ratio(spoken, canon(p)) for p in phrases] + [best.get(action, 0)])
    ranked = sorted(best.items(), key=lambda kv: -kv[1])
    if ranked[0][1] >= 82 and ranked[0][0] not in EXACT_ONLY and (
            len(ranked) < 2 or ranked[0][1] - ranked[1][1] >= 6):
        return ranked[0][0]
    return None


SPOTIFY = "spotify:search:{}"
GOOGLE = "https://www.google.com/search?q={}"


def search_place(text):
    """'אבי רוד ב-Spotify' -> ('אבי רוד', address).  The address is None without a place."""
    words = text.split()
    for at_end in (True, False):
        for size in (1, 2):                     # "בספוטיפיי", "ב spotify"
            if len(words) <= size:
                continue
            part = norm(" ".join(words[-size:] if at_end else words[:size]).replace("-", " "))
            if not part.startswith("ב"):
                continue
            part = part[1:].strip()
            for names, address in SEARCH_IN.items():
                if any(fuzz.ratio(part, norm(n)) >= 85 for n in names):
                    left = words[:-size] if at_end else words[size:]
                    return real_name(" ".join(left)), address
    return real_name(text), None


def real_name(text):
    text = re.sub(r"^(?:את|של)\s+", "", text.strip(" .,!?"))
    text = re.sub(r"^ה?(?:אלבום|שיר|להקה|זמר|זמרת)\s+(?:של\s+)?(?=\S)", "", text)
    names = {norm(k): v for k, v in NAMES.items()}
    return names.get(norm(text), text)


def parse(text, exe="", numbers_shown=False):
    """Like parse_one.  When extra sentences were heard, uses the first that is a command."""
    whole = parse_one(text, exe, numbers_shown)
    parts = [x for x in re.split(r"[.?!]+(?:\s+|$)", text) if norm(x)]
    if len(parts) > 1 and (whole is None or whole[0] in ("open", "close", "minimize")):
        for part in parts:
            found = parse_one(part, exe, numbers_shown)
            if found:
                return found
    return whole


def parse_one(text, exe="", numbers_shown=False):
    """Turn what was heard into (kind, value), or None if not understood."""
    raw = text.strip().strip(".,!?\"' ").split()
    while raw and norm(raw[0]) in POLITE_N:
        raw.pop(0)
    while raw and norm(raw[-1]) in POLITE_N:
        raw.pop()
    # A stand-alone punctuation mark must not shift the words
    raw = [w for w in raw if norm(w)]
    for size in (2, 1):
        start = norm(" ".join(raw[:size]))
        said = next((v for k, v in MISHEARD_START.items() if norm(k) == start), None)
        if said and len(raw) > size:
            raw = [said] + raw[size:]
            break
    # "אני רוצה לפתוח ..." -> "לפתוח ..."
    lead = 0
    while lead < len(raw) and norm(raw[lead]) in _LEAD:
        lead += 1
    if 0 < lead < len(raw) and norm(raw[lead]) in ALL_VERBS:
        raw = raw[lead:]
    if not raw:
        return None
    spoken = norm(" ".join(raw))
    first = norm(raw[0])
    rest = " ".join(raw[1:]).strip()
    prog = next((name for name in PROGRAMS if name in exe.lower()), None)

    if prog:
        action = lookup(PROGRAMS[prog], spoken)
        if action:
            return ("do", action)

    # Phrases that take free text come before fuzzy matching
    m = re.match(r"^(?:שמור|תשמור|שמירה)\s+בשם\s+(.+)$", " ".join(raw))
    if m:
        return ("save_as", m.group(1).strip(" .,!?\"'"))
    if spoken in _nset(["שמור בשם", "שמירה בשם"]):
        return ("do", "!save_dialog")
    if first in TYPE_N and rest:
        return ("type", rest)
    if first == RECORD_N and rest and not prog:     # misheard "הקלד"
        return ("type", rest)
    if first in SEARCH_N and rest:
        what, address = search_place(rest)
        if not address and "spotify" in exe.lower():
            address = SPOTIFY
        return ("search", (what, address or GOOGLE))
    if first in PLAY_N and rest and not prog:
        what, address = search_place(rest)
        return ("play", (what, address or SPOTIFY))
    m = re.match(r"^(?:מה |איך )?(?:מזג ה?אוויר)\b(.*)$", " ".join(raw).strip(" ?."))
    if m:
        return ("search", ("מזג האוויר" + m.group(1), GOOGLE))

    # "לחץ שבע", "לחץ על מספר 7", "לחיצה כפולה 7", "קליק ימני 7"
    words = spoken.split()
    if words[0] in CLICK_N:
        button, tail = "left", words[1:]
        while tail and tail[0] in _nset(["על", "מספר", "כפולה", "כפול", "פעמיים", "ימני", "ימנית"]):
            w = tail.pop(0)
            if w in _nset(["כפולה", "כפול", "פעמיים"]):
                button = "double"
            elif w in _nset(["ימני", "ימנית"]):
                button = "right"
        n = parse_number(" ".join(tail))
        if n is not None:
            return ("click", (n, button))
    if numbers_shown:
        n = parse_number(re.sub("^מספר ", "", spoken))
        if n is not None:
            return ("click", (n, "left"))

    volume = parse_volume(spoken)
    if volume:
        return ("volume", volume)
    # "Open ..." must not be guessed before the installed programs are checked
    opening = first in OPEN_N and rest
    action = lookup(GLOBAL, spoken, fuzzy=not opening)
    if action:
        return ("do", action)
    if opening:
        return ("open", rest)
    verb = _VERBS.get(first)
    if rest and verb == norm("סגור"):
        return ("close", rest)
    if rest and verb == norm("מזער"):
        return ("minimize", rest)
    return None


def bare_name(heard, apps):
    """A program or place said without "open".  (name, sure) or None."""
    if len(norm(heard).split()) > 4:
        return None
    if find_place(heard):
        return heard, True
    found = find_app(heard, apps)
    if not found:
        return None
    said, name = norm(heard), norm(found[0])
    if said == name or any(said == norm(a) for a in ALIASES):
        return heard, True
    # Only the sound is the same: worth asking, not worth guessing
    sound = skeleton(said).replace(" ", "")
    if len(sound) >= 3 and sound == skeleton(name).replace(" ", ""):
        return found[0], False
    return None


def find_place(name):
    """A folder or a web site by its Hebrew name."""
    c = re.sub("^(?:תיקיית|תיקית|תיקייה|תיקיה|אתר) ", "", canon(name))
    for table in (FOLDERS, SITES):
        for k, target in table.items():
            if c == canon(k) or (len(c) >= 5 and fuzz.ratio(c, canon(k)) >= 84):
                return k, target
    return None


# ------------------ matching Hebrew names to programs ------------------

_HEB = {"א": "", "ב": "b", "ג": "g", "ד": "d", "ה": "", "ו": "", "ז": "s", "ח": "k",
        "ט": "t", "י": "", "כ": "k", "ל": "l", "מ": "m", "נ": "n", "ס": "s", "ע": "",
        "פ": "p", "צ": "s", "ק": "k", "ר": "r", "ש": "s", "ת": "t"}
_ENG = {"f": "p", "v": "b", "w": "b", "q": "k", "x": "ks", "z": "s", "j": "g", "c": "k",
        "a": "", "e": "", "i": "", "o": "", "u": "", "y": "", "h": ""}


def skeleton(text):
    """Rough consonant sound, the same for Hebrew and English spelling."""
    out = []
    for w in norm(text).split():
        w = re.sub("^ו+|וו", "b", w)
        w = w.replace("tion", "sn").replace("sh", "s").replace("ph", "p").replace("ck", "k")
        w = re.sub("c(?=[eiy])", "s", w)
        s = "".join(_HEB.get(ch, _ENG.get(ch, ch)) for ch in w)
        out.append(re.sub(r"([a-z])\1+", r"\1", s))
    return " ".join(x for x in out if x)


SKIP_APPS = re.compile(r"uninstall|remove |readme|help|manual|release notes|website|license|"
                       r"הסרת|הסר ", re.I)


def find_app(spoken, apps):
    """Best (name, target) in apps for a spoken Hebrew name, or None."""
    name = re.sub("^(?:(?:לי|את|בבקשה) )+", "", norm(spoken))
    name = re.sub("^(?:את )?(?:ה?תוכנת |ה?תוכנה |ה?תוכנית )?(?:ה?תוכנה )?", "", name)
    digits = re.findall(r"\d+", name)
    base = " ".join(re.sub(r"\d+", " ", name).split()) or name
    if not base:
        return None
    wanted = []
    for alias, targets in ALIASES.items():
        a = norm(alias)
        if base in (a, "ה" + a) or (len(a) >= 5 and fuzz.ratio(base, a) >= 88):
            wanted = targets
            break
    sk = skeleton(base)
    best = None
    for app, target in apps:
        if SKIP_APPS.search(app):
            continue
        n = norm(app)
        score = 0
        for i, t in enumerate(wanted):
            t = norm(t)
            if n == t:
                score = max(score, 200 - i * 10)
            elif re.search(r"\b" + re.escape(t) + r"\b", n):
                score = max(score, 195 - i * 10)
        if not score:
            score = fuzz.ratio(base, n)
            if len(base) >= 3 and re.search(r"\b" + re.escape(base) + r"\b", n):
                score = max(score, 95)
            if len(sk.replace(" ", "")) >= 3:
                parts = skeleton(app).split()
                span = len(sk.split())
                for i in range(len(parts)):
                    for size in {1, span}:
                        part = "".join(parts[i:i + size])
                        score = max(score, fuzz.ratio(sk.replace(" ", ""), part) - 2)
        if score < 85:
            continue
        score += 5 * sum(d in re.findall(r"\d+", n) for d in digits)
        version = max([int(d) for d in re.findall(r"\d+", n)] or [0])
        rank = (score, -len(re.sub(r"[\d. ]", "", n)), version)
        if best is None or rank > best[0]:
            best = (rank, app, target)
    return best and (best[1], best[2])


def clean_filename(name):
    name = re.sub(r'[\\/:*?"<>|\r\n\t]', " ", name)
    return " ".join(name.split()).strip(" .")[:120]


# ================================ AUDIO ===============================

RATE = 16000


class Recorder:
    """Keeps the microphone open so that the first syllable is never cut.
    Outside a recording only the last 0.3 seconds are held, in memory."""

    def __init__(self):
        self.lock = threading.Lock()
        self.stream = None
        self.rate = RATE
        self.pre = deque()
        self.chunks = []
        self.on = False
        self.started = self.last_loud = 0.0
        self.spoke = False
        self.noise = 0.003
        self.deaf_until = 0.0           # our own chime is not speech

    def open(self):
        import sounddevice as sd
        if self.stream is not None:
            if self.stream.active:
                return
            try:
                self.stream.close()
            except Exception:
                pass
            self.stream = None
        try:
            stream = sd.InputStream(samplerate=RATE, channels=1, dtype="float32",
                                    blocksize=RATE // 20, callback=self._callback)
            self.rate = RATE
        except sd.PortAudioError:       # microphone refuses 16 kHz
            self.rate = int(sd.query_devices(kind="input")["default_samplerate"])
            stream = sd.InputStream(samplerate=self.rate, channels=1, dtype="float32",
                                    blocksize=self.rate // 20, callback=self._callback)
        stream.start()
        self.stream = stream

    def _callback(self, data, frames, when, status):
        block = data[:, 0].copy()
        level = float(np.sqrt(np.mean(block ** 2)))
        now = time.monotonic()
        with self.lock:
            if self.on:
                self.chunks.append(block)
                # Background sound that was just muted must not raise the bar
                loud = max(0.008, min(self.noise * 3, 0.03 if MUTE_WHILE_LISTENING else 1))
                if level > loud and now > self.deaf_until:
                    self.last_loud, self.spoke = now, True
            else:
                self.noise = 0.95 * self.noise + 0.05 * min(level, 0.05)
                self.pre.append(block)
                while len(self.pre) > 6:
                    self.pre.popleft()

    def start(self):
        self.open()
        with self.lock:
            self.chunks = list(self.pre)
            self.pre.clear()
            self.started = self.last_loud = time.monotonic()
            self.spoke = False
            self.deaf_until = 0.0
            self.on = True

    def stop(self):
        with self.lock:
            self.on = False
            chunks, self.chunks = self.chunks, []
        if not chunks:
            return np.zeros(0, dtype="float32")
        audio = np.concatenate(chunks)
        if self.rate != RATE:
            n = int(len(audio) * RATE / self.rate)
            audio = np.interp(np.linspace(0, len(audio) - 1, n), np.arange(len(audio)), audio)
        return audio.astype("float32")

    def close(self):
        if self.stream is not None:
            self.stream.close()


def make_chime():
    """Two soft rising notes, as a WAV file in memory."""
    parts = []
    for freq, secs in ((660, 0.06), (990, 0.09)):
        t = np.arange(int(44100 * secs)) / 44100
        fade = np.minimum(1, np.minimum(t, secs - t) / 0.012)
        parts.append(0.25 * fade * np.sin(2 * np.pi * freq * t))
    return make_wav(np.concatenate(parts) * 32767, 44100)


# =============================== SPEECH ===============================
# The Hebrew phrases were recorded by a computer voice into models/speech.npz
# (tools/make_speech.py).  Names in English are said by a voice of Windows.

PHRASES = """
מאזין|מוכן|בוצע|מפעיל|פותח|סוגר|מחפש|לפתוח|מודל|עוצמה|השעה|היום|שגיאה|בסדר|בדיוק|מושתק|השמע פועל
אמור כן או לא|לסגור? אמור כן או לא|העוזר נשאר פתוח|אמור לחץ ואת המספר|יש שאלה על המסך
הגרסה הכי חדשה כבר מותקנת|מתקין עדכון|המיקרופון לא עובד|לא נמצא מיקרופון
לא שמעתי|לא הבנתי|המיקרופון חלש מדי|Windows חסם את הפעולה|שחרר את מקש הדיבור|אין חלון פתוח
לא הצלחתי לעבור לחלון|לא מצאתי כפתורים בחלון|חלון השמירה לא נפתח|לא שמעתי שם|חלון השמירה נסגר
התוכנה לא פתוחה|אין חלון לסגור|אי אפשר לסגור את החלון|עדכונים לא מוגדרים|לא הצלחתי לבדוק עדכונים
מותקן רק מודל אחד|קודם אמור משהו|לא מצאתי תוכנה|קודם אמור מספרים|אין מספר כזה
יום ראשון|יום שני|יום שלישי|יום רביעי|יום חמישי|יום שישי|שבת
בינואר|בפברואר|במרץ|באפריל|במאי|ביוני|ביולי|באוגוסט|בספטמבר|באוקטובר|בנובמבר|בדצמבר
""".strip().replace("\n", "|").split("|")
SPEECH_RATE = 22050


def recorded_phrases():
    """Everything that speech.npz should hold.  '7' is a number, 'ו7' the minutes
    after an hour, 'ה7' a day of the month."""
    names = [spoken_name(n) for n in ALIASES] + [place_name(k) for k in (*FOLDERS, *SITES)]
    return list(dict.fromkeys(
        PHRASES + names + ["TinyASR", "Zipformer"] + [str(i) for i in range(101)] +
        [f"ו{i}" for i in range(1, 60)] + [f"ה{i}" for i in range(1, 32)]))


def spoken_name(app):
    """'Microsoft Edge' -> 'אדג\'', if it has a Hebrew name."""
    n = norm(app)
    for alias, targets in ALIASES.items():
        if n == norm(alias) or any(re.search(rf"\b{re.escape(norm(t))}\b", n) for t in targets):
            wanted = targets[0]
            return next(a for a, t in ALIASES.items() if t[0] == wanted)
    return app


def place_name(key):
    """The first name of the same folder or site."""
    for table in (FOLDERS, SITES):
        if key in table:
            return next(k for k, target in table.items() if target == table[key])
    return key


def speech_parts(text, known):
    """'מפעיל Audacity' -> [('clip', 'מפעיל'), ('voice', 'Audacity')], longest clips first."""
    keys = {norm(k): k for k in known}
    words, parts = text.split(), []
    while words:
        for size in range(len(words), 0, -1):
            key = keys.get(norm(" ".join(words[:size])))
            if key:
                parts.append(("clip", key))
                words = words[size:]
                break
        else:
            if parts and parts[-1][0] == "voice":
                parts[-1] = ("voice", parts[-1][1] + " " + words.pop(0))
            else:
                parts.append(("voice", words.pop(0)))
    return [p for p in parts if norm(p[1])]


def without_our_word(heard):
    """The microphone may also hear the PC say that it is listening."""
    words = heard.split()
    if words and fuzz.ratio(norm(words[0]), norm(LISTENING_WORD)) >= 80:
        return " ".join(words[1:])
    return heard


def make_wav(samples, rate):
    import io
    import wave
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(samples.astype("<i2").tobytes())
    return buf.getvalue()


class Talker(threading.Thread):
    """Says the results aloud, by itself so that nothing waits for it."""

    def __init__(self, sound):
        super().__init__(daemon=True)
        self.sound = sound
        self.queue = queue.Queue()
        self.turn = 0                       # a newer one makes older speech stale
        self.voices = {}
        self.clips = {}
        path = os.path.join(HERE, "models", "speech.npz")
        try:
            with np.load(path) as f:
                self.clips = {k: f[k] for k in f.files}
        except Exception as e:
            logging.warning("No recorded phrases, so only beeps: %s", e)
        if SPEAK and LISTENING_WORD in self.clips:
            sound.chime = make_wav(self.clips[LISTENING_WORD], SPEECH_RATE)
            sound.says_word = True
        self.start()

    def say(self, text):
        self.turn += 1
        self.queue.put((self.turn, text))

    def stop(self):
        self.turn += 1
        winsound.PlaySound(None, 0)

    def run(self):
        import comtypes
        try:
            comtypes.CoInitializeEx(0)
        except OSError:
            pass
        folder = os.path.join(os.environ["LOCALAPPDATA"], "HebrewVoice")
        if SPEAK:
            try:
                self.find_voices()
            except Exception as e:
                logging.warning("No Windows voices: %s", e)
        while True:
            turn, text = self.queue.get()
            if turn != self.turn:
                continue
            try:
                samples = self.samples(text)
                self.sound.normal.wait(1)           # not while the PC is muted
                if turn != self.turn or not len(samples):
                    continue
                winsound.PlaySound(None, 0)
                path = os.path.join(folder, f"speech{turn % 2}.wav")
                with open(path, "wb") as f:
                    f.write(make_wav(samples, SPEECH_RATE))
                if turn == self.turn:
                    winsound.PlaySound(path, winsound.SND_FILENAME | winsound.SND_ASYNC |
                                       winsound.SND_NODEFAULT)
            except Exception:
                logging.exception("Could not say %r", text)

    def samples(self, text):
        out = []
        for kind, part in speech_parts(text, self.clips):
            if kind == "clip":
                out.append(self.clips[part])
            else:
                try:
                    out.append(self.windows_voice(part))
                except Exception as e:
                    logging.warning("No Windows voice for %r: %s", part, e)
            out.append(np.zeros(SPEECH_RATE // 20, dtype="<i2"))
        return np.concatenate(out) if out else np.zeros(0, dtype="<i2")

    def find_voices(self):
        """One voice for each language: {language code: voice}."""
        from comtypes.client import CreateObject
        found = []
        try:                                    # the newer kind, for example Hebrew "Asaf"
            c = CreateObject("SAPI.SpObjectTokenCategory")
            c.SetId(r"HKEY_LOCAL_MACHINE\SOFTWARE\Microsoft\Speech_OneCore\Voices", False)
            found += list(c.EnumerateTokens())
        except Exception as e:
            logging.info("No OneCore voices: %s", e)
        found += list(CreateObject("SAPI.SpVoice").GetVoices())     # these replace them
        self.voices = {}
        for t in found:
            code = int(t.GetAttribute("Language").split(";")[0], 16) & 0x3FF
            self.voices[code] = t
        logging.info("Windows voices: %s", [t.GetDescription() for t in self.voices.values()])

    def windows_voice(self, text):
        """Said by an installed voice of that language; nothing if there is none."""
        import wave
        from comtypes.client import CreateObject
        token = self.voices.get(0x0D if re.search("[א-ת]", text) else 0x09)
        if token is None:
            return np.zeros(0, dtype="<i2")
        path = os.path.join(os.environ["LOCALAPPDATA"], "HebrewVoice", "name.wav")
        voice, stream = CreateObject("SAPI.SpVoice"), CreateObject("SAPI.SpFileStream")
        stream.Open(path, 3)                    # 3 = create for writing
        try:
            voice.Voice = token
            voice.AudioOutputStream = stream
            voice.Speak(text)
        finally:
            stream.Close()
        with wave.open(path) as w:
            rate = w.getframerate()
            data = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2")
        if rate != SPEECH_RATE:
            n = len(data) * SPEECH_RATE // rate
            data = np.interp(np.linspace(0, len(data) - 1, n), np.arange(len(data)), data)
            data = data.astype("<i2")
        loud = np.nonzero(np.abs(data.astype(int)) > 200)[0]
        return data[loud[0]:loud[-1] + 1] if len(loud) else data[:0]


_model = None


class TinyASR:
    """github.com/dkaraush/tinyasr, through its C API."""

    def __init__(self, folder):
        import ctypes as c
        import gzip
        self.c = c
        name = "tinyasr.dll" if sys.platform == "win32" else "libtinyasr.so"
        lib = self.lib = c.CDLL(os.path.join(folder, name))
        lib.tinyasr_load.restype = c.c_void_p
        lib.tinyasr_load.argtypes = [c.c_char_p, c.c_size_t, c.c_char_p, c.c_size_t,
                                     c.c_char_p, c.c_size_t]
        lib.tinyasr_file_set_context.restype = None
        lib.tinyasr_file_set_context.argtypes = [c.c_void_p, c.c_char_p, c.c_char_p, c.c_char_p,
                                                 c.c_float]
        lib.tinyasr_set_threads.restype = None
        lib.tinyasr_set_threads.argtypes = [c.c_void_p, c.c_uint32]
        lib.tinyasr_file_new.restype = c.c_void_p
        lib.tinyasr_file_new.argtypes = [c.c_void_p, c.c_char_p, c.c_uint32, c.c_char_p, c.c_size_t]
        lib.tinyasr_file_push.restype = None
        lib.tinyasr_file_push.argtypes = [c.c_void_p, c.POINTER(c.c_float), c.c_size_t]
        lib.tinyasr_file_next.restype = c.c_char_p
        lib.tinyasr_file_next.argtypes = [c.c_void_p]
        for f in (lib.tinyasr_file_finish, lib.tinyasr_file_free):
            f.restype, f.argtypes = None, [c.c_void_p]
        data = []
        for f in ("he.tzf.gz", "silero_vad.onnx.gz"):
            with gzip.open(os.path.join(folder, f)) as g:
                data.append(g.read())
        err = c.create_string_buffer(512)
        self.models = lib.tinyasr_load(data[0], len(data[0]), data[1], len(data[1]), err, 512)
        if not self.models:
            raise RuntimeError("TinyASR: " + err.value.decode("utf-8", "replace"))
        lib.tinyasr_set_threads(self.models, max(1, min(4, (os.cpu_count() or 2) // 2)))

    def transcribe(self, audio):
        c, lib = self.c, self.lib
        err = c.create_string_buffer(512)
        f = lib.tinyasr_file_new(self.models, b"he", 0, err, 512)
        if not f:
            raise RuntimeError("TinyASR: " + err.value.decode("utf-8", "replace"))
        words = []

        def drain():
            while True:
                piece = lib.tinyasr_file_next(f)
                if piece is None:
                    return
                words.extend(w["text"].strip() for w in json.loads(piece.decode("utf-8")))
        try:
            lib.tinyasr_file_set_context(f, expected_words().encode("utf-8"), None, None, WORD_BOOST)
            lib.tinyasr_file_push(f, audio.ctypes.data_as(c.POINTER(c.c_float)), len(audio))
            drain()
            lib.tinyasr_file_finish(f)
            drain()
        finally:
            lib.tinyasr_file_free(f)
        return " ".join(w for w in words if w)


class Whisper:
    """A whisper.cpp model file, through the small wh.dll next to it."""

    def __init__(self, path):
        import ctypes as c
        self.c = c
        name = "wh.dll" if sys.platform == "win32" else "libwh.so"
        lib = self.lib = c.CDLL(os.path.join(os.path.dirname(path), name))
        lib.wh_load.restype = c.c_void_p
        lib.wh_load.argtypes = [c.c_char_p]
        lib.wh_transcribe.argtypes = [c.c_void_p, c.POINTER(c.c_float), c.c_int, c.c_char_p,
                                      c.c_char_p, c.c_int, c.c_int, c.c_int, c.c_char_p, c.c_int]
        self.model = lib.wh_load(path.encode("utf-8"))
        if not self.model:
            raise RuntimeError("Cannot load " + path)

    def transcribe(self, audio):
        c = self.c
        audio = np.concatenate([audio, np.zeros(max(3200, 17600 - len(audio)), dtype="float32")])
        out = c.create_string_buffer(8192)
        # Hearing only as much as was said is much faster than the usual 30 seconds
        window = min(1500, max(512, len(audio) // 320 + 64))
        n = self.lib.wh_transcribe(self.model, audio.ctypes.data_as(c.POINTER(c.c_float)),
                                   len(audio), b"he", b"", max(2, min(8, (os.cpu_count() or 4) // 2)),
                                   1, window, out, 8192)
        if n < 0:
            raise RuntimeError("whisper.cpp failed")
        return out.value.decode("utf-8", "replace").strip()


class Zipformer:
    """zipformer2-66m-streaming-he by Yakov Kolani (CC-BY-4.0), through sherpa-onnx."""

    def __init__(self, folder):
        import sherpa_onnx
        words = os.path.join(folder, "words.txt")
        with open(words, "w", encoding="utf-8", newline="\n") as f:
            f.write("\n".join(expected_words().split()) + "\n")
        part = lambda name: os.path.join(folder, name)
        self.engine = sherpa_onnx.OnlineRecognizer.from_transducer(
            tokens=part("tokens.txt"), encoder=part("encoder.int8.onnx"),
            decoder=part("decoder.int8.onnx"), joiner=part("joiner.int8.onnx"),
            model_type="zipformer2", num_threads=max(1, min(4, (os.cpu_count() or 2) // 2)),
            decoding_method="modified_beam_search", hotwords_file=words,
            hotwords_score=ZIPFORMER_BOOST, modeling_unit="bpe", bpe_vocab=part("bpe.vocab"))

    def transcribe(self, audio):
        s = self.engine.create_stream()
        # It works in blocks, so the last words need some silence after them
        s.accept_waveform(RATE, np.concatenate([np.zeros(4800, dtype="float32"), audio,
                                                np.zeros(24000, dtype="float32")]))
        s.input_finished()
        while self.engine.is_ready(s):
            self.engine.decode_stream(s)
        return self.engine.get_result(s).strip()


def expected_words():
    """Every word of the commands and program names, for TinyASR to listen for."""
    global _words
    if not _words:
        tables = [GLOBAL, *PROGRAMS.values()]
        phrases = [p for t in tables for ways in t for p in ways]
        phrases += OPEN_VERBS[:4] + CLICK_VERBS[:2] + TYPE_VERBS + SEARCH_VERBS[:2]
        phrases += ["הגבר הנמך תגביר תנמיך ווליום עוצמת הקול השתק שמור בשם"]
        phrases += [*ALIASES, *FOLDERS, *SITES]
        _words = " ".join(dict.fromkeys(w for p in phrases for w in p.split()))
    return _words


_words = ""
_loaded = {}


def model_names():
    here = os.path.dirname(os.path.abspath(__file__))
    names = {"TinyASR": os.path.join(here, "tinyasr")}
    if os.path.exists(os.path.join(here, "zipformer", "encoder.int8.onnx")):
        names["Zipformer"] = os.path.join(here, "zipformer")
    folder = os.path.join(here, "models")
    if os.path.isdir(folder):
        for f in sorted(os.listdir(folder)):
            if f.lower().endswith(".bin"):
                names[f[:-4]] = os.path.join(folder, f)
    return names


def load_model(name="TinyASR"):
    global _model
    if name not in _loaded:
        path = model_names()[name]
        kind = {"TinyASR": TinyASR, "Zipformer": Zipformer}.get(name, Whisper)
        _loaded[name] = kind(path)
    _model = _loaded[name]


def level(audio):
    """Loudest point, 0 to 1."""
    return float(np.abs(audio - audio.mean()).max()) if len(audio) else 0.0


def transcribe(audio):
    """16 kHz mono float32 in, Hebrew text out, with the current model."""
    if len(audio) < RATE // 10:
        return ""
    # A quiet microphone is the main reason for hearing nothing
    audio = (audio - audio.mean()) * (0.8 / max(level(audio), 0.002))
    return _model.transcribe(np.ascontiguousarray(audio, dtype="float32"))


# =============================== UPDATES ==============================
# update_url.txt holds the address of a folder with update.json and the files in
# it.  They are downloaded here, checked, and installed by launcher.py.

UPDATE_DIR = os.path.join(HERE, "update")
RESTART = 75


def update_url():
    try:
        with open(os.path.join(HERE, "update_url.txt"), encoding="utf-8-sig") as f:
            url = f.read().strip().rstrip("/")
    except OSError:
        return ""
    return url if url.startswith(("https://", "http://127.0.0.1")) else ""


def fetch(url):
    """Windows' own curl: it trusts the certificates that Windows trusts."""
    curl = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "curl.exe")
    if os.path.exists(curl):
        out = subprocess.run([curl, "-fsSL", "--max-time", "600", "--retry", "2", url],
                             capture_output=True, creationflags=0x08000000)
        if out.returncode:
            raise OSError(out.stderr.decode("utf-8", "replace").strip())
        return out.stdout
    import urllib.request
    with urllib.request.urlopen(url, timeout=60) as f:
        return f.read()


def allowed_file(name):
    """Only this app's own files.  Never the launcher, Python or his settings."""
    return bool(re.fullmatch(r"voice\.py|(?:tinyasr|zipformer|models)/[\w.-]+", name))


def download_update():
    """The new version's number when it is downloaded and ready to install, else 0."""
    url = update_url()
    if not url:
        return 0
    plan = json.loads(fetch(url + "/update.json"))
    version, files = int(plan["version"]), plan["files"]
    try:
        with open(os.path.join(UPDATE_DIR, "bad.json"), encoding="utf-8") as f:
            bad = json.load(f)
    except (OSError, ValueError):
        bad = []
    if version <= VERSION or version in bad:
        return 0
    if not files or not all(allowed_file(n) for n in files):
        raise ValueError("The update lists a file it may not change")
    changed = {}
    for name, info in files.items():
        try:
            with open(os.path.join(HERE, name), "rb") as f:
                if hashlib.sha256(f.read()).hexdigest() == info["sha256"]:
                    continue
        except OSError:
            pass
        data = fetch(url + "/" + name)
        if hashlib.sha256(data).hexdigest() != info["sha256"]:
            raise ValueError("Wrong checksum for " + name)
        if name.endswith(".py"):
            compile(data, name, "exec")
        path = os.path.join(UPDATE_DIR, "staged", name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(data)
        changed[name] = {"sha256": info["sha256"]}
    if not changed:
        return 0
    tmp = os.path.join(UPDATE_DIR, "staged.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"version": version, "files": changed}, f)
    os.replace(tmp, os.path.join(UPDATE_DIR, "staged.json"))
    return version


# =============================== WINDOWS ==============================

if sys.platform == "win32":
    import ctypes
    import winreg
    import winsound
    from ctypes import wintypes as W

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    LONG_PTR = ctypes.c_ssize_t
    ULONG_PTR = ctypes.c_size_t
    ENUMPROC = ctypes.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)

    class MOUSEINPUT(ctypes.Structure):
        _fields_ = [("dx", W.LONG), ("dy", W.LONG), ("mouseData", W.DWORD),
                    ("dwFlags", W.DWORD), ("time", W.DWORD), ("dwExtraInfo", ULONG_PTR)]

    class KEYBDINPUT(ctypes.Structure):
        _fields_ = [("wVk", W.WORD), ("wScan", W.WORD), ("dwFlags", W.DWORD),
                    ("time", W.DWORD), ("dwExtraInfo", ULONG_PTR)]

    class _INPUTUNION(ctypes.Union):
        _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT)]

    class INPUT(ctypes.Structure):
        _fields_ = [("type", W.DWORD), ("u", _INPUTUNION)]

    class APPBARDATA(ctypes.Structure):
        _fields_ = [("cbSize", W.DWORD), ("hWnd", W.HWND), ("uCallbackMessage", W.UINT),
                    ("uEdge", W.UINT), ("rc", W.RECT), ("lParam", W.LPARAM)]

    def _sig(lib, name, res, *args):
        f = getattr(lib, name)
        f.restype, f.argtypes = res, list(args)

    _sig(user32, "SendInput", W.UINT, W.UINT, ctypes.POINTER(INPUT), ctypes.c_int)
    _sig(user32, "MapVirtualKeyW", W.UINT, W.UINT, W.UINT)
    _sig(user32, "GetAsyncKeyState", ctypes.c_short, ctypes.c_int)
    _sig(user32, "GetForegroundWindow", W.HWND)
    _sig(user32, "SetForegroundWindow", W.BOOL, W.HWND)
    _sig(user32, "GetWindowThreadProcessId", W.DWORD, W.HWND, ctypes.POINTER(W.DWORD))
    _sig(user32, "GetClassNameW", ctypes.c_int, W.HWND, W.LPWSTR, ctypes.c_int)
    _sig(user32, "GetAncestor", W.HWND, W.HWND, W.UINT)
    _sig(user32, "IsWindow", W.BOOL, W.HWND)
    _sig(user32, "GetWindowTextLengthW", ctypes.c_int, W.HWND)
    _sig(user32, "GetWindowTextW", ctypes.c_int, W.HWND, W.LPWSTR, ctypes.c_int)
    _sig(user32, "ShowWindowAsync", W.BOOL, W.HWND, ctypes.c_int)
    _sig(user32, "PostMessageW", W.BOOL, W.HWND, W.UINT, W.WPARAM, W.LPARAM)
    _sig(user32, "IsWindowVisible", W.BOOL, W.HWND)
    _sig(user32, "EnumWindows", W.BOOL, ENUMPROC, W.LPARAM)
    _sig(user32, "EnumChildWindows", W.BOOL, W.HWND, ENUMPROC, W.LPARAM)
    _sig(user32, "FindWindowExW", W.HWND, W.HWND, W.HWND, W.LPCWSTR, W.LPCWSTR)
    _sig(user32, "SendMessageTimeoutW", LONG_PTR, W.HWND, W.UINT, W.WPARAM, W.LPARAM,
         W.UINT, W.UINT, ctypes.POINTER(ULONG_PTR))
    _sig(user32, "SetWindowPos", W.BOOL, W.HWND, W.HWND, ctypes.c_int, ctypes.c_int,
         ctypes.c_int, ctypes.c_int, W.UINT)
    _sig(user32, "SetCursorPos", W.BOOL, ctypes.c_int, ctypes.c_int)
    _sig(user32, "GetSystemMetrics", ctypes.c_int, ctypes.c_int)
    _sig(user32, "SystemParametersInfoW", W.BOOL, W.UINT, W.UINT, ctypes.c_void_p, W.UINT)
    _get_long = getattr(user32, "GetWindowLongPtrW", user32.GetWindowLongW)
    _set_long = getattr(user32, "SetWindowLongPtrW", user32.SetWindowLongW)
    _get_long.restype, _get_long.argtypes = LONG_PTR, [W.HWND, ctypes.c_int]
    _set_long.restype, _set_long.argtypes = LONG_PTR, [W.HWND, ctypes.c_int, LONG_PTR]
    _sig(kernel32, "OpenProcess", W.HANDLE, W.DWORD, W.BOOL, W.DWORD)
    _sig(kernel32, "CloseHandle", W.BOOL, W.HANDLE)
    _sig(kernel32, "QueryFullProcessImageNameW", W.BOOL, W.HANDLE, W.DWORD, W.LPWSTR,
         ctypes.POINTER(W.DWORD))
    _sig(kernel32, "CreateMutexW", W.HANDLE, ctypes.c_void_p, W.BOOL, W.LPCWSTR)
    _sig(shell32, "SHAppBarMessage", ULONG_PTR, W.DWORD, ctypes.POINTER(APPBARDATA))

VK = {"ctrl": 0x11, "shift": 0x10, "alt": 0x12, "win": 0x5B, "enter": 0x0D, "esc": 0x1B,
      "tab": 0x09, "space": 0x20, "backspace": 0x08, "delete": 0x2E, "home": 0x24,
      "end": 0x23, "pageup": 0x21, "pagedown": 0x22, "left": 0x25, "up": 0x26,
      "right": 0x27, "down": 0x28, "plus": 0xBB, "minus": 0xBD, "printscreen": 0x2C, "numenter": 0x0D,
      "nummultiply": 0x6A, "numadd": 0x6B, "numsubtract": 0x6D, "numdecimal": 0x6E,
      "numdivide": 0x6F, "volumemute": 0xAD, "volumedown": 0xAE, "volumeup": 0xAF,
      "medianext": 0xB0, "mediaprev": 0xB1, "mediastop": 0xB2, "mediaplay": 0xB3}
VK.update({f"f{i}": 0x6F + i for i in range(1, 13)})
VK.update({f"num{i}": 0x60 + i for i in range(10)})
VK.update({c: ord(c.upper()) for c in "abcdefghijklmnopqrstuvwxyz0123456789"})
EXTENDED = {"win", "delete", "home", "end", "pageup", "pagedown", "left", "up", "right", "down",
            "numenter", "numdivide", "printscreen", "volumemute", "volumedown", "volumeup",
            "medianext", "mediaprev", "mediastop", "mediaplay"}


class CommandError(Exception):
    """Shown on the bar, in Hebrew, with a low beep."""


def _send(inputs):
    arr = (INPUT * len(inputs))(*inputs)
    if user32.SendInput(len(inputs), arr, ctypes.sizeof(INPUT)) != len(inputs):
        raise CommandError("Windows חסם את הפעולה")


def _key(vk=0, scan=0, flags=0):
    i = INPUT(type=1)
    i.u.ki = KEYBDINPUT(vk, scan, flags, 0, 0)
    return i


def wait_talk_key_up():
    """A held Ctrl would change the meaning of every key we send."""
    end = time.monotonic() + 3
    while user32.GetAsyncKeyState(TALK_KEY) & 0x8000:
        if time.monotonic() > end:
            raise CommandError("שחרר את מקש הדיבור")
        time.sleep(0.02)


_sending = 0.0      # until when a Ctrl press is our own and not his


def press(combos):
    """'ctrl+s', or several separated by spaces."""
    global _sending
    wait_talk_key_up()
    _sending = float("inf")
    try:
        _press(combos)
    finally:
        _sending = time.monotonic() + 0.1


def other_key_used():
    """Another key or mouse button since the last call: Ctrl+C, Ctrl+click..."""
    states = [user32.GetAsyncKeyState(k) for k in range(1, 255) if k not in (0x11, 0xA2, 0xA3)]
    return any(x & 0x8001 for x in states)


def _press(combos):
    for combo in combos.split():
        names = combo.split("+")
        def one(name, up):
            vk = VK[name]
            return _key(vk, user32.MapVirtualKeyW(vk, 0),
                        (1 if name in EXTENDED else 0) | (2 if up else 0))
        _send([one(n, False) for n in names])
        time.sleep(0.03)
        _send([one(n, True) for n in reversed(names)])
        time.sleep(0.05)


def type_text(text):
    """Types any language, whatever the keyboard layout.  Clipboard untouched."""
    wait_talk_key_up()
    data = text.encode("utf-16-le")
    for i in range(0, len(data), 2):
        unit = int.from_bytes(data[i:i + 2], "little")
        _send([_key(0, unit, 4), _key(0, unit, 6)])
        time.sleep(0.008)


def click(x, y, button="left"):
    user32.SetCursorPos(int(x), int(y))
    time.sleep(0.06)
    down, up = (0x0008, 0x0010) if button == "right" else (0x0002, 0x0004)
    for _ in range(2 if button == "double" else 1):
        for flag in (down, up):
            i = INPUT(type=0)
            i.u.mi = MOUSEINPUT(0, 0, 0, flag, 0, 0)
            _send([i])
            time.sleep(0.03)


def class_name(hwnd):
    buf = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, buf, 256)
    return buf.value


def window_pid(hwnd):
    pid = W.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def window_exe(hwnd):
    """'cubase13' for a window of Cubase13.exe."""
    h = kernel32.OpenProcess(0x1000, False, window_pid(hwnd)) if hwnd else None
    if not h:
        return ""
    try:
        buf, size = ctypes.create_unicode_buffer(1024), W.DWORD(1024)
        if not kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
            return ""
        return os.path.splitext(os.path.basename(buf.value))[0].lower()
    finally:
        kernel32.CloseHandle(h)


def list_windows(parent=None):
    found = []
    cb = ENUMPROC(lambda h, _: found.append(h) or True)
    if parent:
        user32.EnumChildWindows(parent, cb, 0)
    else:
        user32.EnumWindows(cb, 0)
    return found


def open_windows():
    """[(name, window)] of the programs on the taskbar, front first.  Each window
    appears twice: by the program's own name and by the end of its title."""
    found = []
    for h in list_windows():
        n = user32.GetWindowTextLengthW(h)
        if not n or not user32.IsWindowVisible(h) or window_pid(h) == os.getpid() \
                or class_name(h) in DESKTOP:
            continue
        buf = ctypes.create_unicode_buffer(n + 1)
        user32.GetWindowTextW(h, buf, n + 1)
        found.append((re.split(r" [-\u2013\u2014] ", buf.value)[-1], h))
        found.append((window_exe(h), h))
    return found


DESKTOP = ("Progman", "#32769", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd")


def is_file_dialog(hwnd):
    if not hwnd or class_name(hwnd) != "#32770":
        return False
    return any(class_name(h) in ("DUIViewWndClassName", "SHELLDLL_DefView")
               for h in list_windows(hwnd))


# ------------------------- list of programs --------------------------

def installed_apps():
    apps = list(EXTRA_APPS.items())
    script = ("[Console]::OutputEncoding=[Text.Encoding]::UTF8;"
              "ConvertTo-Json -Compress @(Get-StartApps | Select-Object Name,AppID)")
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-Command", script],
                             capture_output=True, timeout=60, creationflags=0x08000000).stdout
        for a in json.loads(out.decode("utf-8-sig")):
            apps.append((a["Name"], "shell:AppsFolder\\" + a["AppID"]))
    except Exception:
        logging.exception("Get-StartApps failed; reading the Start menu folders instead")
    if len(apps) <= len(EXTRA_APPS):
        for var in ("ProgramData", "APPDATA"):
            root = os.path.join(os.environ.get(var, ""), r"Microsoft\Windows\Start Menu\Programs")
            for folder, _, files in os.walk(root):
                apps += [(f[:-4], os.path.join(folder, f)) for f in files
                         if f.lower().endswith(".lnk")]
    apps += registered_programs(apps)
    logging.info("%d programs found", len(apps))
    return apps


def registered_programs(known):
    """Browsers, and programs that run by name, which the Start menu did not list."""
    import winreg
    names = [norm(a) for a, _ in known]
    found = []

    def add(name, path):
        path = os.path.expandvars(path.strip().strip('"'))
        if norm(name) and os.path.isfile(path) and not any(norm(name) in n for n in names):
            names.append(norm(name))
            found.append((name, path))

    for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        for place, sub in ((r"SOFTWARE\Clients\StartMenuInternet", r"\shell\open\command"),
                           (r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths", "")):
            try:
                with winreg.OpenKey(root, place) as k:
                    keys = [winreg.EnumKey(k, i) for i in range(winreg.QueryInfoKey(k)[0])]
            except OSError:
                continue
            for key in keys:
                try:
                    path = winreg.QueryValue(root, place + "\\" + key + sub)
                    name = winreg.QueryValue(root, place + "\\" + key) if sub else ""
                    add(name or os.path.splitext(key)[0], path)
                except OSError:
                    pass
    if found:
        logging.info("Also found: %s", ", ".join(n for n, _ in found))
    return found


def launch(target):
    if target.startswith("shell:"):
        subprocess.Popen(["explorer.exe", target])
    else:
        os.startfile(target)


# ------------------------------ volume -------------------------------

def endpoint_volume():
    """The volume control of the default speakers (Windows Core Audio)."""
    import comtypes
    from comtypes import COMMETHOD, GUID, HRESULT, IUnknown
    P, F, U = ctypes.POINTER, ctypes.c_float, W.UINT

    class IAudioEndpointVolume(IUnknown):
        _iid_ = GUID("{5CDF2C82-841E-4546-9722-0CF74078229A}")
        _methods_ = [
            COMMETHOD([], HRESULT, "RegisterControlChangeNotify", (["in"], ctypes.c_void_p)),
            COMMETHOD([], HRESULT, "UnregisterControlChangeNotify", (["in"], ctypes.c_void_p)),
            COMMETHOD([], HRESULT, "GetChannelCount", (["out"], P(U))),
            COMMETHOD([], HRESULT, "SetMasterVolumeLevel", (["in"], F), (["in"], P(GUID))),
            COMMETHOD([], HRESULT, "SetMasterVolumeLevelScalar", (["in"], F), (["in"], P(GUID))),
            COMMETHOD([], HRESULT, "GetMasterVolumeLevel", (["out"], P(F))),
            COMMETHOD([], HRESULT, "GetMasterVolumeLevelScalar", (["out"], P(F))),
            COMMETHOD([], HRESULT, "SetChannelVolumeLevel", (["in"], U), (["in"], F), (["in"], P(GUID))),
            COMMETHOD([], HRESULT, "SetChannelVolumeLevelScalar", (["in"], U), (["in"], F), (["in"], P(GUID))),
            COMMETHOD([], HRESULT, "GetChannelVolumeLevel", (["in"], U), (["out"], P(F))),
            COMMETHOD([], HRESULT, "GetChannelVolumeLevelScalar", (["in"], U), (["out"], P(F))),
            COMMETHOD([], HRESULT, "SetMute", (["in"], W.BOOL), (["in"], P(GUID))),
            COMMETHOD([], HRESULT, "GetMute", (["out"], P(W.BOOL)))]

    class IMMDevice(IUnknown):
        _iid_ = GUID("{D666063F-1587-4E43-81F1-B948E807363F}")
        _methods_ = [COMMETHOD([], HRESULT, "Activate", (["in"], P(GUID)), (["in"], W.DWORD),
                               (["in"], ctypes.c_void_p), (["out"], P(P(IUnknown))))]

    class IMMDeviceEnumerator(IUnknown):
        _iid_ = GUID("{A95664D2-9614-4F35-A746-DE8DB63617E6}")
        _methods_ = [
            COMMETHOD([], HRESULT, "EnumAudioEndpoints", (["in"], W.DWORD), (["in"], W.DWORD),
                      (["out"], P(ctypes.c_void_p))),
            COMMETHOD([], HRESULT, "GetDefaultAudioEndpoint", (["in"], W.DWORD), (["in"], W.DWORD),
                      (["out"], P(P(IMMDevice))))]

    devices = comtypes.CoCreateInstance(GUID("{BCDE0395-E52F-467C-8E3D-C4579291692E}"),
                                        IMMDeviceEnumerator, comtypes.CLSCTX_INPROC_SERVER)
    unknown = devices.GetDefaultAudioEndpoint(0, 1).Activate(
        IAudioEndpointVolume._iid_, comtypes.CLSCTX_ALL, None)
    return unknown.QueryInterface(IAudioEndpointVolume)


class ListeningSound(threading.Thread):
    """Chime, then mute the PC while listening, then put the sound back.
    Runs by itself so that listening never waits for it."""

    def __init__(self, rec):
        super().__init__(daemon=True)
        self.rec = rec
        self.wanted = False
        self.wake = threading.Event()
        self.normal = threading.Event()     # set = the PC is not muted by us
        self.normal.set()
        folder = os.path.join(os.environ["LOCALAPPDATA"], "HebrewVoice")
        os.makedirs(folder, exist_ok=True)
        self.marker = os.path.join(folder, "muted_by_us")
        self.chime = make_chime()
        self.says_word = False
        self.start()

    def listen(self, on):
        if on:
            self.normal.clear()
            if CHIME_WHEN_LISTENING:
                self.rec.deaf_until = time.monotonic() + 1      # shortened when it ends
        self.wanted = on
        self.wake.set()

    def run(self):
        import comtypes
        try:
            comtypes.CoInitializeEx(0)
        except OSError:
            pass
        if os.path.exists(self.marker):         # closed by force while muted
            try:
                endpoint_volume().SetMute(False, None)
                os.remove(self.marker)
            except Exception:
                logging.exception("Could not restore the sound")
        while True:
            self.wake.wait()
            self.wake.clear()
            if self.wanted:
                self.one_listen()
            self.normal.set()

    def one_listen(self):
        if CHIME_WHEN_LISTENING:
            try:
                winsound.PlaySound(self.chime, winsound.SND_MEMORY | winsound.SND_NODEFAULT)
            except RuntimeError:
                logging.warning("The chime could not be played")
            now = time.monotonic()
            self.rec.deaf_until = now + 0.12
            if not self.rec.spoke:
                self.rec.last_loud = now
        volume = None
        if MUTE_WHILE_LISTENING and self.wanted:
            try:
                volume = endpoint_volume()
                if volume.GetMute():
                    volume = None               # he had muted it himself: leave it so
                else:
                    with open(self.marker, "w"):
                        pass
                    volume.SetMute(True, None)
            except Exception:
                logging.exception("Could not mute")
        while self.wanted:
            self.wake.wait()
            self.wake.clear()
        if volume is not None:
            try:
                volume.SetMute(False, None)
                os.remove(self.marker)
            except Exception:
                logging.exception("Could not restore the sound")


# ------------------------- numbers on buttons ------------------------

class ButtonFinder:
    """Asks Windows (UI Automation) where the clickable things are."""
    TYPES = [50000, 50002, 50003, 50004, 50005, 50007, 50011, 50013, 50019, 50024, 50029, 50031]
    RECT, CTYPE, ENABLED, OFFSCREEN = 30001, 30003, 30010, 30022

    def __init__(self):
        import comtypes.client
        comtypes.client.GetModule(os.path.join(
            os.environ.get("SystemRoot", r"C:\Windows"), "System32", "UIAutomationCore.dll"))
        from comtypes.gen import UIAutomationClient as U
        self.uia = comtypes.client.CreateObject(U.CUIAutomation, interface=U.IUIAutomation)
        prop = self.uia.CreatePropertyCondition
        cond = prop(self.CTYPE, self.TYPES[0])
        for t in self.TYPES[1:]:
            cond = self.uia.CreateOrCondition(cond, prop(self.CTYPE, t))
        cond = self.uia.CreateAndCondition(cond, prop(self.ENABLED, True))
        self.cond = self.uia.CreateAndCondition(cond, prop(self.OFFSCREEN, False))
        self.cache = self.uia.CreateCacheRequest()
        self.cache.AddProperty(self.RECT)

    def find(self, hwnd):
        roots = [hwnd]
        for h in list_windows():        # open menus and pop-ups of the same window
            if h != hwnd and user32.IsWindowVisible(h) and (
                    user32.GetAncestor(h, 3) == hwnd or
                    (class_name(h) == "#32768" and window_pid(h) == window_pid(hwnd))):
                roots.insert(0, h)
        rects = []
        for h in roots:
            try:
                items = self.uia.ElementFromHandle(h).FindAllBuildCache(4, self.cond, self.cache)
                for i in range(items.Length):
                    r = items.GetElement(i).CachedBoundingRectangle
                    rects.append((r.left, r.top, r.right, r.bottom))
            except Exception:
                logging.exception("Reading buttons failed for %s", class_name(h))
        return tidy_rects(rects, user32.GetSystemMetrics(0), user32.GetSystemMetrics(1))


def tidy_rects(rects, sw, sh):
    """On-screen only, no near-duplicates, in reading order from the top."""
    out = []
    for l, t, r, b in rects:
        cx, cy = (l + r) // 2, (t + b) // 2
        if r - l < 5 or b - t < 5 or not (0 <= cx < sw and 0 <= cy < sh):
            continue
        if any(abs(cx - (a + c) // 2) < 8 and abs(cy - (d + e) // 2) < 8 for a, d, c, e in out):
            continue
        out.append((l, t, r, b))
    out.sort(key=lambda q: (q[1] // 24, -q[2]))     # top to bottom, right to left
    return out[:MAX_NUMBERS]


# ------------------------------ bigger -------------------------------

class Bigger:
    """Magnifier + huge cursor + large desktop icons.  The normal values are
    kept in a file, so they can be restored even after a crash."""
    MAG = r"Software\Microsoft\ScreenMagnifier"
    ICONS = r"Software\Microsoft\Windows\Shell\Bags\1\Desktop"

    def __init__(self):
        folder = os.path.join(os.environ["LOCALAPPDATA"], "HebrewVoice")
        os.makedirs(folder, exist_ok=True)
        self.file = os.path.join(folder, "normal_sizes.json")

    @property
    def on(self):
        return os.path.exists(self.file)

    @staticmethod
    def _read(path, name, default):
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as k:
                return int(winreg.QueryValueEx(k, name)[0])
        except (OSError, ValueError, TypeError):
            return default

    @staticmethod
    def _write(path, name, value):
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, path) as k:
            winreg.SetValueEx(k, name, 0, winreg.REG_DWORD, value)

    @staticmethod
    def _cursor(size):
        # Undocumented, but it is what the Settings slider itself uses
        if not user32.SystemParametersInfoW(0x2029, 0, ctypes.c_void_p(size), 3):
            logging.warning("Cursor size could not be changed")

    @staticmethod
    def _icons(size):
        view = None
        for h in list_windows():
            if class_name(h) in ("Progman", "WorkerW"):
                view = view or user32.FindWindowExW(h, None, "SHELLDLL_DefView", None)
        if not view:
            logging.warning("Desktop icons not found")
            return
        cmd = 0x704D if size > 96 else 0x704F if size > 48 else 0x704E if size > 32 else 0x7050
        user32.SendMessageTimeoutW(view, 0x0111, cmd, 0, 2, 1000, ctypes.byref(ULONG_PTR()))

    def set(self, on):
        if on == self.on:
            return
        if on:
            old = {"cursor": self._read(r"Control Panel\Cursors", "CursorBaseSize", 32),
                   "icons": self._read(self.ICONS, "IconSize", 48),
                   "zoom": self._read(self.MAG, "Magnification", 200),
                   "mode": self._read(self.MAG, "MagnificationMode", 2)}
            with open(self.file, "w") as f:
                json.dump(old, f)
            self._write(self.MAG, "Magnification", MAGNIFIER_ZOOM)
            self._write(self.MAG, "MagnificationMode", 2)       # full screen
            self._cursor(BIG_CURSOR)
            self._icons(96)
            press("win+plus")
        else:
            try:
                with open(self.file) as f:
                    old = json.load(f)
            except ValueError:
                old = {}
            press("win+esc")
            time.sleep(0.5)         # Magnifier saves its own settings on exit
            self._write(self.MAG, "Magnification", old.get("zoom", 200))
            self._write(self.MAG, "MagnificationMode", old.get("mode", 2))
            self._cursor(old.get("cursor", 32))
            self._icons(old.get("icons", 48))
            os.remove(self.file)


# ================================= APP ================================

YES = {canon(x) for x in ("כן", "כן כן", "כן תסגור", "כן סגור", "כן לסגור", "כן בבקשה")}
NO = {canon(x) for x in ("לא", "לא לא", "לא תודה", "לא לסגור", "אל תסגור", "בטל")}
READY = "מוכן · החזק Ctrl שמאלי ודבר"
COLORS = {"idle": "#1b2a41", "listen": "#b00020", "think": "#8a5a00", "ok": "#0b6b2e",
          "bad": "#5a1020"}


class App:
    def __init__(self):
        import tkinter as tk
        self.tk = tk
        self.root = tk.Tk()
        self.scale = self.root.winfo_fpixels("1i") / 96
        self.jobs = queue.Queue()       # for the worker thread
        self.ui = queue.Queue()         # for this (window) thread
        self.rec = Recorder()
        self.sound = None               # made by the worker, once COM is ready
        self.sound_on = False
        self.talker = None
        self.spoken = ""                # what to say, when it is not what the bar shows
        self.ready = False
        self.recording = None           # None, "key" or "button"
        self.key_was_down = False
        self.generation = 0             # cancel makes older jobs stale
        self.target = None              # last window that is not ours
        self.targets = []               # numbered rectangles
        self.overlay = None
        self.numbers_window = None      # the window that the numbers belong to
        self.exit_asked = False
        self.apps = []
        self.model = "TinyASR"
        self.new_version = 0            # downloaded and waiting
        self.last_used = time.monotonic()
        self.last_audio = None          # for comparing models; kept in memory only
        self.appbar = None
        self.ticks = 0
        self.closing = False
        self.exit_code = 0
        self.quit_until = 0.0           # waiting for "yes" to closing
        self.offer = (0.0, "")          # waiting for "yes" to opening this program
        self.build()
        threading.Thread(target=self.worker, daemon=True).start()
        self.root.after(20, self.tick)

    # ---- window ----
    def build(self):
        tk, root = self.tk, self.root
        root.withdraw()
        root.title("Hebrew voice control")
        root.overrideredirect(True)
        root.attributes("-topmost", True)
        root.configure(bg=COLORS["idle"])
        self.height = int(BAR_HEIGHT * self.scale)
        self.width = user32.GetSystemMetrics(0)
        px = lambda n: -int(n * self.scale)         # negative = pixels
        self.px = px
        self.label = tk.Label(root, text="טוען, נא להמתין...", fg="white", bg=COLORS["idle"],
                              font=("Segoe UI", px(34), "bold"), anchor="e", justify="right")
        self.buttons = {}
        for key, text, func in (("talk", "דבר", self.talk_button),
                                ("numbers", "מספרים", self.numbers_button),
                                ("bigger", "הגדל", lambda: self.button_job("!toggle_bigger")),
                                ("model", "מודל", lambda: self.button_job("!next_model")),
                                ("cancel", "בטל", self.cancel)):
            b = tk.Button(root, text=text, command=func, takefocus=0, relief="flat",
                          font=("Segoe UI", px(26), "bold"), bg="#ffd23f", fg="black",
                          activebackground="#ffe68a", padx=int(18 * self.scale))
            b.pack(side="right", fill="y", padx=int(5 * self.scale), pady=int(6 * self.scale))
            self.buttons[key] = b
        self.buttons["numbers"].config(width=6)     # the same size for both texts
        self.exit = tk.Button(root, text="✕", command=self.exit_button, takefocus=0, relief="flat",
                              font=("Segoe UI", px(20), "bold"), bg=COLORS["idle"], fg="white",
                              activebackground="#b00020", activeforeground="white",
                              padx=int(10 * self.scale))
        self.exit.pack(side="left", fill="y", padx=int(5 * self.scale), pady=int(6 * self.scale))
        self.label.pack(side="right", fill="both", expand=True, padx=int(12 * self.scale))
        root.protocol("WM_DELETE_WINDOW", lambda: None)     # only by voice or the X
        root.geometry(f"{self.width}x{self.height}+0+0")
        root.deiconify()
        root.update()
        self.hwnd = user32.GetAncestor(root.winfo_id(), 2)
        self.no_activate(self.hwnd)
        self.bottom = self.height
        self.reserve_space()

    @staticmethod
    def no_activate(hwnd, click_through=False):
        """Clicking our windows must not take the focus from his program."""
        style = _get_long(hwnd, -20) | 0x08000000 | 0x80
        _set_long(hwnd, -20, style | (0x20 if click_through else 0))

    def reserve_space(self):
        d = APPBARDATA()
        d.cbSize = ctypes.sizeof(d)
        d.hWnd = self.hwnd
        d.uCallbackMessage = 0x8001
        if not shell32.SHAppBarMessage(0, ctypes.byref(d)):
            logging.warning("Could not reserve screen space for the bar")
            return
        self.appbar = d
        d.uEdge = 1                                 # top
        d.rc = W.RECT(0, 0, self.width, self.height)
        shell32.SHAppBarMessage(2, ctypes.byref(d))
        d.rc.bottom = d.rc.top + self.height
        shell32.SHAppBarMessage(3, ctypes.byref(d))
        self.root.geometry(f"{self.width}x{self.height}+{d.rc.left}+{d.rc.top}")
        self.bottom = d.rc.top + self.height

    def show(self, text, state="idle"):
        size = 34 if len(text) < 30 else 25 if len(text) < 60 else 18
        self.label.config(text=text, bg=COLORS[state], font=("Segoe UI", self.px(size), "bold"),
                          wraplength=max(200, self.label.winfo_width() - 20))
        self.root.config(bg=COLORS[state])

    def later(self, func, *args):
        """Run func in the window thread."""
        self.ui.put((func, args))

    def tick(self):
        if self.closing:
            return
        try:
            while True:
                try:
                    func, args = self.ui.get_nowait()
                except queue.Empty:
                    break
                func(*args)
                if self.closing:
                    return
            fg = user32.GetForegroundWindow()
            if fg and window_pid(fg) != os.getpid():
                self.target = fg
                if self.overlay is not None and fg != self.numbers_window:
                    self.hide_numbers()             # they belong to another window
            down = bool(user32.GetAsyncKeyState(TALK_KEY) & 0x8000)
            if time.monotonic() < _sending:
                pass                                # our own Ctrl+S and the like
            elif down and not self.key_was_down:
                other_key_used()                    # forget keys from before
                if self.recording:
                    self.stop_listening()
                else:
                    self.start_listening("key")
            elif self.recording == "key" and other_key_used():
                self.recording = None               # a shortcut, not speech
                self.rec.stop()
                self.show(READY)
            elif not down and self.recording == "key":
                if time.monotonic() - self.rec.started < 0.35:
                    self.recording = "button"       # a tap: stops by itself
                else:
                    self.stop_listening()
            self.key_was_down = down
            # A held Ctrl may still become Ctrl+C, so wait a moment before the chime
            want = self.recording == "button" or (
                self.recording == "key" and time.monotonic() - self.rec.started > 0.25)
            self.set_sound(want)
            if self.recording:
                now = time.monotonic()
                quiet = now - self.rec.last_loud
                if now - self.rec.started > MAX_SECONDS:
                    self.stop_listening()
                elif self.recording == "button" and (
                        quiet > SILENCE_TO_STOP if self.rec.spoke else quiet > 6):
                    self.stop_listening()
            self.ticks += 1
            if self.ticks % 100 == 0:               # stay above other windows
                user32.SetWindowPos(self.hwnd, W.HWND(-1), 0, 0, 0, 0, 0x0013)
        except Exception:
            logging.exception("Window loop error")
        self.root.after(20, self.tick)

    def set_sound(self, on):
        if self.sound is not None and on != self.sound_on:
            self.sound_on = on
            self.sound.listen(on)

    # ---- talking ----
    def talk_button(self):
        if self.recording:
            self.stop_listening()
        else:
            self.start_listening("button")

    def start_listening(self, how):
        self.last_used = time.monotonic()
        if not self.ready:
            return
        self.talker.stop()
        try:
            self.rec.start()
        except Exception:
            logging.exception("Microphone error")
            self.show("המיקרופון לא עובד", "bad")
            self.jobs.put((self.generation, "error", "המיקרופון לא עובד"))
            return
        self.recording = how
        self.show("מאזין...", "listen")

    def stop_listening(self):
        length = time.monotonic() - self.rec.started
        self.recording = None
        audio = self.rec.stop()
        self.set_sound(False)
        # Speech during our own word is not noticed, so then the model decides
        maybe = self.sound.says_word and length > 0.4
        if length < 0.25 or not (self.rec.spoke or maybe):      # nothing was said
            self.show(READY)
            return
        self.show("רגע...", "think")
        self.jobs.put((self.generation, "audio" if self.rec.spoke else "maybe", audio))

    def numbers_button(self):
        """Shows the numbers, or hides them if they are on the screen."""
        if self.overlay is not None:
            self.hide_numbers()
            self.show(READY)
        else:
            self.button_job("!numbers")

    def exit_button(self):
        """The second click closes, so that one wrong click does not."""
        if self.exit_asked:
            self.close()
            return
        self.exit_asked = True
        self.quit_until = time.monotonic() + 6      # saying "yes" works too
        self.exit.config(text="לסגור?", bg="#b00020")
        self.root.after(6000, self.exit_reset)

    def exit_reset(self):
        self.exit_asked = False
        self.exit.config(text="✕", bg=COLORS["idle"])

    def button_job(self, action):
        self.jobs.put((self.generation, "do", action))

    def cancel(self):
        self.generation += 1
        if self.recording:
            self.recording = None
            self.rec.stop()
        self.hide_numbers()
        self.show("בוטל" if self.ready else "טוען, נא להמתין...")

    # ---- numbers on the screen ----
    def draw_numbers(self, rects, generation, hwnd=None):
        if generation != self.generation:
            return
        self.hide_numbers()
        tk = self.tk
        sw, sh = user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)
        o = tk.Toplevel(self.root)
        o.withdraw()
        o.overrideredirect(True)
        o.attributes("-topmost", True)
        o.attributes("-transparentcolor", "#010203")
        c = tk.Canvas(o, width=sw, height=sh, bg="#010203", highlightthickness=0)
        c.pack()
        for i, (l, t, r, b) in enumerate(rects, 1):
            item = c.create_text(max(l, 4) + 4, max(t, 2) + 2, text=str(i), anchor="nw",
                                 fill="black", font=("Segoe UI", self.px(19), "bold"))
            x1, y1, x2, y2 = c.bbox(item)
            dx, dy = min(0, sw - x2 - 4), min(0, sh - y2 - 2)
            c.move(item, dx, dy)
            back = c.create_rectangle(x1 + dx - 4, y1 + dy - 1, x2 + dx + 4, y2 + dy + 1,
                                      fill="#ffd23f", outline="black", width=2)
            c.tag_lower(back, item)
        o.geometry(f"{sw}x{sh}+0+0")
        o.deiconify()
        o.update_idletasks()
        self.no_activate(user32.GetAncestor(o.winfo_id(), 2), click_through=True)
        self.overlay, self.targets = o, rects
        self.numbers_window = hwnd or self.target
        self.buttons["numbers"].config(text="הסתר")

    def hide_numbers(self):
        if self.overlay is not None:
            self.overlay.destroy()
        self.overlay, self.targets = None, []
        self.buttons["numbers"].config(text="מספרים")

    # ---- worker thread: speech and commands ----
    def worker(self):
        try:
            sys.coinit_flags = 0                    # COM: multi-threaded
            import comtypes                         # noqa: F401  (starts COM here)
            self.finder = None
            self.bigger = Bigger()
            self.sound = ListeningSound(self.rec)
            self.talker = Talker(self.sound)
            if self.bigger.on:                      # left on by a crash
                self.later(self.buttons["bigger"].config, {"text": "הקטן"})
            self.apps = installed_apps()
            t = time.monotonic()
            self.later(self.show, "טוען מודל דיבור (בפעם הראשונה זה לוקח זמן)...")
            self.model = self.saved_model()
            try:
                self.use_model(self.model)
            except Exception:
                if self.model == "TinyASR":
                    raise
                logging.exception("Cannot load %s; using TinyASR", self.model)
                self.model = "TinyASR"
                self.use_model(self.model)
            logging.info("Speech model %s ready in %.1f s.  Available: %s", self.model,
                         time.monotonic() - t, ", ".join(model_names()))
        except Exception:
            logging.exception("Start-up failed")
            self.later(self.show, "שגיאה בהפעלה. ראו voice.log", "bad")
            return
        mic = True
        try:
            self.rec.open()
            import sounddevice
            logging.info("Microphone: %s", sounddevice.query_devices(kind="input")["name"])
        except Exception:
            logging.exception("Microphone error")
            mic = False
        self.ready = True
        os.makedirs(UPDATE_DIR, exist_ok=True)
        with open(os.path.join(UPDATE_DIR, "ready"), "w"):
            pass                                    # tells launcher.py that all is well
        threading.Thread(target=self.updates, daemon=True).start()
        self.later(self.show, *((READY,) if mic else ("לא נמצא מיקרופון", "bad")))
        self.tell(mic, "מוכן" if mic else "לא נמצא מיקרופון")
        while True:
            generation, kind, value = self.jobs.get()
            if kind == "error":
                self.tell(False, value)
            elif generation == self.generation:
                self.handle(generation, kind, value)

    def updates(self):
        logging.info("Version %d.  Updates: %s", VERSION, update_url() or "no address set")
        while update_url():
            wait = UPDATE_HOURS * 3600
            try:
                found = download_update()
                if found and found != self.new_version:
                    self.new_version = found
                    logging.info("Version %d is ready to install", found)
                    self.later(self.show, "יש גרסה חדשה · אמור התקן עדכון")
            except Exception as e:
                logging.warning("Could not check for updates: %s", e)
                wait = min(wait, 600)       # no network yet, or a version just being published
            end = time.monotonic() + wait
            while time.monotonic() < end:
                time.sleep(1)
                idle = time.monotonic() - self.last_used
                if self.new_version and idle > UPDATE_IDLE_MINUTES * 60:
                    self.later(self.restart)

    def restart(self):
        """Close; launcher.py installs the update and starts the app again."""
        if self.recording or self.closing:
            return
        logging.info("Restarting for version %d", self.new_version)
        self.exit_code = RESTART
        self.close()

    def tell(self, ok, text):
        """Say it, or beep when speech is off."""
        if SPEAK and self.talker.clips:
            self.talker.say(text)
        else:
            self.beep(ok)

    def beep(self, ok):
        if self.sound is not None:
            self.sound.normal.wait(1)           # not while the PC is muted
        try:
            winsound.Beep(1200 if ok else 300, 130 if ok else 300)
        except RuntimeError:
            pass

    def handle(self, generation, kind, value):
        self.last_used = time.monotonic()
        heard = self.spoken = ""
        try:
            if kind in ("audio", "maybe"):
                t = time.monotonic()
                heard = transcribe(value)
                logging.info("Heard %r (%.1f s of sound, loudness %.3f, %s took %.1f s)", heard,
                             len(value) / RATE, level(value), self.model, time.monotonic() - t)
                if generation != self.generation:
                    return                          # cancelled meanwhile
                if self.sound.says_word:
                    heard = without_our_word(heard)
                if not heard and kind == "maybe":
                    self.later(self.show, READY)
                    return
                if not heard:
                    self.last_audio = value
                    raise CommandError("לא שמעתי" if level(value) > 0.02
                                       else "המיקרופון חלש מדי")
                asked, self.quit_until = time.monotonic() < self.quit_until, 0.0
                if asked and canon(heard) in YES:
                    self.later(self.close)
                    return
                if asked and canon(heard) in NO:
                    self.later(self.show, "העוזר נשאר פתוח", "ok")
                    self.tell(True, "העוזר נשאר פתוח")
                    return
                (until, name), self.offer = self.offer, (0.0, "")
                answer = canon(heard) if time.monotonic() < until else ""
                if answer in NO:
                    self.later(self.show, "בסדר", "ok")
                    self.tell(True, "בסדר")
                    return
                exe = window_exe(self.target)
                if canon(heard) not in {canon("השווה מודלים"), canon("השוואת מודלים"),
                                        canon("החלף מודל")}:
                    self.last_audio = value
                command = ("open", name) if answer in YES else parse(
                    heard, exe, bool(self.targets))
                if command is None:
                    bare = bare_name(heard, self.apps)
                    if bare and not bare[1]:
                        logging.info("Asking about %r", bare[0])
                        self.offer = (time.monotonic() + 20, bare[0])
                        self.later(self.show, f"לפתוח {bare[0]}? אמור כן או לא", "ok")
                        self.tell(True, f"לפתוח {spoken_name(bare[0])} אמור כן או לא")
                        return
                    command = bare and ("open", bare[0])
                logging.info("Window %r, command %r", exe, command)
                if command is None:
                    raise CommandError("לא הבנתי")
                kind, value = command
            message = getattr(self, "cmd_" + kind)(value)
            text = " · ".join(x for x in (heard, message) if x) or "בוצע"
            self.later(self.show, text, "ok")
            self.tell(True, self.spoken or message or "בוצע")
        except CommandError as e:
            logging.info("Not done: %s", e)
            self.later(self.show, f"{e}: {heard}" if heard else str(e), "bad")
            self.tell(False, str(e))
        except Exception:
            logging.exception("Command failed")
            self.later(self.show, f"שגיאה: {heard}", "bad")
            self.tell(False, "שגיאה")

    def focus_target(self):
        """Make sure keys go to his program and not to our bar."""
        fg = user32.GetForegroundWindow()
        if fg and window_pid(fg) != os.getpid():
            return fg
        if not self.target or not user32.IsWindow(self.target):
            raise CommandError("אין חלון פתוח")
        user32.SetForegroundWindow(self.target)
        time.sleep(0.15)
        if user32.GetForegroundWindow() != self.target:
            raise CommandError("לא הצלחתי לעבור לחלון")
        return self.target

    # ---- commands ----
    def cmd_do(self, action):
        if action.startswith("!"):
            return getattr(self, "do_" + action[1:])()
        if not action.startswith(NO_WINDOW):
            self.focus_target()
        press(action)

    def do_numbers(self):
        generation = self.generation
        hwnd = self.focus_target()
        if self.finder is None:
            self.finder = ButtonFinder()
        rects = self.finder.find(hwnd)
        if len(rects) < 8:                  # browsers only wake up on first request
            time.sleep(0.8)
            rects = self.finder.find(hwnd)
        # Anything behind our bar would click the bar itself
        rects = [q for q in rects if (q[1] + q[3]) // 2 >= self.bottom]
        logging.info("%d numbers in %s", len(rects), window_exe(hwnd))
        if not rects:
            raise CommandError("לא מצאתי כפתורים בחלון")
        self.later(self.draw_numbers, rects, generation, hwnd)
        return "אמור לחץ ואת המספר"

    def do_cancel(self):
        self.later(self.hide_numbers)

    def do_bigger(self):
        self.bigger.set(True)
        self.later(self.buttons["bigger"].config, {"text": "הקטן"})

    def do_smaller(self):
        self.bigger.set(False)
        self.later(self.buttons["bigger"].config, {"text": "הגדל"})

    def do_toggle_bigger(self):
        return self.do_smaller() if self.bigger.on else self.do_bigger()

    def do_save_dialog(self):
        hwnd = self.focus_target()
        if is_file_dialog(hwnd):
            return hwnd
        exe = window_exe(hwnd)
        press(next((k for name, k in SAVE_AS.items() if name in exe), SAVE_AS_DEFAULT))
        end = time.monotonic() + 6
        while time.monotonic() < end:
            time.sleep(0.15)
            fg = user32.GetForegroundWindow()
            if is_file_dialog(fg):
                time.sleep(0.4)             # let the name box take the focus
                return fg
        raise CommandError("חלון השמירה לא נפתח")

    def cmd_save_as(self, name):
        name = clean_filename(name)
        if not name:
            raise CommandError("לא שמעתי שם")
        dialog = self.do_save_dialog()
        press("ctrl+a")
        type_text(name)
        time.sleep(0.2)
        if user32.GetForegroundWindow() != dialog:
            raise CommandError("חלון השמירה נסגר")
        press("enter")
        time.sleep(0.8)
        if class_name(user32.GetForegroundWindow()) == "#32770":
            return "יש שאלה על המסך"          # for example, replace existing file?

    def cmd_type(self, text):
        self.focus_target()
        type_text(text)

    def cmd_search(self, value):
        text, address = value
        logging.info("Searching %r in %s", text, address)
        try:
            os.startfile(address.format(urllib.parse.quote(text)))
        except OSError:
            if address != SPOTIFY:
                raise
            os.startfile("https://open.spotify.com/search/" + urllib.parse.quote(text))
        self.spoken = "מחפש " + text
        return "חיפוש: " + text

    def cmd_play(self, value):
        """Search, then number the results: no program lets us just play the first."""
        generation = self.generation
        self.cmd_search(value)
        want = "spotify" if value[1] == SPOTIFY else ""
        end = time.monotonic() + 8
        time.sleep(1)
        while time.monotonic() < end and want not in window_exe(user32.GetForegroundWindow()):
            time.sleep(0.2)
        time.sleep(2)                       # the results are still loading
        if generation != self.generation:
            return None
        try:
            self.do_numbers()
        except Exception as e:              # the search itself did work
            logging.info("No numbers on the results: %s", e)
            return "חיפוש: " + value[0]
        self.spoken = ""
        return "אמור לחץ ואת המספר"

    def named_window(self, name):
        found = find_app(name, open_windows())
        if not found:
            raise CommandError("התוכנה לא פתוחה")
        return found

    def cmd_close(self, name):
        title, hwnd = self.named_window(name)
        self.close_window(hwnd)
        self.spoken = "סוגר " + spoken_name(title)
        return "סוגר " + title

    def cmd_minimize(self, name):
        title, hwnd = self.named_window(name)
        user32.ShowWindowAsync(hwnd, 6)
        self.spoken = "בוצע"
        return title

    @staticmethod
    def close_window(hwnd):
        """The same as clicking its X, so it still asks about unsaved work."""
        logging.info("Closing a window of %r", window_exe(hwnd))
        if class_name(hwnd) in DESKTOP:     # there Alt+F4 would offer to shut down
            raise CommandError("אין חלון לסגור")
        if not user32.PostMessageW(hwnd, 0x0112, 0xF060, 0):
            raise CommandError("אי אפשר לסגור את החלון")

    def do_close_window(self):
        self.close_window(self.focus_target())

    def do_minimize_window(self):
        hwnd = self.focus_target()
        if class_name(hwnd) not in DESKTOP:
            user32.ShowWindowAsync(hwnd, 6)

    def cmd_volume(self, value):
        how, n = value
        try:
            v = endpoint_volume()
            if how == "mute":
                v.SetMute(n, None)
                return "מושתק" if n else "השמע פועל"
            new = n
            if how == "change":
                new = max(0, min(100, round(v.GetMasterVolumeLevelScalar() * 100) + n))
            v.SetMasterVolumeLevelScalar(new / 100, None)
            if new:
                v.SetMute(False, None)
            return f"עוצמה {new}"
        except Exception:
            logging.exception("Direct volume control failed; using the volume keys")
        if how == "mute":
            press("volumemute")
        elif how == "set":
            press("volumedown " * 50 + "volumeup " * (n // 2))
        else:
            press(("volumeup " if n > 0 else "volumedown ") * max(1, abs(n) // 2))

    def do_quit(self):
        self.quit_until = time.monotonic() + 20
        return "לסגור? אמור כן או לא"

    @staticmethod
    def model_file():
        return os.path.join(os.environ["LOCALAPPDATA"], "HebrewVoice", "model.txt")

    def saved_model(self):
        try:
            with open(self.model_file(), encoding="utf-8") as f:
                name = f.read().strip()
        except OSError:
            name = ""
        return name if name in model_names() else "TinyASR"

    def use_model(self, name):
        """Load and try a model.  It is remembered only afterwards, so if it crashes
        the whole app, the next start uses TinyASR."""
        if os.path.exists(self.model_file()):
            os.remove(self.model_file())
        load_model(name)
        transcribe(np.random.default_rng(0).normal(0, 0.01, RATE).astype("float32"))
        with open(self.model_file(), "w", encoding="utf-8") as f:
            f.write(name)

    def do_update(self):
        if not update_url():
            raise CommandError("עדכונים לא מוגדרים")
        if not self.new_version:
            self.later(self.show, "מחפש עדכון...", "think")
            try:
                self.new_version = download_update()
            except Exception:
                logging.exception("Update check failed")
                raise CommandError("לא הצלחתי לבדוק עדכונים")
        if not self.new_version:
            return "הגרסה הכי חדשה כבר מותקנת"
        self.later(self.root.after, 2000, self.restart)     # time to say so
        return "מתקין עדכון..."

    def do_next_model(self):
        names = list(model_names())
        if len(names) < 2:
            raise CommandError("מותקן רק מודל אחד")
        name = names[(names.index(self.model) + 1) % len(names)] if self.model in names else names[0]
        self.later(self.show, f"טוען {name}...", "think")
        self.use_model(name)
        self.model = name
        logging.info("Model is now %s", name)
        return "מודל: " + name

    def do_compare(self):
        """Every model on the last thing he said."""
        if self.last_audio is None:
            raise CommandError("קודם אמור משהו")
        results = []
        try:
            for name in model_names():
                self.later(self.show, f"בודק {name}...", "think")
                load_model(name)
                t = time.monotonic()
                text = transcribe(self.last_audio)
                took = time.monotonic() - t
                logging.info("Compare %s: %r in %.1f s", name, text, took)
                results.append(f"{name}: {text or '-'} ({took:.1f})")
        finally:
            load_model(self.model)
        self.spoken = "בוצע"
        return "\n".join(results)

    def do_time(self):
        t = time.localtime()
        self.spoken = f"השעה {t.tm_hour % 12 or 12} " + (f"ו{t.tm_min}" if t.tm_min else "בדיוק")
        return time.strftime("%H:%M")

    def do_date(self):
        t = time.localtime()
        day = "שני שלישי רביעי חמישי שישי שבת ראשון".split()[t.tm_wday]
        month = ("ינואר פברואר מרץ אפריל מאי יוני יולי אוגוסט ספטמבר אוקטובר נובמבר "
                 "דצמבר").split()[t.tm_mon - 1]
        day = day if day == "שבת" else "יום " + day
        self.spoken = f"היום {day} ה{t.tm_mday} ב{month}"
        return f"{day}, {t.tm_mday} ב{month} {t.tm_year}"

    def cmd_open(self, name):
        found = find_app(name, self.apps)
        place = find_place(name)
        if place and (not found or place[0] in FOLDERS or place[1] == BROWSER):
            found = place
        if not found:
            action = lookup(GLOBAL, "פתח " + name)
            if action:
                return self.cmd_do(action)
            near = sorted(self.apps, key=lambda a: -fuzz.ratio(skeleton(name), skeleton(a[0])))
            logging.info("No program for %r.  Nearest: %s", name, [a[0] for a in near[:4]])
            raise CommandError("לא מצאתי תוכנה")
        logging.info("Opening %r -> %r", name, found)
        launch(found[1])
        if found is place:
            self.spoken = "פותח " + place_name(found[0])
            return "פותח " + found[0]
        self.spoken = "מפעיל " + spoken_name(found[0])
        return "מפעיל " + found[0]

    def cmd_click(self, value):
        n, button = value
        if not self.targets:
            raise CommandError("קודם אמור מספרים")
        if not 1 <= n <= len(self.targets):
            raise CommandError("אין מספר כזה")
        l, t, r, b = self.targets[n - 1]
        self.later(self.hide_numbers)
        time.sleep(0.12)
        wait_talk_key_up()
        click((l + r) // 2, (t + b) // 2, button)

    # ---- closing ----
    def close(self):
        self.closing = True
        self.recording = None
        self.set_sound(False)
        if self.sound is not None:
            self.sound.normal.wait(1)
        try:
            if getattr(self, "bigger", None) and self.bigger.on:
                self.bigger.set(False)
        except Exception:
            logging.exception("Could not restore sizes")
        if self.appbar is not None:
            shell32.SHAppBarMessage(1, ctypes.byref(self.appbar))
        try:
            self.rec.close()
        except Exception:
            pass
        self.root.destroy()


def main():
    if sys.platform != "win32":
        sys.exit("This program runs on Windows only.")
    log = os.path.join(os.path.dirname(os.path.abspath(__file__)), "voice.log")
    handlers = [logging.FileHandler(log, encoding="utf-8")]
    if sys.stderr:
        sys.stderr.reconfigure(errors="replace")
        handlers.append(logging.StreamHandler())
    logging.basicConfig(level=logging.INFO, handlers=handlers,
                        format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.info("Start. Python %s", sys.version.split()[0])
    mutex = kernel32.CreateMutexW(None, False, "HebrewVoiceControl")
    if ctypes.get_last_error() == 183:
        sys.exit("The program is already running.")
    try:                                    # real pixels, before any window exists
        ctypes.WinDLL("shcore").SetProcessDpiAwareness(1)
    except (OSError, AttributeError):
        user32.SetProcessDPIAware()
    # Ctrl+C in the black window must not close the app
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    app = App()
    app.root.mainloop()
    # The worker may be inside the speech engine; do not wait for it
    logging.info("Closed")
    logging.shutdown()
    del mutex
    os._exit(app.exit_code)


if __name__ == "__main__":
    main()
