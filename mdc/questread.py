"""Turn what the Quest window shows into quest ids.

The In Progress list shows chain names, often cut short ('Ronnie & the
Fairies Buildi...'). The detail panel of the selected quest shows the exact
step ('Last Material Delivery for Building a New House') and its progress
('Dragon Skin 2 / 10')."""
from __future__ import annotations

import re

_HEADER = re.compile(r"^[^\w]*[A-Za-z .'&-]+\(\s*\d+\s*\)\s*$")     # 'Ellinia (2)'
_NOISE = {"available", "in progress", "completed", "quest", "details", "de", "quest helper", "forfeit",
          "questsummary", "quest summary"}
_PROGRESS = re.compile(r"^(.{2,40}?)\s*(\d+)\s*/\s*(\d+)$")


def _norm(s: str) -> str:
    s = s.lower().replace("…", "...").strip()
    s = re.sub(r"\.{2,}$", "", s).strip()
    return " ".join(re.sub(r"[^a-z0-9&\[\]' ]+", " ", s).split())


def list_names(lines: list[str]) -> list[str]:
    out = []
    for t in lines:
        t = t.strip()
        if len(t) < 4 or _HEADER.match(t) or _norm(t) in _NOISE:
            continue
        out.append(t)
    return out


def match_name(gd, text: str) -> tuple[str, int | None]:
    """('chain', None) or ('quest', id) for one list entry (may be cut short)."""
    n = _norm(text)
    chains = {_norm(c["name"]): c for c in gd.chains.values()}
    quests = {_norm(q["name"]): q for q in gd.quests.values()}
    for pool, kind in ((chains, "chain"), (quests, "quest")):
        if n in pool:
            return (pool[n]["name"], None) if kind == "chain" else (pool[n]["name"], pool[n]["id"])
        hits = [k for k in pool if k.startswith(n)] if len(n) >= 8 else []    # cut short with '...'
        if len(hits) == 1:
            v = pool[hits[0]]
            return (v["name"], None) if kind == "chain" else (v["name"], v["id"])
    from rapidfuzz import fuzz, process
    best = process.extractOne(n, list(chains), scorer=fuzz.partial_ratio, score_cutoff=90)
    if best:
        return chains[best[0]]["name"], None
    best = process.extractOne(n, list(quests), scorer=fuzz.ratio, score_cutoff=88)
    if best:
        return quests[best[0]]["name"], quests[best[0]]["id"]
    return "", None


def detail_quest(gd, lines: list[str]) -> tuple[int | None, dict[str, str]]:
    """The exact quest the detail panel shows, and its progress lines."""
    text = " " + _norm(" ".join(lines)) + " "
    best = None
    for q in gd.quests.values():
        n = _norm(q["name"])
        if len(n) >= 6 and f" {n} " in text and (best is None or len(n) > len(_norm(best["name"]))):
            best = q
    progress = {}
    for t in lines:
        m = _PROGRESS.match(t.strip())
        if m and not t.lower().startswith("level"):
            progress[m.group(1).strip()] = f"{int(m.group(2))}/{int(m.group(3))}"
    return (best["id"] if best else None), progress


def resolve(gd, data: dict, pinned: dict[str, int]) -> tuple[list[int], dict[str, int], int | None, dict]:
    """Quest ids you have in progress, in the window's order.

    pinned: chain name -> the exact step seen in the detail panel before
    (kept between reads). Without one, a chain counts as its first step."""
    pinned = dict(pinned)
    qid, progress = detail_quest(gd, data.get("detail") or [])
    if qid:
        ch = gd.quests[qid].get("chain")
        if ch:
            pinned[ch] = qid
    ids: list[int] = []
    for t in list_names(data.get("list") or []):
        name, q = match_name(gd, t)
        if q:
            ids.append(q)
        elif name:
            chain = gd.chains.get(name)
            if chain:
                ids.append(pinned.get(name) or chain["quest_ids"][0])
    if qid and qid not in ids:
        ids.append(qid)
    seen, ordered = set(), []
    for i in ids:
        if i not in seen and i in gd.quests:
            seen.add(i)
            ordered.append(i)
    return ordered, pinned, qid, progress
