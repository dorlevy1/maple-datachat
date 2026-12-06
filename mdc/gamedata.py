"""Game data from the OSMS Data Explorer public dataset (CC BY 4.0).

Monsters, quests, maps, NPCs and items, extracted from the Classic World
client. Drop tables are decided by the server, so they are NOT in this
data: drop rates are entered by hand (see the Hunt tab).

Credit (required by the licence, shown in the UI):
    Data from OSMS Data Explorer (https://osmsdataexplorer.com), CC BY 4.0
Game content (names, text, stats, images) is (c) Nexon.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import threading
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from .config import app_dir, assets_dir

BASE = "https://osmsdataexplorer.com/data/api/v1/"
FILES = ("monsters.json", "quests.json", "maps.json", "npcs.json", "items.json", "quest_chains.json",
         "skills.json")
CREDIT = "Data: OSMS Data Explorer (osmsdataexplorer.com), CC BY 4.0 · Game content © Nexon"
MEOWDB_MOB = "https://meowdb.com/msclassic/monsters/{id}"
UA = {"User-Agent": "MapleDataChat/0.2 (personal overlay)"}


def _get(url: str, timeout: float = 20) -> bytes:
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def cache_dir() -> Path:
    d = app_dir() / "gamedata"
    if not d.exists():
        d.mkdir(parents=True)
        _seed(d)
    return d


def _seed(d: Path) -> None:
    """First run of an installed copy: start from the data shipped with it,
    so everything works offline until the first update."""
    src = assets_dir() / "gamedata"
    if not src.is_dir():
        return
    import shutil
    for f in src.glob("*.json"):
        if not (d / f.name).exists():
            try:
                shutil.copyfile(f, d / f.name)
            except OSError:
                pass


def update(log=logging.info) -> bool:
    """Download the files whose sha256 changed (per meta.json). Safe to call
    on every start: it costs one small request when nothing changed."""
    d = cache_dir()
    try:
        meta = json.loads(_get(BASE + "meta.json"))
    except Exception as e:  # offline: keep using the cached copy
        log(f"gamedata: offline ({e}); using cache")
        return False
    changed = False
    for name in FILES:
        want = meta.get("files", {}).get(name, {}).get("sha256")
        path = d / name
        if path.exists() and want and hashlib.sha256(path.read_bytes()).hexdigest() == want:
            continue
        try:
            data = _get(BASE + name, timeout=60)
            path.write_bytes(data)
            changed = True
            log(f"gamedata: updated {name}")
        except Exception as e:
            log(f"gamedata: {name} failed: {e}")
    return changed


@dataclass
class Spawn:
    map_id: int
    map_name: str
    count: int
    region: str


class GameData:
    def __init__(self) -> None:
        d = cache_dir()

        def load(name):
            p = d / name
            return json.loads(p.read_text(encoding="utf-8")) if p.exists() else []

        self.mobs = {m["id"]: m for m in load("monsters.json")}
        self.quests = {q["id"]: q for q in load("quests.json")}
        self.maps = {m["id"]: m for m in load("maps.json")}
        self.npcs = {n["id"]: n for n in load("npcs.json")}
        self.items = {i["id"]: i for i in load("items.json")}
        self.chains = {c["name"]: c for c in load("quest_chains.json")}
        self.skills = {k["id"]: k for k in load("skills.json")}
        self.droppers: dict[str, list[str]] = {}     # filled in by DropData (wiki drop tables)
        self._mob_names_desc = sorted(self.mobs.values(), key=lambda m: -len(m["name"]))

    @property
    def ok(self) -> bool:
        return bool(self.mobs)

    # ---------- monsters ----------
    def mob_label(self, m: dict) -> str:
        """Unique, human label: duplicate names get their level."""
        dup = sum(1 for x in self.mobs.values() if x["name"] == m["name"]) > 1
        return f'{m["name"]} (Lv.{m.get("level", "?")})' if dup else m["name"]

    def mob_by_label(self, label: str) -> dict | None:
        for m in self.mobs.values():
            if self.mob_label(m).lower() == label.strip().lower():
                return m
        low = label.strip().lower()
        hits = [m for m in self.mobs.values() if m["name"].lower() == low]
        return hits[0] if hits else None

    def spawns(self, mob: dict) -> list[Spawn]:
        out = []
        for s in mob.get("spawns", []):
            mp = self.maps.get(s["map_id"], {})
            out.append(Spawn(s["map_id"], mp.get("name", f'Map {s["map_id"]}'), s.get("count", 0),
                             mp.get("region", "")))
        return sorted(out, key=lambda s: -s.count)

    def maps_named(self, name: str) -> list[int]:
        """Map ids for a map name as OCR read it ('Deep ValleyI', 'RockyRoad I')."""
        def norm(t: str) -> str:
            return re.sub(r"[^a-z0-9]", "", (t or "").lower())
        key = norm(name)
        if len(key) < 3:
            return []
        if not hasattr(self, "_map_norm"):
            self._map_norm: dict[str, list[int]] = {}
            for mid, mp in self.maps.items():
                self._map_norm.setdefault(norm(mp.get("name")), []).append(mid)
        if key in self._map_norm:
            return self._map_norm[key]
        from rapidfuzz import fuzz, process
        hit = process.extractOne(key, list(self._map_norm), scorer=fuzz.ratio, score_cutoff=92)
        return self._map_norm[hit[0]] if hit else []

    def monsters_on_map(self, name: str) -> list[dict]:
        ids = set(self.maps_named(name))
        if not ids:
            return []
        return [m for m in self.mobs.values() if any(s.get("map_id") in ids for s in m.get("spawns") or [])]

    def mob_for_item(self, item: dict) -> dict | None:
        """Quest items like 'Horny Mushroom Cap' come from the monster whose
        name they start with (or name in their description). Drop tables
        aren't in the client, so this is a best guess, longest name first."""
        name = item.get("name", "")
        desc = item.get("description", "")
        for m in self._mob_names_desc:
            if name.startswith(m["name"] + " ") or re.search(rf"\b{re.escape(m['name'])}\b", desc):
                return m
        return None

    # ---------- where an item comes from ----------
    def mobs_mentioned(self, text: str) -> list[dict]:
        """Monsters a quest text talks about ('fairies' -> Fairy 1..4)."""
        low = " " + re.sub(r"[^a-z0-9' ]+", " ", text.lower()) + " "
        out = []
        for m in self.mobs.values():
            base = re.sub(r"\s*\d+$", "", m["name"]).lower()
            forms = {base, base + "s", base + "es"}
            if base.endswith("y"):
                forms.add(base[:-1] + "ies")
            if any(f" {f} " in low for f in forms if len(f) >= 4):
                out.append(m)
        return out

    def maps_mentioned(self, text: str) -> list[int]:
        low = text.lower()
        found, taken = [], []
        for mid, mp in sorted(self.maps.items(), key=lambda kv: -len(kv[1].get("name") or "")):
            n = (mp.get("name") or "").lower()
            if len(n) < 6:
                continue
            for mt in re.finditer(rf"(?<![\w]){re.escape(n)}(?![\w])", low):
                if any(a <= mt.start() < b for a, b in taken):
                    continue                     # inside a longer map name already matched
                taken.append((mt.start(), mt.end()))
                found.append(mid)
                break
        return found

    def item_options(self, item: dict, quest: dict | None = None) -> list[dict]:
        """Maps where you can get a quest item, best first:
        [{map_id, map_name, mobs: [(name, count)], total}]. Sources: monsters
        seen dropping it, the monster it's named after, and the monsters and
        maps the quest text names."""
        mobs: dict[int, dict] = {}
        m = self.mob_for_item(item)
        if m:
            mobs[m["id"]] = m
        for name in self.droppers.get((item.get("name") or "").lower(), []):
            for mm in self.mobs.values():
                if mm["name"].lower() == name.lower():
                    mobs[mm["id"]] = mm
        # only when nothing else is known: the item's own text, or a quest sentence
        # that names this item, may name the monster ('Ligator Skins from the Ligators')
        stem = re.escape((item.get("name") or "").lower().rstrip("s")[:max(4, len(item.get("name") or "") - 2)])
        sents = [x for x in re.split(r"(?<=[.!?\n])\s*", (quest or {}).get("description", "") or "")
                 if stem and re.search(stem, x.lower())]
        text = " ".join([item.get("description", "") or ""] + sents)
        if not mobs:
            for mm in self.mobs_mentioned(text):
                mobs.setdefault(mm["id"], mm)
        said = self.maps_mentioned((quest or {}).get("description", ""))
        by_map: dict[int, dict] = {}
        # the quest names a map where these monsters live: just those maps (a
        # town named in the story, 'a friend in Ellinia', doesn't filter anything)
        hunt = {sp.map_id for mm in mobs.values() for sp in self.spawns(mm)}
        said = [mid for mid in said if mid in hunt] or ([] if hunt else said)
        for mm in mobs.values():
            for sp in self.spawns(mm):
                if said and sp.map_id not in said:
                    continue
                o = by_map.setdefault(sp.map_id, {"map_id": sp.map_id, "map_name": sp.map_name, "mobs": [], "total": 0})
                o["mobs"].append((mm["name"], sp.count))
                o["total"] += sp.count
        if not by_map:                        # only maps named in the text, no monster known: show those
            for mid in said:
                if mid in self.maps and not self.maps[mid].get("is_town"):
                    by_map[mid] = {"map_id": mid, "map_name": self.maps[mid]["name"], "mobs": [], "total": 0}
        return sorted(by_map.values(), key=lambda o: -o["total"])

    def npc_where(self, npc_id: int) -> str:
        n = self.npcs.get(npc_id)
        if not n:
            return ""
        maps = [self.maps.get(i, {}).get("name", "") for i in n.get("maps", [])]
        return f'{n["name"]} ({", ".join(m for m in maps if m)})' if maps else n["name"]


# ---------- images: downloaded once, kept in data/gamedata/img ----------
_img_lock = threading.Lock()


def cached_image(url: str) -> Path | None:
    """The local copy if it's already downloaded (never blocks)."""
    if not url:
        return None
    p = cache_dir() / "img" / url.rsplit("/", 1)[-1]
    return p if p.exists() else None


def image_path(url: str) -> Path | None:
    """Local copy of an OSMS image, downloading it the first time. Only
    osmsdataexplorer.com URLs are fetched."""
    if not url or not url.startswith("https://osmsdataexplorer.com/"):
        return None
    d = cache_dir() / "img"
    d.mkdir(exist_ok=True)
    p = d / url.rsplit("/", 1)[-1]
    if p.exists():
        return p
    with _img_lock:
        try:
            p.write_bytes(_get(url))
            return p
        except Exception:
            return None


# ---------- maps: markers and routes ----------
HIDDEN_TYPES = {1, 10, 11}   # invisible portals: no swirl in game, press Up on the spot
VISIBLE_TYPES = {2, 6}


@dataclass
class Marker:
    kind: str          # 'mob' | 'npc' | 'portal' | 'hidden'
    x: int
    y: int
    label: str = ""


def map_markers(gd: GameData, map_id: int, mob_id: int | None = None,
                npc_id: int | None = None) -> list[Marker]:
    """Points to draw on a map render: where the monster spawns, where the
    NPC stands, and every portal, hidden ones flagged."""
    m = gd.maps.get(map_id, {})
    out: list[Marker] = []
    for p in m.get("portals", []):
        dest = p.get("dest_map_id")
        if dest is None:
            continue
        name = gd.maps.get(dest, {}).get("name", "")
        if p.get("type") in HIDDEN_TYPES:
            from .i18n import tr
            label = tr("Hidden shortcut") if dest == map_id else tr("Hidden portal to {v}", v=name)
            out.append(Marker("hidden", p["x"], p["y"], label))
        elif p.get("type") in VISIBLE_TYPES:
            from .i18n import tr
            out.append(Marker("portal", p["x"], p["y"], tr("To {v}", v=name)))
    if mob_id:
        out += [Marker("mob", s["x"], s["y"]) for s in m.get("mobs", []) if s.get("mob_id") == mob_id]
    if npc_id:
        out += [Marker("npc", s["x"], s["y"], gd.npcs.get(npc_id, {}).get("name", ""))
                for s in m.get("npcs", []) if s.get("npc_id") == npc_id]
    return out


def route(gd: GameData, start: int | None, goal: int) -> list[int]:
    """Shortest walk between two maps through portals (BFS), start..goal.
    Empty when there's no path (boats, NPC warps, scripted entries)."""
    if not start or start == goal:
        return [goal] if goal in gd.maps else []
    from collections import deque
    prev = {start: None}
    q = deque([start])
    while q:
        cur = q.popleft()
        if cur == goal:
            path = []
            while cur is not None:
                path.append(cur)
                cur = prev[cur]
            return path[::-1]
        m = gd.maps.get(cur, {})
        nxt = {p.get("dest_map_id") for p in m.get("portals", [])} | set(m.get("exits", []) or [])
        for n in nxt:
            if n and n in gd.maps and n not in prev:
                prev[n] = cur
                q.append(n)
    return []


def npc_map(gd: GameData, npc_id: int | None) -> int | None:
    n = gd.npcs.get(npc_id or 0)
    return n["maps"][0] if n and n.get("maps") else None


def nearest_town(gd: GameData, goal: int) -> list[int]:
    """Route from the closest town to `goal` (you can return-scroll or
    taxi to a town, so that's the practical start)."""
    from collections import deque
    if gd.maps.get(goal, {}).get("is_town"):
        return [goal]
    adj: dict[int, set[int]] = {}
    for mid, m in gd.maps.items():
        for n in {p.get("dest_map_id") for p in m.get("portals", [])} | set(m.get("exits", []) or []):
            if n and n in gd.maps and n != mid:
                adj.setdefault(mid, set()).add(n)
                adj.setdefault(n, set()).add(mid)
    prev = {goal: None}
    q = deque([goal])
    while q:
        cur = q.popleft()
        if gd.maps[cur].get("is_town") and cur != goal:
            path = []
            while cur is not None:
                path.append(cur)
                cur = prev[cur]
            return path            # town ... goal
        for n in adj.get(cur, ()):
            if n not in prev:
                prev[n] = cur
                q.append(n)
    return []


# ---------- skills ----------
_ELEMENT_WORDS = (("Lightning", ("thunder", "lightning", "chain lightning", "shock")),
                  ("Ice", ("cold", "ice", "blizzard", "frost")),
                  ("Fire", ("fire", "flame", "explosion", "meteor", "inferno")),
                  ("Poison", ("poison", "toxic")),
                  ("Holy", ("holy", "heal", "genesis", "shining")))


def skill_element(name: str) -> str:
    """The data has no element field: tell it from the skill's name."""
    low = name.lower()
    for el, words in _ELEMENT_WORDS:
        if any(w in low for w in words):
            return el
    return ""


def attack_skills(gd: "GameData") -> list[dict]:
    """Skills that deal damage, with per-level damage %."""
    out = []
    for k in gd.skills.values():
        lv = [x for x in k.get("levels") or [] if x.get("damage") or x.get("mad")]   # mad: spells
        if lv and not k.get("passive"):
            out.append(k)
    return sorted(out, key=lambda k: (k.get("job_id", 0), k["name"]))


def skill_level(skill: dict, level: int) -> dict:
    levels = skill.get("levels") or []
    for x in levels:
        if x.get("level") == level:
            return x
    return levels[-1] if levels else {}
