"""Pure logic for the Hunt and Quests tabs (no Qt here, so it's testable)."""
from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass, field

from .gamedata import MEOWDB_MOB, GameData
from .i18n import tr

# ---------------------------------------------------------------- hunting


def parse_rate(text: str) -> float | None:
    """'1/500', '0.2%', '0.002' -> probability per kill."""
    t = text.strip().replace(",", ".").replace(" ", "")
    if not t:
        return None
    try:
        if "/" in t:
            a, b = t.split("/", 1)
            p = float(a) / float(b)
        elif t.endswith("%"):
            p = float(t[:-1]) / 100
        else:
            p = float(t)
            if p > 1:          # '500' means 1 in 500
                p = 1 / p
    except (ValueError, ZeroDivisionError):
        return None
    return p if 0 < p <= 1 else None


def kills_for_chance(p: float, q: float) -> int:
    """Kills needed to have a q chance (0..1) of at least one drop."""
    return math.ceil(math.log(1 - q) / math.log(1 - p)) if p < 1 else 1


@dataclass
class DropOdds:
    kills: int
    chance_so_far: float     # P(at least one drop by now)
    expected_total: int      # 1/p
    left_to_typical: int     # kills until the 50% mark
    left_to_likely: int      # kills until the 90% mark


def drop_odds(p: float, kills: int) -> DropOdds:
    k50, k90 = kills_for_chance(p, 0.5), kills_for_chance(p, 0.9)
    return DropOdds(kills, 1 - (1 - p) ** kills, round(1 / p),
                    max(0, k50 - kills), max(0, k90 - kills))


def kills_to_level(remaining_exp: float, per_kill: float) -> int | None:
    if not per_kill or remaining_exp <= 0:
        return None
    return math.ceil(remaining_exp / per_kill)


# ---------------------------------------------------------------- quests


@dataclass
class Need:
    kind: str                 # 'mob' (kill) or 'item' (collect)
    name: str
    count: int
    icon_url: str = ""
    mob_id: int | None = None
    mob_name: str = ""        # for items: the monster that drops it (best guess)
    mob_level: int | None = None
    best_maps: list[tuple[str, int]] = field(default_factory=list)  # (map, spawn count)
    meowdb: str = ""
    options: list[dict] = field(default_factory=list)   # items: maps where it can be got (gd.item_options)


@dataclass
class QuestCard:
    id: int
    name: str
    level_min: int
    giver: str
    region: str
    needs: list[Need]
    reward_exp: int
    reward_mesos: int
    reward_items: list[str]
    next_name: str
    description: str
    warnings: list[str]


def quest_card(gd: GameData, qid: int, level: int | None = None) -> QuestCard | None:
    q = gd.quests.get(qid)
    if not q:
        return None
    needs: list[Need] = []
    for r in q.get("requirements", []):
        if r["type"] == "mob":
            m = gd.mobs.get(r["id"], {})
            needs.append(Need("mob", m.get("name", f'Mob {r["id"]}'), r.get("count", 1), m.get("icon_url", ""),
                              r["id"], m.get("name", ""), m.get("level"),
                              [(s.map_name, s.count) for s in gd.spawns(m)[:3]] if m else [],
                              MEOWDB_MOB.format(id=r["id"])))
        elif r["type"] == "item":
            it = gd.items.get(r["id"], {})
            m = gd.mob_for_item(it) if it.get("category") == "Etc" else None
            opts = [] if m else gd.item_options(it, q) if it.get("category") == "Etc" else []
            needs.append(Need("item", it.get("name", f'Item {r["id"]}'), r.get("count", 1), it.get("icon_url", ""),
                              m["id"] if m else None, m["name"] if m else "", m.get("level") if m else None,
                              [(s.map_name, s.count) for s in gd.spawns(m)[:3]] if m else [],
                              MEOWDB_MOB.format(id=m["id"]) if m else "", opts))
    exp = sum(r.get("value", 0) for r in q.get("rewards", []) if r["type"] == "exp")
    mesos = sum(r.get("value", 0) for r in q.get("rewards", []) if r["type"] == "money")
    items = []
    for r in q.get("rewards", []):
        if r["type"] == "item" and r.get("count", 1) > 0 and not r.get("prop"):
            nm = gd.items.get(r["id"], {}).get("name")
            if nm:
                items.append(f'{nm} x{r.get("count", 1)}' if r.get("count", 1) > 1 else nm)

    def groups(key):
        v = q.get(key) or []
        v = v if isinstance(v, list) else [v]
        return [g for block in v for g in block.get("groups", [])]

    for g in groups("reward_choices"):
        names = [gd.items.get(i["id"], {}).get("name", "") for i in g.get("items", [])]
        names = [n for n in names if n]
        if names:
            items.append(tr("you pick one: {v}", v=", ".join(names[:4]))
                         + (tr(" +{n} more", n=len(names) - 4) if len(names) > 4 else ""))
    for g in groups("reward_random"):
        its = g.get("items", [])
        if not its:
            continue
        total = sum(i.get("weight", 1) for i in its) or 1
        names = [gd.items.get(i["id"], {}).get("name", "") for i in its]
        top = names[0] if len(its) == 1 else tr("1 random of {n} (e.g. {v}, {p}% each)", n=len(its), v=names[0],
                                                 p=f"{100 * its[0].get('weight', 1) / total:.0f}")
        items.append(top)
    nxt = gd.quests.get(q.get("next_quest_id"), {}).get("name", "")
    warnings = []
    lm = q.get("level_min") or 0
    if level and lm and level < lm:
        warnings.append(tr("Needs level {n} (you are {m})", n=lm, m=level))
    for n in needs:
        if n.mob_level and level and n.mob_level > level + 8:
            warnings.append(tr("{v} is Lv.{n}: strong for your level", v=n.mob_name, n=n.mob_level))
        if n.kind == "item" and not n.mob_name and not n.options:
            warnings.append(tr("{v}: no monster source in our data (NPC, crafting, another quest, or a drop we don't have yet)", v=n.name))
    desc = (q.get("description") or "").split("\n")
    return QuestCard(qid, q["name"], lm, gd.npc_where(q.get("npc_id")) if q.get("npc_id") else "",
                     q.get("region", ""), needs, exp, mesos, items, nxt,
                     desc[1] if len(desc) > 1 else desc[0], warnings)


@dataclass
class Plan:
    cards: list[QuestCard]
    stops: list[tuple[str, list[str]]]   # (map, ["15 Horny Mushroom Cap (Quest A)", ...])
    tips: list[str]


def plan_quests(gd: GameData, qids: list[int], level: int | None = None) -> Plan:
    """Group everything the chosen quests need by the map where it's
    densest, so one trip covers several quests. Maps are visited in order
    of monster level, easiest first."""
    cards = [c for c in (quest_card(gd, q, level) for q in qids) if c]
    by_mob: dict[int, list[tuple[Need, QuestCard]]] = defaultdict(list)
    for c in cards:
        for n in c.needs:
            if n.mob_id:
                by_mob[n.mob_id].append((n, c))
    # pick, per monster, the map with most spawns; prefer a map that also
    # holds another needed monster
    mob_maps = {mid: [s for s in gd.spawns(gd.mobs[mid])] for mid in by_mob if mid in gd.mobs}
    map_score: dict[int, int] = defaultdict(int)
    for mid, sp in mob_maps.items():
        for s in sp:
            map_score[s.map_id] += 1
    stops: dict[str, list[str]] = defaultdict(list)
    stop_level: dict[str, int] = {}
    for mid, items in by_mob.items():
        sp = mob_maps.get(mid) or []
        if not sp:
            continue
        # densest map, unless another map holds several needed monsters
        # with at least 60% of the spawns: one trip beats two
        best = max(sp, key=lambda s: s.count * (1 + 0.6 * (map_score[s.map_id] - 1)))
        for n, c in items:
            key = "kill {n} {v} ({q})" if n.kind == "mob" else "collect {n} {v} ({q})"
            stops[best.map_name].append(tr(key, n=n.count, v=n.name, q=c.name))
        stop_level[best.map_name] = min(stop_level.get(best.map_name, 999), gd.mobs[mid].get("level", 0))
    ordered = sorted(stops.items(), key=lambda kv: stop_level.get(kv[0], 0))
    tips = []
    shared = [(gd.mobs[mid]["name"], [c.name for _, c in it]) for mid, it in by_mob.items()
              if len({c.id for _, c in it}) > 1 and mid in gd.mobs]
    for mob, qs in shared:
        tips.append(tr("{v} counts for {n} quests at once: {q}", v=mob, n=len(set(qs)), q=", ".join(sorted(set(qs)))))
    givers = defaultdict(list)
    for c in cards:
        if c.giver:
            givers[c.giver].append(c.name)
    for g, qs in givers.items():
        if len(qs) > 1:
            tips.append(tr("Turn in {q} together at {g}", q=", ".join(qs), g=g))
    for c in cards:
        for n in c.needs:
            if n.kind == "item" and n.mob_name:
                tips.append(tr("{v}: drop rate is random, pick it up while you do the kill quests; "
                               "check the rate on MeowDB", v=n.name))
                break
    total_exp = sum(c.reward_exp for c in cards)
    if total_exp:
        tips.append(tr("These quests give {n} EXP in total", n=f"{total_exp:,}"))
    return Plan(cards, ordered, tips)


# ---------------------------------------------------------------- step-by-step guide

@dataclass
class Step:
    kind: str                         # talk | hunt | get | return
    title: str
    lines: list[str] = field(default_factory=list)
    map_id: int | None = None
    mob_ids: list[int] = field(default_factory=list)
    npc_id: int | None = None
    icon_urls: list[str] = field(default_factory=list)
    route: list[str] = field(default_factory=list)   # map names, town first
    notes: list[str] = field(default_factory=list)   # secondary lines (alternatives)
    links: list[tuple[str, str]] = field(default_factory=list)  # (label, url)
    options: list[dict] = field(default_factory=list)   # several maps to choose from: {map_id, map_name, mobs, route}


def quest_steps(gd: GameData, qid: int) -> list[Step]:
    from .gamedata import nearest_town, npc_map
    q = gd.quests.get(qid)
    card = quest_card(gd, qid)
    if not q or not card:
        return []
    steps: list[Step] = []
    npc_id = q.get("npc_id")
    npc = gd.npcs.get(npc_id or 0, {})
    nm = npc_map(gd, npc_id)
    if npc:
        steps.append(Step("talk", tr("Talk to {v}", v=npc["name"]),
                          [gd.maps.get(nm, {}).get("name", "")] if nm else [],
                          nm, [], npc_id, [npc.get("icon_url", "")]))
    # one step per map: everything that's hunted on the same map goes together
    groups: dict[int, Step] = {}
    for n in card.needs:
        if n.options:
            # an item the quest text or drop tables tie to monsters/maps
            opts = [{**o, "route": [gd.maps[i]["name"] for i in nearest_town(gd, o["map_id"])],
                     "mob_ids": [mid for mid, mm in gd.mobs.items() if mm["name"] in {x for x, _ in o["mobs"]}]}
                    for o in n.options]
            if len(opts) == 1:                 # one place: open it straight away
                o = opts[0]
                st = Step("hunt", o["map_name"], [tr("Collect {n} {v}", n=n.count, v=n.name)], o["map_id"],
                          o["mob_ids"], None, [n.icon_url], o["route"])
                if o["mobs"]:
                    st.notes.append(tr("dropped by {m}", m=", ".join(dict.fromkeys(x for x, _ in o["mobs"]))))
            else:
                st = Step("get", tr("Collect {n} {v}", n=n.count, v=n.name),
                          [tr("It can come from {n} maps: tap one to see the way there", n=len(opts))],
                          icon_urls=[n.icon_url], options=opts)
            steps.append(st)
            continue
        if not n.mob_id or n.mob_id not in gd.mobs:
            steps.append(Step("get", tr("Get {n} {v}", n=n.count, v=n.name),
                              [tr("Not a monster drop: bought, crafted or from another quest")],
                              icon_urls=[n.icon_url]))
            continue
        sp = gd.spawns(gd.mobs[n.mob_id])
        if not sp:
            steps.append(Step("hunt", tr("Kill {n} {v}" if n.kind == "mob" else "Collect {n} {v}", n=n.count, v=n.name),
                              [tr("No fixed spawn: summoned or event monster")], icon_urls=[n.icon_url]))
            continue
        best = sp[0].map_id
        # prefer a map already chosen for this quest if the monster lives there too
        for s in sp:
            if s.map_id in groups and s.count >= 0.5 * sp[0].count:
                best = s.map_id
                break
        st = groups.get(best)
        if not st:
            path = nearest_town(gd, best)
            st = Step("hunt", gd.maps[best]["name"], [], best, [], None, [],
                      [gd.maps[i]["name"] for i in path])
            groups[best] = st
            steps.append(st)
        if n.kind == "mob":
            st.lines.append(tr("Kill {n} {v}", n=n.count, v=n.name))
        else:
            st.lines.append(tr("Collect {n} {v}", n=n.count, v=n.name))
            st.notes.append(tr("dropped by {m}", m=n.mob_name))
        if n.mob_id not in st.mob_ids:
            st.mob_ids.append(n.mob_id)
            st.icon_urls.append(gd.mobs[n.mob_id].get("icon_url", ""))
            st.links.append((tr("{v} on MeowDB", v=gd.mobs[n.mob_id]["name"]), n.meowdb))
    for st in groups.values():
        alt = [s for mid in st.mob_ids for s in gd.spawns(gd.mobs[mid])[1:3]]
        if alt:
            st.notes.append(tr("Crowded? Also at: {v}", v=", ".join(dict.fromkeys(s.map_name for s in alt))))
    if npc and card.needs:
        steps.append(Step("return", tr("Back to {v}", v=npc["name"]), [tr("Hand in the quest")], nm, [], npc_id,
                          [npc.get("icon_url", "")]))
    return steps
