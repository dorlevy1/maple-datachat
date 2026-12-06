"""Turn OCR text into events. Patterns accept English and Spanish clients and
tolerate common OCR slips (O/0, l/1, missing spaces)."""
from __future__ import annotations

import re
from dataclasses import dataclass


def _num(s: str) -> int:
    s = s.translate(str.maketrans({"O": "0", "o": "0", "l": "1", "I": "1", "S": "5"}))
    return int(re.sub(r"[^\d]", "", s) or 0)


_N = r"([\dOolIS][\dOolIS,.\s]*)"

# 'EXP. 15,712 [33.28%]' / 'EXP 15712 (33.28%)'
EXPBAR = re.compile(r"EXP\.?\s*:?\s*" + _N + r"\s*[\[\(]\s*([\d.,]+)\s*%", re.I)
# the fast reader often sees the '[' as '1' or 'l': 'EXP. 46,727113.09%' (the commas fix where EXP ends)
EXPBAR_GLUED = re.compile(r"EXP\.?\s*:?\s*(\d{1,3}(?:,\d{3})+)\s*[1lI|\[\(\{]\s*(\d{1,2}[.,]\d{1,2})\s*%", re.I)
# 'Ganaste EXP (+41)', 'You have gained experience (+41)'
EXP_GAIN = re.compile(r"(?:exp|experien\w*)\D{0,12}\(\s*\+\s*" + _N + r"\)", re.I)
# 'Recibiste Mesos (+33)', 'You have gained mesos (+33)', '+47 Mesos'
MESO_GAIN = re.compile(r"(?:mesos?\D{0,6}\(\s*\+\s*" + _N + r"\)|\+\s*" + _N + r"\s*mesos?)", re.I)
# 'You have gained an item (Green Mushroom Cap)', 'Obtuviste ... (Item)'
DROP = re.compile(r"(?:item|objeto|art[ií]culo|obtuviste|drop)\w*\s*:?\s*\(?\s*([^()+]{2,40}?)\s*\)?$", re.I)
CHANNEL = re.compile(r"(?:ch|canal|channel)\.?\s*(\d{1,2})\b", re.I)
CHAT_MSG = re.compile(r"^\s*(?:\[(?P<tag>[^\]]{1,20})\]\s*)?(?P<name>[\w.\-]{2,16})\s?:\s*(?P<msg>.+)$")
CHAT_LOOSE = re.compile(r"^\s*(?P<tag>)(?P<name>[\w\-]{2,16})\s?[.;,]\s+(?P<msg>.+)$")
TRADE_HINT = re.compile(r"(?:\b[sb]\s?>|\b(?:wts|wtb|sell|buy|buying|selling|vendo|compro|pm me|dm me|offer)\b)", re.I)


@dataclass
class ExpBar:
    exp: int
    pct: float


@dataclass
class Event:
    kind: str          # exp | meso | drop | chat | system
    value: int = 0
    text: str = ""
    channel: str = ""  # for chat: global | trade | friend | party | all
    name: str = ""


def parse_expbar(text: str) -> ExpBar | None:
    text = text.replace(" ", " ")
    m = EXPBAR.search(text) or EXPBAR_GLUED.search(text)
    if not m:
        return None
    try:
        pct = float(m.group(2).replace(",", "."))
    except ValueError:
        return None
    exp = _num(m.group(1))
    if not 0 <= pct <= 100:
        return None
    return ExpBar(exp, pct)


def parse_pickup(text: str) -> Event | None:
    if m := MESO_GAIN.search(text):
        v = _num(m.group(1) or m.group(2))
        if 0 < v < 10_000_000:
            return Event("meso", v, text)
    if m := EXP_GAIN.search(text):
        v = _num(m.group(1))
        if 0 < v < 100_000_000:
            # 'Bonus EXP for PARTY (+4)' rides along with a kill's EXP: EXP, not a kill
            return Event("exp_bonus" if re.search(r"bon[uo]s|party", text, re.I) else "exp", v, text)
    if re.search(r"rec[ei]\w*ved\s*e\s*[xX]\s*[pP]", text, re.I) and not re.search(r"bon[uo]s|party", text, re.I):
        return Event("exp", 0, text)          # a kill whose number is hidden behind a monster
    if m := DROP.search(text):
        return Event("drop", 0, m.group(1).strip())
    return None


PARTY = re.compile(r"^\s*\[\s*(?:party|grupo)\s*\]\s*(?:(?P<name>[\w.\-]{2,16})\s?:\s*)?(?P<msg>.+)$", re.I)
# What you're typing: the chat bar shows the mode ('Party', 'All'...) then your text
TYPING = re.compile(r"^\s*(?:all|party|buddy|friend|guild|alliance|spouse|whisper|grupo|todos)(?![\w\]])\s*[:>]?\s*(?P<msg>.*)$", re.I)
# ...and OCR often glues the 'All' button to the text, or reads the button alone: 'A', 'Allwhos tl', 'Aiv!'
TYPING_GLUED = re.compile(r"^\s*(?:A|A[a-z]{1,3}!?|All[a-z].*)\s*$")
# party membership notices
PARTY_JOIN = re.compile(r"joined the party|(?:formed|created) a (?:new )?party|leader of the party|party's current item|have joined", re.I)
PARTY_LEAVE = re.compile(r"(?:you|you've|you have) left the party|party (?:has been )?disband|been expelled from the party|kicked from the party", re.I)


def parse_chat(text: str) -> Event:
    pm = PARTY.match(text)
    if pm:
        return Event("chat", 0, pm.group("msg").strip(), channel="party", name=pm.group("name") or "")
    if (TYPING.match(text) or TYPING_GLUED.match(text)) and not CHAT_MSG.match(text):
        return Event("typing", 0, text)
    m = CHAT_MSG.match(text)
    if not m and TRADE_HINT.search(text):
        # OCR sometimes reads the ':' after a name as '.' or ';' ('KsSS. S>SLOTS')
        m = CHAT_LOOSE.match(text)
    if not m:
        low = text.lower()
        kind = "friend" if ("[friend]" in low or "[amigo]" in low) else "system"
        return Event("chat", 0, text, channel=kind)
    tag = (m.group("tag") or "").lower()
    msg = m.group("msg")
    if tag in {"friend", "amigo"}:
        ch = "friend"
    elif tag in {"party", "grupo"}:
        ch = "party"
    elif TRADE_HINT.search(msg):
        ch = "trade"
    else:
        ch = "global"
    return Event("chat", 0, msg, channel=ch, name=m.group("name"))


LEVEL = re.compile(r"\bL[VvY]\s*[.:]?\s*([0-9OolI]{1,3})\b")


def parse_level(text: str) -> int | None:
    """'LV. 41', 'Lv.25 BellaSly', 'LV 41' -> the level."""
    m = LEVEL.search(text)
    if not m:
        return None
    v = _num(m.group(1))
    return v if 1 <= v <= 200 else None


def parse_channel(text: str) -> int | None:
    m = CHANNEL.search(text)
    return int(m.group(1)) if m else None
