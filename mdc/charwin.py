"""Read your character from the game's own windows when you open them:
the Character Stat window (S), the Skill Inventory (K) and the Quest window
(Q, on its In Progress tab).

Each window is found by its title bar (a small picture match, cheap), then
only that window is read with OCR, and only when its pixels changed."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

import cv2
import numpy as np

from .config import assets_dir

# where each window's text sits, from the top-left of its title text (px at 1920x1080)
_STAT_BOX = (-10, -6, 530, 380)        # main panel + the DETAIL panel beside it
_SKILL_BOX = (-10, -6, 285, 520)
_QUEST_LIST = (-110, 36, 278, 470)     # from the active 'In Progress' tab
_QUEST_DETAIL = (240, -2, 410, 530)
_HELPER_BOX = (-2, 16, 312, 300)       # the Quest Helper list, from its title ('Quest Helper (2/5)')
# The Quest window is found by its 'QUEST' title (the 'In Progress' tab looks
# different when it's selected); the boxes above are from the tab, which sits
# this far from the title.
_TITLE_TO_TAB = (108, 27)
_THRESH = 0.85


@dataclass
class CharStats:
    level: int = 0
    job: str = ""
    str_: int = 0
    dex: int = 0
    int_: int = 0
    luk: int = 0
    attack_lo: int = 0
    attack_hi: int = 0
    magic: int = 0
    crit_rate: int = 0
    crit_dmg: int = 0          # as shown: 121 means crits hit for 121%
    accuracy: int = 0
    weapon_def: int = 0
    magic_def: int = 0
    hp_max: int = 0
    mp_max: int = 0
    raw: list = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return bool(self.int_ or self.magic or self.attack_hi)

    def as_dict(self) -> dict:
        return {"level": self.level, "job": self.job, "str": self.str_, "dex": self.dex, "int": self.int_,
                "luk": self.luk, "attack_lo": self.attack_lo, "attack_hi": self.attack_hi, "magic": self.magic,
                "crit_rate": self.crit_rate, "crit_dmg": self.crit_dmg, "accuracy": self.accuracy,
                "weapon_def": self.weapon_def, "magic_def": self.magic_def, "hp_max": self.hp_max,
                "mp_max": self.mp_max}


def _num(s: str) -> int:
    s = s.translate(str.maketrans({"O": "0", "o": "0", "l": "1", "I": "1", "S": "5", "B": "8"}))
    return int(re.sub(r"\D", "", s) or 0)


_N = r"([0-9OolISB,]+)"
_PATTERNS = {
    "level": re.compile(r"\bLEVEL\s*" + _N, re.I),
    "str_": re.compile(r"\bSTR\s*" + _N, re.I),
    "dex": re.compile(r"\bDE[XHK]\s*" + _N, re.I),
    "int_": re.compile(r"\bI[NH]T\s*" + _N, re.I),
    "luk": re.compile(r"\bLU[KX]\s*" + _N, re.I),
    "magic": re.compile(r"\bMAGIC\b(?!\s*DEF)\s*" + _N, re.I),
    "crit_rate": re.compile(r"CRIT\.?\s*RATE\s*" + _N, re.I),
    "crit_dmg": re.compile(r"CRIT\.?\s*DAMAGE\s*" + _N, re.I),
    "accuracy": re.compile(r"ACCURACY\s*" + _N, re.I),
    "weapon_def": re.compile(r"WEAPON\s*DEF\.?\s*" + _N, re.I),
    "magic_def": re.compile(r"MAGIC\s*DEF\.?\s*" + _N, re.I),
}
_HPMP = re.compile(r"\b(HP|MP)\s*" + _N + r"\s*/\s*" + _N, re.I)
_ATTACK = re.compile(r"\bATTACK\s*" + _N + r"\s*[-~]\s*" + _N, re.I)
_JOBS = (("ICE", "I/L Wizard"), ("FIRE", "F/P Wizard"), ("CLERIC", "Cleric"), ("MAGICIAN", "Magician"),
         ("FIGHTER", "Fighter"), ("PAGE", "Page"), ("SPEARMAN", "Spearman"), ("WARRIOR", "Warrior"),
         ("HUNTER", "Hunter"), ("CROSSBOW", "Crossbowman"), ("ARCHER", "Archer"), ("ASSASSIN", "Assassin"),
         ("BANDIT", "Bandit"), ("THIEF", "Rogue"), ("ROGUE", "Rogue"), ("BEGINNER", "Beginner"))


def parse_stats(lines: list[str]) -> CharStats:
    text = "  ".join(lines)
    st = CharStats(raw=lines)
    for name, rx in _PATTERNS.items():
        m = rx.search(text)
        if m:
            setattr(st, name, _num(m.group(1)))
    for m in _HPMP.finditer(text):
        if m.group(1).upper() == "HP":
            st.hp_max = _num(m.group(3))
        else:
            st.mp_max = _num(m.group(3))
    m = _ATTACK.search(text)
    if m:
        st.attack_lo, st.attack_hi = _num(m.group(1)), _num(m.group(2))
    up = text.upper()
    st.job = next((name for key, name in _JOBS if key in up), "")
    return st


def parse_skills(lines: list[str]) -> dict[str, int]:
    """Skill Inventory rows read as 'Cold Beam' then '27'."""
    out: dict[str, int] = {}
    prev = ""
    for line in lines:
        t = line.strip()
        if re.fullmatch(r"[0-9OolI]{1,2}", t) and prev:
            out[prev] = _num(t)
            prev = ""
            continue
        m = re.fullmatch(r"(.{3,40}?)\s+([0-9]{1,2})", t)      # name and level on one row
        if m and not re.search(r"SKILL\s*POINT", t, re.I):
            out[m.group(1).strip()] = int(m.group(2))
            prev = ""
            continue
        prev = t if re.search(r"[A-Za-z]{3}", t) and not re.search(r"SKILL\s*(POINT|INVENTORY)", t, re.I) else ""
    return out


class WindowReader:
    def __init__(self) -> None:
        self.quests: dict | None = None      # raw lines of the Quest window after read()
        self.tpl: dict[str, np.ndarray] = {}
        self.helper: list[str] | None = None   # Quest Helper lines after read()
        for name, file in (("stat", "stat_title"), ("skill", "skill_title"), ("quest", "quest_title"),
                           ("quest_win", "quest_window_title"), ("helper", "quest_helper_title")):
            p = assets_dir() / "ui" / f"{file}.png"
            img = cv2.imread(str(p), cv2.IMREAD_GRAYSCALE) if p.exists() else None
            if img is not None:
                self.tpl[name] = img
        self._digest: dict[str, bytes] = {}

    def find(self, frame: np.ndarray) -> dict[str, tuple[int, int]]:
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        found = {}
        for name, t in self.tpl.items():
            if gray.shape[0] < t.shape[0] or gray.shape[1] < t.shape[1]:
                continue
            r = cv2.matchTemplate(gray, t, cv2.TM_CCOEFF_NORMED)
            _, mx, _, loc = cv2.minMaxLoc(r)
            if mx >= _THRESH:
                found[name] = loc
        if "quest_win" in found:                 # the title is the reliable one: tab = title + offset
            t = found.pop("quest_win")
            found["quest"] = (t[0] + _TITLE_TO_TAB[0], t[1] + _TITLE_TO_TAB[1])
        return found

    def _crop(self, frame: np.ndarray, at: tuple[int, int], box) -> np.ndarray:
        x0, y0 = max(0, at[0] + box[0]), max(0, at[1] + box[1])
        return frame[y0:y0 + box[3], x0:x0 + box[2]]

    def _changed(self, name: str, img: np.ndarray) -> bool:
        small = cv2.resize(img, (96, 96), interpolation=cv2.INTER_AREA).tobytes()
        if self._digest.get(name) == small:
            return False
        self._digest[name] = small
        return True

    def read(self, ocr, frame: np.ndarray) -> tuple[CharStats | None, dict[str, int] | None]:
        """What the open windows show (None for a window that's closed or
        unchanged since the last read)."""
        found = self.find(frame)
        stats = skills = None
        if "stat" in found:
            img = self._crop(frame, found["stat"], _STAT_BOX)
            if self._changed("stat", img):
                st = parse_stats([l.text for l in ocr.read_lines(img, upscale=1.5)])
                stats = st if st.ok else None
        else:
            self._digest.pop("stat", None)
        if "skill" in found:
            img = self._crop(frame, found["skill"], _SKILL_BOX)
            if self._changed("skill", img):
                skills = parse_skills([l.text for l in ocr.read_lines(img, upscale=1.5)]) or None
        else:
            self._digest.pop("skill", None)
        self.helper = None
        if "helper" in found:
            img = self._crop(frame, found["helper"], _HELPER_BOX)
            if self._changed("helper", img):
                self.helper = [l.text for l in ocr.read_lines(img, upscale=1.5)]
        else:
            self._digest.pop("helper", None)
        self.quests = None
        if "quest" in found:
            lst = self._crop(frame, found["quest"], _QUEST_LIST)
            det = self._crop(frame, found["quest"], _QUEST_DETAIL)
            if self._changed("quest", np.concatenate([cv2.resize(lst, (96, 96)), cv2.resize(det, (96, 96))])):
                self.quests = {"list": [l.text for l in ocr.read_lines(lst, upscale=1.5)],
                               "detail": [l.text for l in ocr.read_lines(det, upscale=1.5)]}
        else:
            self._digest.pop("quest", None)
        return stats, skills
