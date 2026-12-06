"""Data Chat for Claude Desktop: an MCP server (stdio) so Claude can look up
MapleStory Classic World data and your own Data Chat records.

Claude Desktop starts this file itself (see connect_claude.bat). It only
reads: game data (OSMS, wiki drop tables, MeowDB community drops), your
character as the Stat/Skill windows showed it, the live status the overlay
writes, and the chat/drop/kill history in datachat.sqlite3. Nothing here
touches the game.

Never print() in this file: stdout carries the MCP protocol."""
from __future__ import annotations

import json
import logging
import os
import sqlite3
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

try:                                   # MCP Python SDK v2
    from mcp.server import MCPServer as _Server
except ImportError:                    # v1
    from mcp.server.fastmcp import FastMCP as _Server

from mdc.config import Config, app_dir  # noqa: E402

logging.basicConfig(filename=str(app_dir() / "mcp.log"), level=logging.INFO,
                    format="%(asctime)s %(levelname)s %(message)s")

mcp = _Server("Data Chat")

_state: dict = {}


def _gd():
    """Game data + drop tables, loaded once (a second or two)."""
    if "gd" not in _state:
        from mdc.drops import DropData
        from mdc.gamedata import GameData
        gd = GameData()
        _state["gd"] = gd
        _state["dd"] = DropData(gd)
    return _state["gd"], _state["dd"]


def _cfg() -> Config:
    return Config.load()


def _db() -> sqlite3.Connection | None:
    p = app_dir() / "datachat.sqlite3"
    if not p.exists():
        return None
    return sqlite3.connect(f"file:{p.as_posix()}?mode=ro", uri=True, timeout=5)


def _level(cfg: Config) -> int:
    ch = (cfg.combat or {}).get("char") or {}
    return int(ch.get("level") or cfg.level or 1)


def _find(pool: dict, name: str, key: str = "name", limit: int = 1) -> list[dict]:
    from rapidfuzz import fuzz, process
    items = list(pool.values())
    exact = [x for x in items if (x.get(key) or "").lower() == name.strip().lower()]
    if exact:
        return exact[:limit]
    hits = process.extract(name, [x.get(key) or "" for x in items], scorer=fuzz.WRatio, limit=limit, score_cutoff=70)
    return [items[i] for _n, _s, i in hits]


def _pct(p: float | None) -> str:
    if not p:
        return "unknown"
    return f"{p * 100:.3g}% (about 1 in {round(1 / p):,})"


def _verdict(gd, cfg: Config, mob: dict) -> dict | None:
    from mdc.myfight import verdict
    v = verdict(gd, cfg.combat or {}, mob, _level(cfg))
    if not v:
        return None
    return {"rating": v.rating, "casts_to_kill": v.casts, "best_skill": v.skill,
            "your_hit_chance": round(v.hit, 3), "acc_for_100pct": v.acc_need,
            "its_touch_hits_to_down_you": v.down or None}


def _mob_brief(gd, mob: dict) -> str:
    return f'{mob["name"]} (Lv.{mob.get("level", "?")}, {mob.get("hp", 0):,} HP, {mob.get("exp", 0)} EXP)'


# ---------------------------------------------------------------- tools
@mcp.tool()
def search(query: str) -> dict:
    """Find MapleStory Classic monsters, items, quests, maps and NPCs by name
    (typos are fine). Use it first when unsure of the exact name."""
    gd, _dd = _gd()
    out = {}
    for label, pool in (("monsters", gd.mobs), ("items", gd.items), ("quests", gd.quests),
                        ("maps", gd.maps), ("npcs", gd.npcs)):
        out[label] = [x.get("name") for x in _find(pool, query, limit=6)]
    return out


@mcp.tool()
def monster(name: str) -> dict:
    """Everything about one monster: stats, elements, where it spawns, what it
    drops (with rates when known), and whether *your* character can take it
    (casts to kill, hit chance, ACC needed, how hard it hits you), plus your
    own kills and drops recorded by Data Chat."""
    from mdc.combat import acc_for_sure_hit, touch_damage
    gd, dd = _gd()
    found = _find(gd.mobs, name)
    if not found:
        return {"error": f"No monster called {name!r}. Try search()."}
    m = found[0]
    cfg = _cfg()
    ch = (cfg.combat or {}).get("char") or {}
    lvl = _level(cfg)
    st = m.get("stats") or {}
    drops = []
    db = _db()
    mine, mine_kills = {}, 0
    if db:
        mine = dict(db.execute("SELECT item, COUNT(*) FROM seen_drops WHERE mob_id=? GROUP BY item", (m["id"],)))
        r = db.execute("SELECT kills FROM mob_kills WHERE mob_id=?", (m["id"],)).fetchone()
        mine_kills = r[0] if r else 0
    for d in dd.drops_for(m, mine, mine_kills):
        src = ("classic wiki" if d.kills else "OSMLib reference (old MapleSEA)" if d.extra.get("rate_src") == "osmlib"
               else "MeowDB players saw it" if d.source == "meowdb" else "your pickups" if d.mine_drops else "")
        drops.append({"item": d.name, "group": d.group, "rate": _pct(d.rate) if d.rate else None,
                      "rate_source": src or None, "meowdb_votes": d.extra.get("votes"),
                      "you_got": d.mine_drops or None})
    lo, hi = touch_damage(m, int(ch.get("weapon_def") or 0), lvl)
    return {
        "name": m["name"], "level": m.get("level"), "hp": m.get("hp"), "exp": m.get("exp"),
        "boss": bool(m.get("is_boss")), "undead": bool(m.get("undead")),
        "weapon_def": st.get("PDDamage"), "magic_def": st.get("MDDamage"), "avoid": st.get("eva"),
        "touch_attack": st.get("PADamage"), "magic_attack": st.get("MADamage"),
        "elements": m.get("elements") or {},
        "acc_for_100pct_at_your_level": acc_for_sure_hit(m, lvl),
        "hits_you_for": f"{lo}-{hi}" if hi else None,
        "your_verdict": _verdict(gd, cfg, m),
        "spawns": [{"map": s.map_name, "count": s.count, "region": s.region} for s in gd.spawns(m)[:8]],
        "drops": drops,
        "your_kills_recorded": mine_kills,
        "meowdb": f"https://meowdb.com/msclassic/monsters/{m['id']}",
    }


@mcp.tool()
def item(name: str) -> dict:
    """Where to get an item: monsters that drop it (with reference rates when
    known), the maps they live on, quests that need it, and your own pickups."""
    gd, dd = _gd()
    found = _find(gd.items, name)
    if not found:
        return {"error": f"No item called {name!r}. Try search()."}
    it = found[0]
    nm = it["name"]
    sources = []
    for mob_name in gd.droppers.get(nm.lower(), []):
        for m in gd.mobs.values():
            if m["name"] == mob_name:
                ref = dd.ref_rates.get(m["id"], {}).get(nm.lower())
                sources.append({"monster": _mob_brief(gd, m), "osmlib_ref_rate": _pct(ref) if ref else None,
                                "maps": [f"{s.map_name} ({s.count})" for s in gd.spawns(m)[:4]]})
    quests = [q["name"] for q in gd.quests.values()
              if any(r.get("type") == "item" and r.get("id") == it["id"] for r in q.get("requirements", []))]
    db = _db()
    got = db.execute("SELECT COUNT(*) FROM seen_drops WHERE item=?", (nm,)).fetchone()[0] if db else 0
    return {"name": nm, "category": it.get("category"), "sub_category": it.get("sub_category"),
            "description": it.get("description"), "sell_price": it.get("price"),
            "required_level": (it.get("stats") or {}).get("reqLevel"),
            "dropped_by": sources or "no monster source in the data (NPC, crafting, quest, or not recorded yet)",
            "needed_for_quests": quests[:15], "you_picked_up": got}


@mcp.tool()
def quest(name: str) -> dict:
    """A quest as a step-by-step guide: who gives it, what to collect or kill,
    where (with routes from the nearest town), rewards and the next quest."""
    from mdc.planner import quest_card, quest_steps
    gd, _dd = _gd()
    found = _find(gd.quests, name)
    if not found:
        return {"error": f"No quest called {name!r}. Try search()."}
    q = found[0]
    cfg = _cfg()
    c = quest_card(gd, q["id"], _level(cfg))
    steps = []
    for st in quest_steps(gd, q["id"]):
        s = {"kind": st.kind, "title": st.title, "details": st.lines + st.notes}
        if st.route and len(st.route) > 1:
            s["route_from_town"] = st.route
        if st.options:
            s["options"] = [{"map": o["map_name"], "monsters": [f"{m} x{n}" for m, n in o["mobs"]],
                             "route": o.get("route")} for o in st.options[:8]]
        steps.append(s)
    return {"name": c.name, "level_min": c.level_min, "giver": c.giver, "region": c.region,
            "needs": [{"kind": n.kind, "what": n.name, "count": n.count, "from": n.mob_name or None}
                      for n in c.needs],
            "steps": steps, "reward_exp": c.reward_exp, "reward_mesos": c.reward_mesos,
            "reward_items": c.reward_items, "next_quest": c.next_name or None, "warnings": c.warnings,
            "your_progress": (cfg.quest_progress or {}).get(str(q["id"]))}


@mcp.tool()
def map_info(name: str) -> dict:
    """A map: monsters there, NPCs, where its portals lead, the way there from
    the nearest town, and how crowded each channel has been (from Data Chat's
    minimap counts)."""
    from mdc.gamedata import nearest_town
    gd, _dd = _gd()
    found = _find(gd.maps, name)
    if not found:
        return {"error": f"No map called {name!r}. Try search()."}
    mp = found[0]
    mobs = [f'{_mob_brief(gd, m)} x{s.get("count", 0)}' for m in gd.mobs.values()
            for s in m.get("spawns") or [] if s.get("map_id") == mp["id"]]
    npcs = [gd.npcs[n["npc_id"]]["name"] for n in mp.get("npcs") or []
            if isinstance(n, dict) and n.get("npc_id") in gd.npcs]
    exits = [gd.maps[t]["name"] for t in mp.get("exits") or [] if t in gd.maps and t != mp["id"]]
    crowd = []
    db = _db()
    if db:
        cutoff = time.time() - 7 * 86400
        for ch, last, ts in db.execute(
                "SELECT channel, (SELECT players FROM crowd c2 WHERE c2.map=c.map AND c2.channel=c.channel "
                "ORDER BY ts DESC LIMIT 1), MAX(ts) FROM crowd c WHERE map=? AND ts>=? GROUP BY channel "
                "ORDER BY 2 ASC LIMIT 12", (mp["name"], cutoff)):
            crowd.append({"channel": ch, "players_last_seen": last, "minutes_ago": round((time.time() - ts) / 60)})
    return {"name": mp["name"], "street": mp.get("street_name"), "region": mp.get("region"),
            "town": bool(mp.get("is_town")), "monsters": mobs, "npcs": npcs,
            "exits": sorted(set(exits)),
            "route_from_nearest_town": [gd.maps[i]["name"] for i in nearest_town(gd, mp["id"])],
            "channels_least_crowded_first": crowd}


@mcp.tool()
def my_character() -> dict:
    """Your character as Data Chat last read it from the game's Stat (S) and
    Skill (K) windows: level, job, stats, attack, ACC, DEF, HP/MP, skills."""
    cfg = _cfg()
    c = cfg.combat or {}
    if not c.get("char"):
        return {"note": "Not read yet: open the Stat (S) and Skill (K) windows in the game with Data Chat running."}
    return {"character": c.get("char"), "skills": c.get("skills") or {}}


@mcp.tool()
def my_session() -> dict:
    """What Data Chat sees right now: map, channel, players on the map, EXP
    and mesos per hour, kills this session, the current grind and the latest
    feed lines. 'age_seconds' says how fresh it is (Data Chat must be running)."""
    p = app_dir() / "debug" / "status.json"
    if not p.exists():
        return {"note": "No live status: start Data Chat (run.bat) first."}
    s = json.loads(p.read_text(encoding="utf-8"))
    st = dict(s.get("status") or {})
    st.pop("char", None)
    st.pop("skills", None)
    cfg = _cfg()
    g = cfg.grind or {}
    out = {"age_seconds": round(time.time() - p.stat().st_mtime), "status": st}
    if g.get("monster") or g.get("item"):
        gd, _dd = _gd()
        mob = gd.mobs.get(g.get("mob_id"), {})
        out["grind"] = {"monster": mob.get("name"), "item": g.get("item") or None, "kills": g.get("kills", 0),
                        "minutes": round((time.time() - g.get("started", time.time())) / 60)}
    return out


@mcp.tool()
def my_quests() -> dict:
    """The quests you have in Data Chat's Quests tab (read from the game's
    Quest window), with your progress where it was seen."""
    gd, _dd = _gd()
    cfg = _cfg()
    return {"quests": [{"name": gd.quests[q]["name"], "level": gd.quests[q].get("level_min"),
                        "progress": (cfg.quest_progress or {}).get(str(q))}
                       for q in cfg.quests if q in gd.quests]}


@mcp.tool()
def chat_log(contains: str = "", channel: str = "", minutes: int = 120, limit: int = 60) -> dict:
    """Search the chat Data Chat recorded. channel: global, trade, party,
    friend or system (empty = all). Handy for 'who sells X' or 'what did my
    party say'. Newest last."""
    db = _db()
    if not db:
        return {"note": "No chat recorded yet."}
    q = "SELECT ts, channel, name, text FROM chat WHERE ts>=?"
    args: list = [time.time() - minutes * 60]
    if contains:
        q += " AND text LIKE ?"
        args.append(f"%{contains}%")
    if channel:
        q += " AND channel=?"
        args.append(channel)
    q += " ORDER BY ts DESC LIMIT ?"
    args.append(max(1, min(limit, 300)))
    rows = db.execute(q, args).fetchall()[::-1]
    return {"lines": [{"time": time.strftime("%d/%m %H:%M", time.localtime(ts)), "channel": ch, "name": n,
                       "text": t} for ts, ch, n, t in rows]}


@mcp.tool()
def grind_history(item_or_monster: str = "") -> dict:
    """Your past grinds in Data Chat (kills, whether the item dropped) and
    your recorded kills/drops per monster."""
    db = _db()
    if not db:
        return {"note": "Nothing recorded yet."}
    gd, _dd = _gd()
    rows = db.execute("SELECT started, ended, mob_id, item, kills, got FROM grinds ORDER BY ended DESC LIMIT 40").fetchall()
    out = []
    for st, en, mid, it, k, got in rows:
        mob = gd.mobs.get(mid, {}).get("name", "")
        if item_or_monster and item_or_monster.lower() not in f"{mob} {it}".lower():
            continue
        out.append({"monster": mob, "item": it or None, "kills": k, "got_it": bool(got),
                    "hours": round((en - st) / 3600, 2), "ended": time.strftime("%d/%m %H:%M", time.localtime(en))})
    kills = [{"monster": gd.mobs.get(mid, {}).get("name", mid), "kills": k}
             for mid, k in db.execute("SELECT mob_id, kills FROM mob_kills ORDER BY kills DESC LIMIT 20")]
    return {"grinds": out[:20], "kills_by_monster": kills}


@mcp.tool()
def training_spots(max_results: int = 10) -> dict:
    """Where to level *your* character: monsters you can take comfortably,
    ranked by EXP per cast, with the best maps for each. Uses your Stat/Skill
    windows as Data Chat read them."""
    gd, _dd = _gd()
    cfg = _cfg()
    lvl = _level(cfg)
    if not (cfg.combat or {}).get("char"):
        return {"note": "Open the Stat (S) and Skill (K) windows in the game once with Data Chat running."}
    from mdc.myfight import verdict
    rows = []
    for m in gd.mobs.values():
        if m.get("is_boss") or not m.get("spawns") or not m.get("exp") or abs(int(m.get("level", 0)) - lvl) > 15:
            continue
        v = verdict(gd, cfg.combat, m, lvl)
        if not v or v.rating in ("no", "hard") or not v.casts:
            continue
        per_cast = m["exp"] * v.hit / v.casts
        rows.append((per_cast, m, v))
    rows.sort(key=lambda r: -r[0])
    return {"your_level": lvl, "spots": [
        {"monster": _mob_brief(gd, m), "exp_per_cast": round(pc, 1), "casts_to_kill": v.casts,
         "skill": v.skill, "hit_chance": round(v.hit, 2), "rating": v.rating,
         "maps": [f"{s.map_name} ({s.count})" for s in gd.spawns(m)[:3]]}
        for pc, m, v in rows[:max(1, min(max_results, 30))]]}


if __name__ == "__main__":
    mcp.run()
