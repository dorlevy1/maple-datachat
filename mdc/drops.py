"""Monster drop tables with observed drop rates.

Drop tables live on the game server, so no client datamine has them. These
come from the Classic Maple Wiki, which records each rate with its sample
(kills, drops, date, game build):

    Classic Maple Wiki contributors (https://classicmaple.wiki), CC BY-NC-SA 4.0
    Imported records: MapleClassic Wiki contributors (source page per record)

Changed for this tool: matched to OSMS item names and icons, grouped by item
type. Personal, non-commercial use. On top of that, the tool keeps YOUR own
observed drops per monster (see Db.seen_drops), which fills the gaps.
"""
from __future__ import annotations

import json
import logging
import math
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

from .config import app_dir, assets_dir
from .gamedata import GameData, cache_dir

CREDIT = ("Drop rates: Classic Maple Wiki contributors (classicmaple.wiki), CC BY-NC-SA 4.0 · "
          "drops seen in game: MeowDB community (meowdb.com), used with permission · "
          "observed by players, so treat them as estimates")
MEOWDB = "https://meowdb.com/msclassic/api/drops?monsterId={}"
MEOWDB_PAGE = "https://meowdb.com/msclassic/monsters/{}"
MEOW_FORMAT = 2                  # 2: also the OSMLib reference rates from each monster page
MEOWDB_UA = "DataChat (free MapleStory Classic overlay; MeowDB data used with permission and credited)"
LIVE = "https://classicmaple.wiki/data/{}.json"
GROUP_ORDER = ["Equipment", "Scrolls", "Potions & Use", "Ammo", "Ores", "Materials", "Mesos", "Other"]


@dataclass
class Drop:
    key: str                        # wiki item id, e.g. 'horny-mushroom-cap'
    name: str
    group: str
    rate: float | None              # probability per kill (0..1)
    qty: tuple[int, int] | None = None
    kills: int = 0                  # wiki sample
    drops: int = 0
    observed: str = ""
    build: str = ""
    source: str = ""
    icon_url: str = ""
    req_level: int | None = None
    sub: str = ""                   # e.g. 'Overall', 'Claw'
    mine_drops: int = 0             # your own observations
    mine_kills: int = 0
    extra: dict = field(default_factory=dict)

    @property
    def ci(self) -> tuple[float, float] | None:
        """95% Wilson interval for the wiki rate: how sure the number is."""
        return wilson(self.drops, self.kills) if self.kills else None

    @property
    def one_in(self) -> int | None:
        return round(1 / self.rate) if self.rate else None


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n <= 0:
        return (0.0, 1.0)
    p = k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    r = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (max(0.0, (c - r) / d), min(1.0, (c + r) / d))


def _bundled() -> Path:
    p = cache_dir() / "drops_snapshot.json"
    if p.exists():
        return p
    from .config import assets_dir
    return assets_dir() / "gamedata" / "drops_snapshot.json"


def _meow_file() -> Path | None:
    for p in (cache_dir() / "drops_meowdb.json", assets_dir() / "gamedata" / "drops_meowdb.json"):
        if p.exists():
            return p
    return None


def parse_osmlib(html: str) -> list[dict]:
    """The 'OSMLib Reference Drop Rates' table on a MeowDB monster page:
    [{name, rate}] with rate per kill (0.0001 = 0.01%)."""
    import html as _html
    import re
    # the page may carry the table inside an escaped script payload
    html = html.replace('\\"', '"').replace("\\u003c", "<").replace("\\u003e", ">").replace("\\u0026", "&")
    i = html.find("OSMLib rate")
    if i < 0:
        return []
    j = html.find("</tbody>", i)
    out = []
    for row in html[i:j if j > 0 else i + 200_000].split("<tr")[1:]:
        m = re.search(r'item-db/\d+[^>]*>.*?<span[^>]*>([^<]+)</span>.*?osmlib\.com/?"[^>]*>\s*([\d.,]+)\s*%',
                      row, re.S)
        if m:
            try:
                out.append({"name": _html.unescape(m.group(1)).strip(),
                            "rate": float(m.group(2).replace(",", "")) / 100})
            except ValueError:
                pass
    return out


def update_meowdb(mob_ids, max_age_h: float = 7 * 24, pause: float = 1.0) -> bool:
    """MeowDB's community drop lists (items players saw drop in Classic
    World), one gentle request per monster, at most once a week."""
    dest = cache_dir() / "drops_meowdb.json"
    if dest.exists() and time.time() - dest.stat().st_mtime < max_age_h * 3600:
        try:
            old = json.loads(dest.read_text(encoding="utf-8"))
            if old.get("format", 1) >= MEOW_FORMAT and (old.get("rates") or
                                                         time.time() - dest.stat().st_mtime < 24 * 3600):
                return False
        except Exception:
            pass
    out: dict[str, list] = {}
    rates: dict[str, list] = {}
    try:
        for mid in sorted(set(mob_ids)):
            req = urllib.request.Request(MEOWDB.format(mid), headers={"User-Agent": MEOWDB_UA,
                                                                      "Accept": "application/json"})
            try:
                with urllib.request.urlopen(req, timeout=20) as r:
                    j = json.loads(r.read())
            except urllib.error.HTTPError as e:
                if e.code in (403, 429):              # blocked or too fast: stop, try again next week
                    logging.info(f"drops: MeowDB said {e.code}; stopping")
                    break
                continue
            drops = [{"item": int(d.get("itemIconKey") or 0), "name": d.get("itemName", ""),
                      "type": d.get("itemType", ""), "sub": d.get("itemSubtype", ""),
                      "up": d.get("upvotes", 0), "down": d.get("downvotes", 0), "score": d.get("score", 0)}
                     for d in j.get("drops") or []]
            if drops:
                out[str(mid)] = drops
            time.sleep(pause)
            # the monster page: its OSMLib reference rates (old MapleSEA tables)
            req = urllib.request.Request(MEOWDB_PAGE.format(mid), headers={"User-Agent": MEOWDB_UA})
            try:
                with urllib.request.urlopen(req, timeout=30) as r:
                    page = r.read().decode("utf-8", "replace")
                ref = parse_osmlib(page)
                if not ref and not rates and "OSMLib" in page:   # keep one page to see why it didn't parse
                    sample = app_dir() / "debug" / "meowdb_sample.html"
                    sample.parent.mkdir(parents=True, exist_ok=True)
                    sample.write_text(page, encoding="utf-8")
                if ref:
                    rates[str(mid)] = ref
            except urllib.error.HTTPError as e:
                if e.code in (403, 429):
                    logging.info(f"drops: MeowDB said {e.code}; stopping")
                    break
            time.sleep(pause)
        logging.info(f"drops: MeowDB drop lists for {len(out)} monsters")
        if out:
            dest.write_text(json.dumps({"fetched": time.time(), "source": "https://meowdb.com/msclassic",
                                        "format": MEOW_FORMAT, "monsters": out, "rates": rates}), encoding="utf-8")
            return True
    except Exception as e:
        logging.info(f"drops: MeowDB update failed ({e}); using what we have")
    return False


def update(max_age_h: float = 24) -> bool:
    """Refresh from the wiki's published JSON at most once a day."""
    dest = cache_dir() / "drops_live.json"
    if dest.exists() and time.time() - dest.stat().st_mtime < max_age_h * 3600:
        return False
    try:
        out = {}
        for kind in ("monsters", "items"):
            req = urllib.request.Request(LIVE.format(kind), headers={"User-Agent": "MapleDataChat/0.3"})
            with urllib.request.urlopen(req, timeout=30) as r:
                out[kind] = json.loads(r.read())
        dest.write_text(json.dumps(out), encoding="utf-8")
        return True
    except Exception as e:
        logging.info(f"drops: live update failed ({e}); using the snapshot")
        return False


class DropData:
    def __init__(self, gd: GameData) -> None:
        self.gd = gd
        raw = {"monsters": [], "items": []}
        for p in (cache_dir() / "drops_live.json", _bundled()):
            if p.exists():
                try:
                    raw = json.loads(p.read_text(encoding="utf-8"))
                    break
                except Exception:
                    continue
        self.items = {i["id"]: i for i in raw.get("items", [])}
        # MeowDB: what players saw drop, per monster (no rates); kept when more
        # players confirmed it than denied it
        self.meow: dict[int, list[dict]] = {}
        self.ref_rates: dict[int, dict[str, float]] = {}     # OSMLib reference rates, via MeowDB
        mf = _meow_file()
        if mf:
            try:
                raw_m = json.loads(mf.read_text(encoding="utf-8"))
                for k, lst in (raw_m.get("monsters") or {}).items():
                    good = [d for d in lst if (d.get("score") or 0) > 0]
                    if good:
                        self.meow[int(k)] = good
                for k, lst in (raw_m.get("rates") or {}).items():
                    self.ref_rates[int(k)] = {d["name"].lower(): float(d["rate"]) for d in lst if d.get("rate")}
            except Exception as e:
                logging.info(f"drops: MeowDB file not read ({e})")
        self.mobs = {}
        for m in raw.get("monsters", []):
            self.mobs.setdefault(m["name"].lower(), []).append(m)
        self._osms_items = {}
        for it in gd.items.values():
            self._osms_items.setdefault(it["name"].lower(), it)
        # item name -> monsters seen dropping it, for "where do I get this?"
        names = {k: (i.get("name") or k) for k, i in self.items.items()}
        droppers: dict[str, list[str]] = {}
        for m in raw.get("monsters", []):
            for d in m.get("drops") or []:
                nm = names.get(d.get("item", ""), str(d.get("item", "")).replace("-", " "))
                droppers.setdefault(nm.lower(), []).append(m["name"])
        # quest items the wiki has no table for yet, looked up by hand
        try:
            known = json.loads((assets_dir() / "gamedata" / "known_drops.json").read_text(encoding="utf-8"))
            for nm, e in (known.get("items") or {}).items():
                lst = droppers.setdefault(nm.lower(), [])
                lst.extend(m for m in e.get("monsters", []) if m not in lst)
        except Exception as e:
            logging.info(f"drops: known_drops.json not read ({e})")
        for mid, lst in self.meow.items():
            m = gd.mobs.get(mid)
            if not m:
                continue
            for d in lst:
                nm = (gd.items.get(d["item"], {}).get("name") or d.get("name") or "").lower()
                if nm:
                    lst2 = droppers.setdefault(nm, [])
                    if m["name"] not in lst2:
                        lst2.append(m["name"])
        gd.droppers = droppers

    def has(self, mob: dict) -> bool:
        w = self._wiki_mob(mob)
        return bool(w and w.get("drops")) or mob.get("id") in self.meow

    def _wiki_mob(self, mob: dict) -> dict | None:
        cands = self.mobs.get(mob["name"].lower(), [])
        if len(cands) > 1:
            cands = [c for c in cands if c.get("level") == mob.get("level")] or cands
        return cands[0] if cands else None

    def _group(self, key: str, wiki_cat: str, osms: dict | None) -> tuple[str, str]:
        if key == "meso":
            return "Mesos", ""
        name = (osms or {}).get("name", key)
        cat, sub = (osms or {}).get("category", ""), (osms or {}).get("sub_category", "")
        if cat == "Equipment" or wiki_cat == "equipment":
            return "Equipment", sub
        if sub == "Scroll" or "Scroll" in name:
            return "Scrolls", ""
        if sub in ("Arrow", "Throwing Star", "Bullet") or "Arrows for" in name or "Throwing Star" in name:
            return "Ammo", sub
        if "Ore" in name:
            return "Ores", ""
        if cat == "Consumable" or wiki_cat == "consumable":
            return "Potions & Use", sub
        if cat == "Etc" or wiki_cat == "material":
            return "Materials", ""
        return "Other", sub

    def drops_for(self, mob: dict, mine: dict[str, int] | None = None, mine_kills: int = 0) -> list[Drop]:
        w = self._wiki_mob(mob)
        out: dict[str, Drop] = {}
        for d in (w or {}).get("drops", []) or []:
            key = d.get("item", "")
            it = self.items.get(key, {})
            name = "Mesos" if key == "meso" else it.get("name") or key.replace("-", " ").title()
            osms = self._osms_items.get(name.lower())
            group, sub = self._group(key, it.get("category", ""), osms)
            rate = d.get("rate_percent")
            q = d.get("quantity")
            out[name.lower()] = Drop(
                key, name, group, rate / 100 if rate is not None else None,
                (int(q[0]), int(q[-1])) if q else None,
                int(d.get("sample_kills") or 0), int(d.get("sample_drops") or 0),
                str(d.get("observed_on") or ""), str(d.get("build") or ""), d.get("source", ""),
                (osms or {}).get("icon_url", ""), it.get("required_level") or (osms or {}).get("stats", {}).get("reqLevel"),
                sub)
        # MeowDB community: items players saw drop here (no rate)
        for d in self.meow.get(mob.get("id"), []):
            it = self.gd.items.get(d["item"]) or {}
            name = it.get("name") or d.get("name") or ""
            if not name or name.lower() in out:
                continue
            osms = it or self._osms_items.get(name.lower())
            group, sub = self._group(name.lower(), "", osms)
            out[name.lower()] = Drop(name.lower(), name, group, None, source="meowdb",
                                     icon_url=(osms or {}).get("icon_url", ""),
                                     req_level=(osms or {}).get("stats", {}).get("reqLevel"), sub=sub,
                                     extra={"votes": d.get("up", 0), "against": d.get("down", 0)})
        # no Classic rate: the OSMLib reference rate (old MapleSEA), clearly marked
        ref = self.ref_rates.get(mob.get("id"), {})
        for key, d in out.items():
            if d.rate is None and key in ref:
                d.rate = ref[key]
                d.extra["rate_src"] = "osmlib"
        # what you've seen yourself, including items the wiki doesn't list yet
        for name, n in (mine or {}).items():
            d = out.get(name.lower())
            if not d:
                osms = self._osms_items.get(name.lower())
                group, sub = self._group(name.lower(), "", osms)
                d = out[name.lower()] = Drop(name.lower(), name, group, None, icon_url=(osms or {}).get("icon_url", ""),
                                             sub=sub)
            d.mine_drops, d.mine_kills = n, mine_kills
        return sorted(out.values(), key=lambda d: (GROUP_ORDER.index(d.group) if d.group in GROUP_ORDER else 99,
                                                   -(d.rate or 0), d.name))

    def match(self, mob: dict, text: str) -> str | None:
        """Turn an OCR'd pickup ('Horny Mushroo') into the real item name,
        using this monster's drop list first, then every item."""
        from rapidfuzz import fuzz, process
        names = [d.name for d in self.drops_for(mob)] if mob else []
        for pool in (names, list(self._osms_items_names())):
            if not pool:
                continue
            hit = process.extractOne(text, pool, scorer=fuzz.WRatio, score_cutoff=82)
            if hit:
                return hit[0]
        return None

    def _osms_items_names(self):
        return (it["name"] for it in self._osms_items.values())
