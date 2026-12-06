"""English / Hebrew UI text.

    tr("Kills to level")                      -> "הריגות עד רמה"
    tr("{n} kills", n=f"{k:,}")               -> "190 הריגות"

The English text is the key; Hebrew comes from HE. Missing Hebrew falls
back to English. In Hebrew, every run of English/numbers inside a sentence
(an item name, "EXP 15,712 (33.28%)", "Win + Shift + S") is wrapped in a
Unicode left-to-right isolate, and the line starts with a right-to-left
mark, so mixed lines keep their word order instead of breaking apart.
"""
from __future__ import annotations

import re

LANG = "en"
LRI, PDI, RLM, LRM = "⁦", "⁩", "‏", "‎"

# a run that starts and ends with a Latin letter or digit, with the usual
# punctuation inside: "EXP. 12,345 [12.34%]", "Ant Tunnel IV", "Lv.22"
_LTR_RUN = re.compile(r"[A-Za-z0-9$+<\[(&][A-Za-z0-9$ .,:;'’!?%()\[\]+\-–×/&<>#=@_~*]*[A-Za-z0-9%)\]$>]|[A-Za-z0-9]")
# only real markup: game names like '<Bonus> 1st Accompaniment' are text
_TAG = re.compile(r"(</?(?:b|i|u|a|p|br|hr|div|span|font|img|small|big|table|tr|td|th)\b[^>]*>|&(?:nbsp|middot|hellip|mdash|ndash|rlm|lrm);)", re.I)


def set_lang(lang: str) -> None:
    global LANG
    LANG = "he" if lang == "he" else "en"


def is_rtl() -> bool:
    return LANG == "he"


_PAIRS = {")": "(", "]": "[", ">": "<"}


def _isolate_run(m: re.Match) -> str:
    """Wrap one English run, but leave a bracket whose partner sits outside
    the run (in the Hebrew text) outside the isolate, so it mirrors with
    the Hebrew: '(למשל Horny Mushroom)'."""
    run = m.group(0)
    head = tail = ""
    while run and run[-1] in _PAIRS and run.count(_PAIRS[run[-1]]) < run.count(run[-1]):
        tail = run[-1] + tail
        run = run[:-1].rstrip()
    while run and run[0] in "([<" and run.count({"(": ")", "[": "]", "<": ">"}[run[0]]) < run.count(run[0]):
        head += run[0]
        run = run[1:].lstrip()
    if not run:
        return m.group(0)
    return head + LRI + run + PDI + tail


def _isolate_text(s: str) -> str:
    return _LTR_RUN.sub(_isolate_run, s)


def bidi(s: str) -> str:
    """Make a Hebrew line with English inside render in the right order.
    Leaves HTML tags and entities alone. No-op in English."""
    if LANG != "he" or not s:
        return s
    parts = _TAG.split(s)
    out = "".join(p if _TAG.fullmatch(p) else _isolate_text(p) for p in parts)
    return RLM + out


def tr(text: str, **kw) -> str:
    t = HE.get(text, text) if LANG == "he" else text
    if kw:
        try:
            t = t.format(**kw)
        except (KeyError, IndexError, ValueError):
            t = text.format(**kw)
    return bidi(t) if LANG == "he" else t


HE: dict[str, str] = {
    # ---- window, tabs, header
    "Data Chat": "Data Chat",
    "Feed": "פיד", "Rates": "קצב", "Hunt": "ציד", "Quests": "משימות", "Channels": "ערוצים",
    "Reads your screen only · right-click for settings": "קורא רק את המסך · קליק ימני להגדרות",
    "Loading OCR models (a few seconds)…": "טוען את מנוע זיהוי הטקסט (כמה שניות)…",
    "OCR ready, reading the screen": "זיהוי הטקסט מוכן, קורא את המסך",
    "Game window found": "חלון המשחק נמצא",
    "Game window not found: reading the whole primary screen": "חלון המשחק לא נמצא: קורא את כל המסך הראשי",
    "error: {e}": "שגיאה: {e}",
    "● Live": "● פעיל", "⏸ Paused": "⏸ מושהה",
    "Ch {n}": "ערוץ {n}", "Ch ?": "ערוץ ?",
    "On map": "במפה", "players": "שחקנים",
    "Mesos 10 min": "מזוס 10 דק'", "Mesos 1 hour": "מזוס שעה", "EXP / hour": "EXP לשעה",
    "≈ {v}/h pace": "≈ {v} לשעה בקצב הזה", "session {v}": "בסשן {v}", "{v}%/h": "{v}% לשעה",
    # ---- feed
    "All": "הכול", "Global": "גלובלי", "Trade": "מסחר", "XP": "XP", "Drops": "דרופים", "Party": "פארטי",
    "+{v} EXP": "+{v} EXP",
    "Best of your skills (auto)": "הסקיל הכי חזק שלך (אוטומטי)", "from your Stat window {t}": "מחלון ה־Stat שלך {t}",
    "INT {v}": "INT {v}", "MAGIC {v}": "MAGIC {v}", "ATTACK {a}–{b}": "ATTACK {a}–{b}", "crit {r}% / {d}%": "קריטי {r}% / {d}%",
    "best skill here: {s} Lv.{l}": "הכי טוב כאן: {s} רמה {l}",
    "Open your Stat (S) and Skill (K) windows in the game once: the numbers fill in by themselves.":
        "פתח פעם אחת במשחק את חלון ה־Stat ‏(S) ואת חלון הסקילים (K): המספרים יתמלאו לבד.",
    "Read your Stat window: INT {i}, MAGIC {m}, ATTACK {a}–{b}": "נקרא חלון ה־Stat: ‏INT {i}, ‏MAGIC {m}, ‏ATTACK {a}–{b}",
    "Read your skills: {v}": "נקראו הסקילים: {v}",
    "<b>Your progress:</b> {v}": "<b>ההתקדמות שלך:</b> {v}", "Read your quests from the Quest window": "נקראו המשימות שלך מחלון המשימות",
    "Open the Quest window in the game (Q, In Progress tab): your quests show up here by themselves. Click a quest there to pin its exact step and progress.":
        "פתח במשחק את חלון המשימות (Q, לשונית In Progress): המשימות שלך יופיעו כאן לבד. לחיצה על משימה שם מקבעת את השלב המדויק וההתקדמות.",
    "It can come from {n} maps: tap one to see the way there": "אפשר להשיג את זה ב־{n} מפות: לחץ על מפה כדי לראות איך מגיעים",
    "named in the quest": "מוזכרת במשימה",
    "Your hits": "המכות שלך", "Your skill": "הסקיל שלך", "(type the numbers yourself)": "(להקליד ידנית)", "Lv.": "רמה", "Stat window range": "טווח בחלון ה־Stat", "Skill %": "% סקיל",
    "Hits per cast": "מכות לכל הטלה", "Skill element": "אלמנט הסקיל", "None": "ללא", "Fire": "אש", "Ice": "קרח",
    "Lightning": "ברק", "Poison": "רעל", "Holy": "קדוש", "Dark": "חושך", "Magic attack": "מתקפת קסם",
    "Monster HP": "חיי המפלצת", "Hits you for": "מורידה לך", "Your hit chance": "סיכוי פגיעה שלך", "Element": "אלמנט",
    "Lv.{lv} · DEF {p} / MDEF {d}": "רמה {lv} · הגנה {p} / הגנת קסם {d}",
    "{p}% of your HP · {n} hits to down you": "{p}% מה־HP שלך · {n} מכות עד שתיפול",
    "magic attack {a}–{b}": "מתקפת קסם {a}–{b}", "touch damage, after your DEF": "נזק מגע, אחרי ההגנה שלך",
    "before your DEF: open your Stat window (S)": "לפני ההגנה שלך: פתח את חלון ה־Stat (S)",
    "ACC {a} · {n} for 100%": "ACC {a} · צריך {n} ל־100%", "{n} ACC for 100%": "צריך {n} ACC ל־100%",
    "Neutral": "ניטרלית", "no element weakness": "בלי חולשה לאלמנט", "Weak: {e}": "חלשה ל{e}",
    "Immune: {e}": "חסינה ל{e}", "Resists: {e}": "עמידה ל{e}",
    "weak to your {s} (×1.25)": "חלשה ל־{s} שלך (×1.25)", "resists your {s}": "עמידה ל־{s} שלך",
    "none of your skills use it": "אף סקיל שלך לא משתמש בו",
    "Kills come from the EXP bar: each gain is split into this map's monsters by their EXP (60 = Fire Boar, 43 + 60 = one of each), so only your monster counts. In a party EXP is shared, so kills are estimated: fix them with −1 / +1.":
        "ההריגות נספרות מפס ה־EXP: כל תוספת מתפרקת למפלצות של המפה לפי ה־EXP שלהן (60 = Fire Boar, ‏43 + 60 = אחת מכל אחת), כך שרק המפלצת שלך נספרת. בפארטי ה־EXP מתחלק, אז ההריגות מוערכות: אפשר לתקן עם −1 / +1.",
    "Party: EXP is shared, so kills are estimated": "פארטי: ה־EXP מתחלק, אז ההריגות מוערכות",
    "Exact count: kills matched to this map's monsters": "ספירה מדויקת: כל הריגה מותאמת למפלצות של המפה",
    "Map not recognized yet: kills estimated from EXP": "המפה עוד לא זוהתה: ההריגות מוערכות לפי EXP",
    "party (shared EXP)": "פארטי (EXP משותף)",
    "▾ Minimize": "▾ מזער", "ref.": "ייחוס",
    "OSMLib reference rate (old MapleSEA drop tables): Classic World may differ": "סיכוי ייחוס מ־OSMLib (טבלאות הדרופ הישנות של MapleSEA): ב־Classic זה יכול להיות שונה",
    "Rate from OSMLib's reference tables (old MapleSEA, shown on MeowDB). Classic World may differ{seen}. Know a better number? Type it:":
        "הסיכוי מטבלאות הייחוס של OSMLib (‏MapleSEA הישן, מוצג ב־MeowDB). ב־Classic זה יכול להיות שונה{seen}. יודע מספר טוב יותר? הקלד אותו:",
    ": {n} players saw it drop in Classic": ": {n} שחקנים ראו שזה נופל ב־Classic", "Back": "אחורה", "Reload": "רענן", "Smaller": "הקטן", "Bigger": "הגדל",
    "Open in browser": "פתח בדפדפן", "Loading meso.watch…": "טוען את meso.watch…",
    "The built-in browser isn't available here ({e}). Use Open in browser.": "הדפדפן המובנה לא זמין כאן ({e}). השתמש ב'פתח בדפדפן'.", "Easy": "קל", "Doable": "אפשרי", "Hard": "קשה",
    "{n} casts": "{n} מכות", "You miss it every time: needs {n} ACC": "לא פוגע בה בכלל: צריך {n} ACC",
    "{p}% hit (ACC {n} for 100%)": "{p}% פגיעה (צריך {n} ACC ל־100%)", "1 cast": "מכה אחת", "{p}% hit": "{p}% פגיעה", "downs you in {n} hits": "מפילה אותך ב־{n} מכות",
    "can't hurt it (immune to your skills)": "אי אפשר לפגוע בה (חסינה לסקילים שלך)", "▸ Show": "▸ הצג", "Back to the quest grid": "חזרה לרשת המשימות", "Click to open the full guide": "לחץ לפתיחת המדריך המלא",
    "kill {n} {v}": "הרוג {n} {v}", "Talk / deliver": "שיחה / מסירה", "{n} notes inside": "{n} הערות בפנים", "{n} {v}": "{n} {v}",
    "seen dropping by {n} players": "{n} שחקנים ראו שזה נופל",
    "Drop rates: Classic Maple Wiki contributors (classicmaple.wiki), CC BY-NC-SA 4.0 · drops seen in game: MeowDB community (meowdb.com), used with permission · observed by players, so treat them as estimates":
        "סיכויי דרופ: תורמי Classic Maple Wiki ‏(classicmaple.wiki), CC BY-NC-SA 4.0 · דרופים שנראו במשחק: קהילת MeowDB ‏(meowdb.com), בשימוש באישור · נאסף על ידי שחקנים, אז אלה הערכות",
    "+{v} EXP · your kill{m}": "‎+{v} EXP · הריגה שלך{m}", "+{v} EXP · party member's kill": "‎+{v} EXP · הריגה של חבר פארטי",
    "Party: your kills are the white EXP lines": "פארטי: נספרות רק ההריגות שלך (שורות ה־EXP הלבנות)", "+{v} party bonus EXP": "‎+{v} EXP בונוס פארטי",
    "Per hit": "לכל מכה", "Hits to kill": "מכות להריגה", "One-cast kill": "הריגה בהטלה אחת",
    "Estimate: damage formula from MeowDB's Classic guide, monster DEF and elements from the game data.":
        "הערכה: נוסחת הנזק מהמדריך של MeowDB ל־Classic, ההגנה והאלמנטים של המפלצת מנתוני המשחק.",
    "read from your Stat window {t}": "נקרא מחלון ה־Stat שלך {t}", "typed by you": "הוקלד ידנית",
    "open your Stat window in the game": "פתח את חלון ה־Stat במשחק", "enter your damage range": "הכנס את טווח הנזק שלך",
    "immune to this element": "חסינה לאלמנט הזה", "DEF {d}": "הגנה {d}", "element ×{m}": "אלמנט ×{m}",
    "level gap ×{m}": "פער רמות ×{m}", "best {b} · worst {w}": "הכי טוב {b} · הכי גרוע {w}",
    "{n} casts usually": "בדרך כלל {n} הטלות", "chance per cast": "סיכוי בכל הטלה",
    "~{v} kills/h (estimate)": "~{v} הריגות לשעה (הערכה)",
    "▶  Start grinding this monster": "▶  להתחיל גריינד על המפלצת הזו", "Kills / hour": "הריגות לשעה",
    "Mesos": "מזוס", "EXP": "EXP", "■  Stop grinding": "■  לעצור גריינד", "{v} kills/min": "{v} הריגות לדקה",
    "{v}/h": "{v} לשעה", "<b>Drops:</b> {v}": "<b>דרופים:</b> {v}", "No drops picked up yet": "עוד לא נאספו דרופים",
    "Each 'You gained EXP' notice counts as a kill (or the EXP bar, when notices aren't visible).":
        "כל הודעת 'You gained EXP' נספרת כהריגה (או בר ה־EXP, כשההודעות לא נראות).", "Found the EXP bar on the screen": "מצאתי את בר ה־EXP במסך",
    "EXP": "EXP", "MESO": "מזו", "DROP": "דרופ", "CHAT": "צ'אט", "TRADE": "מסחר", "BUDDY": "חבר",
    "PARTY": "פארטי", "INFO": "מידע",
    "+{v} Mesos": "+{v} מזוס", "Drop: {v}": "דרופ: {v}", "Map: {v}": "מפה: {v}", "Channel {v}": "ערוץ {v}",
    # ---- rates
    "Mesos · last 10 min": "מזוס · 10 דק' אחרונות", "Mesos · last hour": "מזוס · שעה אחרונה",
    "Mesos / hour (avg)": "מזוס לשעה (ממוצע)", "Mesos this session": "מזוס בסשן",
    "EXP · last 10 min": "EXP · 10 דק' אחרונות", "EXP · last hour": "EXP · שעה אחרונה",
    "EXP / hour (avg)": "EXP לשעה (ממוצע)", "Time to level": "זמן לרמה הבאה",
    "Kills this session": "הריגות בסשן", "Hunting time": "זמן ציד",
    "what you picked up": "מה שאספת", "wall clock, breaks included": "לפי השעון, כולל הפסקות",
    "active hunting only": "רק זמן ציד פעיל", "{v}% of a level": "{v}% מרמה", "at this pace": "בקצב הזה",
    "{v} EXP each": "{v} EXP להריגה", "of {v} online": "מתוך {v} מחובר",
    # ---- channels
    "Current channel": "ערוץ נוכחי", "of": "מתוך",
    "BEST KNOWN FOR THIS MAP": "הכי טוב שידוע למפה הזאת",
    "No fresh data yet": "אין עדיין נתונים עדכניים",
    "Every channel you visit gets recorded": "כל ערוץ שאתה מבקר בו נרשם",
    "Channel {ch} · {n} players": "ערוץ {ch} · {n} שחקנים", "Channel {ch} · 1 player": "ערוץ {ch} · שחקן אחד",
    "seen {n} min ago": "נראה לפני {n} דק'",
    "CH": "ערוץ", "PLAYERS": "שחקנים", "SEEN": "נראה", "AVG NOW": "ממוצע עכשיו",
    "never": "אף פעם", "now": "עכשיו", "{n} min": "{n} דק'",
    # ---- menu
    "Set up regions (Win+Shift+S)…": "הגדרת אזורים (Win+Shift+S)…",
    "Set up regions, full screen…": "הגדרת אזורים, מסך מלא…",
    "Reset session": "איפוס סשן", "Quit": "יציאה", "Language": "שפה",
    "English": "English", "עברית": "עברית",
    # ---- time
    "{h}h {m}m": "{h} ש' {m} ד'",
    # ---- hunt
    "Type a monster name (e.g. Horny Mushroom)": "הקלד שם מפלצת (למשל Horny Mushroom)",
    "Pick a monster": "בחר מפלצת", "drops": "דרופים",
    "Lv.{lv} · HP {hp} · EXP {exp}{boss}": "רמה {lv} · HP {hp} · EXP {exp}{boss}", " · BOSS": " · בוס",
    "Reading the game window directly: works even with other windows on top":
        "קורא ישירות מחלון המשחק: עובד גם כשחלון אחר מכסה אותו",
    "Channel {v} (from the Change Channel window)": "ערוץ {v} (מחלון החלפת הערוץ)",
    "Best maps: {v}": "המפות הכי טובות: {v}", "Best maps:": "המפות הכי טובות:", "• {v}": "• {v}", "No fixed spawn (summoned or event)": "אין ספאון קבוע (מזומן או אירוע)",
    "Kills to level": "הריגות לרמה", "EXP per kill": "EXP להריגה", "At your pace": "בקצב שלך",
    "{v}K EXP left": "נשארו {v}K EXP", "needs the EXP bar": "צריך את פס ה-EXP",
    "as seen in game": "כפי שנראה במשחק", "from game data": "מנתוני המשחק",
    "{v} kills/h": "{v} הריגות לשעה", "keep hunting": "המשך לצוד",
    "Pick a monster to see what it drops.": "בחר מפלצת כדי לראות מה היא מפילה.",
    "No drop table for this monster yet. Hunt it with the tool open: every drop you pick up is recorded here with your own rate.":
        "אין עדיין טבלת דרופים למפלצת הזאת. צוד אותה כשהכלי פתוח: כל דרופ שתאסוף יירשם כאן עם הסיכוי שלך.",
    "Equipment": "ציוד", "Scrolls": "מגילות", "Potions & Use": "שיקויים ושימוש", "Ammo": "תחמושת",
    "Ores": "עפרות", "Materials": "חומרים", "Mesos": "מזוס", "Other": "אחר",
    "{name}: click for drop stats": "{name}: לחץ לסטטיסטיקות דרופ",
    "1 in {n} · {p}": "1 ל-{n} · {p}", "rate unknown": "סיכוי לא ידוע", "you: {n}": "אתה: {n}",
    "req. Lv.{n}": "דורש רמה {n}",
    "Drop rate": "סיכוי דרופ", "per kill": "להריגה", "1 in": "1 ל-", "kills on average": "הריגות בממוצע",
    "50% chance": "סיכוי 50%", "90% chance": "סיכוי 90%", "99% chance": "סיכוי 99%", "kills": "הריגות",
    "Amount": "כמות", "per drop": "לדרופ",
    "No drop rate on record. Type one if you know it (MeowDB lists many):":
        "אין סיכוי רשום. הקלד אם אתה יודע (ב-MeowDB יש הרבה):",
    "e.g. 1/500 or 0.2%": "למשל 1/500 או 0.2%",
    "<b>Where the rate comes from:</b> {d} in {k} kills{when}{build}. With that sample the real rate is likely between {lo} and {hi}.":
        "<b>מאיפה הסיכוי:</b> {d} ב-{k} הריגות{when}{build}. עם מדגם כזה הסיכוי האמיתי כנראה בין {lo} ל-{hi}.",
    "{n} drops": "{n} דרופים", "1 drop": "דרופ אחד",
    "Small sample: take this rate as a rough guess.": "מדגם קטן: התייחס לסיכוי כהערכה גסה.",
    "<b>Your record:</b> {d} in {k} kills{pct}": "<b>הנתונים שלך:</b> {d} ב-{k} הריגות{pct}",
    "<b>Your past grinds:</b> {v}": "<b>גריינדים קודמים:</b> {v}",
    "got it at {n}": "קיבלת ב-{n}", "stopped at {n}": "עצרת ב-{n}", " · average {n} kills": " · ממוצע {n} הריגות",
    "▶  Start grind": "▶  התחל גריינד", "Wiki page": "דף בויקי", "MeowDB": "MeowDB",
    "GRINDING": "בגריינד", "from {v}": "מ-{v}",
    "set a drop rate to see progress": "הזן סיכוי כדי לראות התקדמות",
    "{n} kills": "{n} הריגות",
    "{p}% done": "{p}% הושלם", "{p}% · past the average": "{p}% · מעבר לממוצע",
    "{d}% done · {l}% to go · {n} / ~{t} kills": "{d}% הושלם · נשארו {l}% · {n} / ~{t} הריגות",
    "{n} kills · {x} past the average of {t}": "{n} הריגות · {x} מעבר לממוצע של {t}",
    "<b>{c}%</b> of players would have it by now. 50% mark in <b>{a}</b> kills, 90% mark in <b>{b}</b>.":
        "<b>{c}%</b> מהשחקנים כבר היו מקבלים את זה. לנקודת 50% נשארו <b>{a}</b> הריגות, ל-90% <b>{b}</b>.",
    " At {k} kills/h the average is about {m} min away.": " בקצב של {k} הריגות לשעה, הממוצע בעוד כ-{m} דק'.",
    "🎉 Got it!": "🎉 קיבלתי!", "Stop": "עצור",
    "Kills count by themselves from the EXP bar; it stops when the drop shows up in your pickups.":
        "ההריגות נספרות לבד מפס ה-EXP; הגריינד נעצר כשהדרופ מופיע בהודעות האיסוף.",
    "🎉 Got {item} after {n} kills!": "🎉 קיבלת {item} אחרי {n} הריגות!",
    "Drop rates: Classic Maple Wiki contributors (classicmaple.wiki), CC BY-NC-SA 4.0 · observed by players, so treat them as estimates":
        "סיכויי דרופ: Classic Maple Wiki contributors (classicmaple.wiki), CC BY-NC-SA 4.0 · נאספו משחקנים, אז אלה הערכות",
    # ---- quests
    "Your level": "הרמה שלך", "Clear all": "נקה הכול", "Lv. ": "רמה ",
    "Add a quest you have (type its name)": "הוסף משימה שיש לך (הקלד את השם)",
    "Loading game data…": "טוען נתוני משחק…",
    "Add the quests you have. Each one becomes a step-by-step guide: the map, where the NPC stands, where the monsters spawn, hidden portals and the way there.":
        "הוסף את המשימות שיש לך. כל אחת הופכת למדריך צעד-אחר-צעד: המפה, איפה ה-NPC עומד, איפה המפלצות מופיעות, פורטלים נסתרים והדרך לשם.",
    "Your plan": "התוכנית שלך", "ONE TRIP, IN THIS ORDER": "סיבוב אחד, בסדר הזה", "Tip: {v}": "טיפ: {v}",
    "Lv.{n}": "רמה {n}", "Remove this quest": "הסר את המשימה", "REWARD": "פרס",
    "{n} EXP": "{n} EXP", "{n} mesos": "{n} מזוס", "Next in the chain: {v}": "הבאה בשרשרת: {v}",
    "<b>Getting there:</b> go to <b>{a}</b>, then {b} <span style='color:{c}'>({n} maps)</span>":
        "<b>איך מגיעים:</b> לך ל-<b>{a}</b>, ואז {b} <span style='color:{c}'>({n} מפות)</span>",
    "Hidden portal here (purple ?): {v}": "יש כאן פורטל נסתר (? סגול): {v}",
    "{v} on MeowDB": "{v} ב-MeowDB",
    "Talk to {v}": "דבר עם {v}", "Back to {v}": "חזור ל-{v}", "Hand in the quest": "הגש את המשימה",
    "Kill {n} {v}": "הרוג {n} {v}", "Collect {n} {v}": "אסוף {n} {v}",
    "Collect {n} {v} (dropped by {m})": "אסוף {n} {v} (נופל מ-{m})", "Get {n} {v}": "השג {n} {v}",
    "Not a monster drop: bought, crafted or from another quest": "לא נופל ממפלצת: קונים, מייצרים או ממשימה אחרת",
    "No fixed spawn: summoned or event monster": "אין ספאון קבוע: מפלצת מזומנת או של אירוע",
    "Crowded? Also at: {v}": "צפוף? יש גם ב: {v}",
    "Needs level {n} (you are {m})": "דורש רמה {n} (אתה ברמה {m})",
    "{v} is Lv.{n}: strong for your level": "{v} ברמה {n}: חזקה לרמה שלך",
    "{v}: not a monster drop (NPC, shop or another quest)": "{v}: לא נופל ממפלצת (NPC, חנות או משימה אחרת)",
    "{v}: no monster source in our data (NPC, crafting, another quest, or a drop we don't have yet)":
        "{v}: אין לנו מקור ממפלצת בנתונים (NPC, ייצור, משימה אחרת, או דרופ שעוד לא אצלנו)",
    "{v} counts for {n} quests at once: {q}": "{v} נספר ל-{n} משימות בבת אחת: {q}",
    "Turn in {q} together at {g}": "הגש את {q} יחד אצל {g}",
    "{v}: drop rate is random, pick it up while you do the kill quests; check the rate on MeowDB":
        "{v}: הדרופ אקראי, אסוף אותו תוך כדי משימות ההריגה; את הסיכוי אפשר לבדוק ב-MeowDB",
    "These quests give {n} EXP in total": "המשימות האלה נותנות {n} EXP בסך הכול",
    "kill {n} {v} ({q})": "הרוג {n} {v} ({q})", "collect {n} {v} ({q})": "אסוף {n} {v} ({q})",
    "1 random of {n} (e.g. {v}, {p}% each)": "אחד אקראי מתוך {n} (למשל {v}, {p}% כל אחד)",
    "you pick one: {v}": "בוחרים אחד: {v}", " +{n} more": " ועוד {n}",
    "Loading map…": "טוען מפה…", "Click for the big map": "לחץ למפה גדולה",
    "Hidden shortcut": "קיצור דרך נסתר", "Hidden portal to {v}": "פורטל נסתר אל {v}", "To {v}": "אל {v}",
    "Hidden portals here: {v}": "פורטלים נסתרים כאן: {v}",
    "monster spawn": "ספאון מפלצות", "NPC": "NPC", "portal": "פורטל", "hidden portal (press Up there)": "פורטל נסתר (חץ למעלה שם)",
    # ---- regions / onboarding
    "the game's chat box": "תיבת הצ'אט של המשחק",
    "the pickup messages on the right (You gained EXP / mesos / an item)": "ההודעות בצד ימין (קיבלת EXP / מזוס / חפץ)",
    "the EXP text on the bottom bar, e.g. EXP. 15,712 [33.28%]": "הטקסט של ה-EXP בפס התחתון, למשל EXP. 15,712 [33.28%]",
    "the minimap itself, without its title bar": "המינימפה עצמה, בלי שורת הכותרת",
    "the map name at the top of the minimap": "שם המפה בראש המינימפה",
    "the channel number, if it shows on screen": "מספר הערוץ, אם הוא מופיע על המסך",
    "chat": "צ'אט", "pickup messages": "הודעות איסוף", "EXP bar": "פס EXP", "minimap": "מינימפה",
    "map name": "שם מפה", "channel": "ערוץ", "level": "רמה",
    "the LV number on the bottom bar": "מספר ה-LV בפס התחתון",
    "Crop the LV badge with your level at the left of the bottom bar, e.g. LV. 41.":
        "סמן את תג ה-LV עם הרמה שלך, בצד שמאל של הפס התחתון, למשל LV. 41.",
    "Reads level {n}": "נקראה רמה {n}",
    "No level found here (saw “{v}”). Crop the LV. 41 badge.": "לא נמצאה כאן רמה (ראיתי “{v}”). סמן את התג LV. 41.",
    "Crop the chat line(s) with the messages, not the tabs or the input line. It can stay at one line: every message passes through it and Data Chat keeps them all.":
        "סמן את שורת הצ'אט עם ההודעות, בלי הטאבים ובלי שורת ההקלדה. אפשר להשאיר את הצ'אט בשורה אחת: כל הודעה עוברת בה, ו-Data Chat שומר את כולן.",
    "Level {n} (read from the screen)": "רמה {n} (נקראה מהמסך)",
    "Crop the chat box with its text lines, not the tabs or the input line. Leave it open while you play.":
        "סמן את האזור עם שורות הצ'אט, בלי הטאבים ובלי שורת ההקלדה. השאר את הצ'אט פתוח בזמן המשחק.",
    "Crop the empty area on the right where 'You gained EXP / mesos / an item' messages pop up. Make it tall: a few messages stack there.":
        "סמן את האזור בצד ימין שבו קופצות ההודעות על EXP, מזוס וחפצים. עדיף גבוה: כמה הודעות נערמות שם.",
    "Crop just the EXP text on the bottom bar, e.g. EXP. 15,712 [33.28%], with a little margin.":
        "סמן רק את הטקסט של ה-EXP בפס התחתון, למשל EXP. 15,712 [33.28%], עם קצת שוליים.",
    "Open the minimap fully (press + on it) and crop the map picture, without its title bar.":
        "פתח את המינימפה עד הסוף (לחיצה על +) וסמן את התמונה של המפה, בלי שורת הכותרת.",
    "Crop the map's name at the top of the minimap. Leave room for long names.":
        "סמן את שם המפה בראש המינימפה. השאר מקום לשמות ארוכים.",
    "If your channel number is shown somewhere, crop it. Otherwise skip.":
        "אם מספר הערוץ מופיע איפשהו על המסך, סמן אותו. אחרת דלג.",
    "SETUP {i} OF {n}": "הגדרה {i} מתוך {n}", " · optional": " · לא חובה",
    "Crop {v}": "סמן את {v}",
    "Press <b>Win + Shift + S</b> in the game and drag a box around it, or use the button. That's all: it's picked up by itself.":
        "לחץ <b>Win + Shift + S</b> בתוך המשחק וגרור ריבוע מסביב, או השתמש בכפתור. זהו, הכלי קולט את זה לבד.",
    "Back": "חזור", "Skip": "דלג", "Keep current": "השאר כמו שהיה", "Next": "הבא",
    "Use the area you set up last time": "להשתמש באזור שהגדרת בפעם הקודמת",
    "✂  Crop now": "✂  סמן עכשיו", "Close setup": "סגור את ההגדרה",
    "Drag this window anywhere so it doesn't cover what you crop.": "אפשר לגרור את החלון הזה, כדי שלא יסתיר את מה שמסמנים.",
    "Waiting for your crop…": "מחכה לסימון שלך…", "Drag a box around it…": "גרור ריבוע מסביב…",
    "ALL SET": "הכול מוכן", "Ready to go": "אפשר להתחיל",
    "Set up: {v}.\nChange any of them later from the right-click menu.":
        "הוגדרו: {v}.\nאפשר לשנות כל אחד אחר כך מתפריט הקליק הימני.",
    "Start Data Chat": "הפעל את Data Chat",
    "Couldn't find that crop in the game window. Keep the game visible and crop inside it, then try again.":
        "לא מצאתי את הסימון הזה בחלון המשחק. ודא שהמשחק גלוי, סמן בתוכו ונסה שוב.",
    "Found it · checking that it reads…": "נמצא · בודק שזה נקרא…",
    "{msg} Crop again, or press Next to keep it.": "{msg} סמן שוב, או לחץ 'הבא' כדי להשאיר.",
    "Minimap found · {n} other players on it right now": "המינימפה זוהתה · {n} שחקנים אחרים עליה עכשיו",
    "Read a pickup: “{v}”": "נקראה הודעה: “{v}”",
    "Saved. Mesos, EXP and drops will be read from here.": "נשמר. מזוס, EXP ודרופים ייקראו מכאן.",
    "Reads EXP {e} ({p}%)": "נקרא EXP {e} ({p}%)",
    "Couldn't read EXP numbers here (saw “{v}”). Crop the EXP. 12,345 [12.34%] text.":
        "לא הצלחתי לקרוא כאן מספרי EXP (ראיתי “{v}”). סמן את הטקסט EXP. 12,345 [12.34%].",
    "Reads {n} lines, e.g. “{v}”": "נקראו {n} שורות, למשל “{v}”",
    "No text found. Crop the part of the chat box with messages in it.": "לא נמצא טקסט. סמן את החלק של הצ'אט שיש בו הודעות.",
    "No channel number found (saw “{v}”)": "לא נמצא מספר ערוץ (ראיתי “{v}”)",
    "No map name found here.": "לא נמצא כאן שם מפה.", "Saved": "נשמר",
    "Saved (couldn't check it: {e})": "נשמר (לא הצלחתי לבדוק: {e})",
    "Language / שפה": "Language / שפה", "✓ {msg}": "✓ {msg}",
    "dropped by {m}": "נופל מ-{m}", "Getting there ({n} maps):": "איך מגיעים ({n} מפות):",
    "Start in {v}": "מתחילים ב-{v}",
    # calibrator (full screen)
    "Setup {i}/{n}: box {v}": "הגדרה {i}/{n}: סמן בריבוע את {v}",
    "Drag a box and let go to save.   Backspace or right-click = back.   Esc = cancel":
        "גרור ריבוע ושחרר כדי לשמור.   Backspace או קליק ימני = שלב אחורה.   Esc = ביטול",
    "   S = skip (optional)": "   S = דלג (לא חובה)",
}
