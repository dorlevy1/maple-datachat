"""Can my character take this monster? One verdict per monster, from what
the game's Stat (S) and Skill (K) windows showed: casts to kill with your
best skill, your chance to hit, and how hard it hits you back."""
from __future__ import annotations

from dataclasses import dataclass

from .combat import Attack, acc_for_sure_hit, against, hit_chance, touch_damage
from .gamedata import GameData, attack_skills, skill_element, skill_level


@dataclass
class Verdict:
    rating: str          # easy | ok | hard | no
    casts: int           # typical casts to kill
    hits: int            # typical hits to kill
    skill: str
    hit: float           # your chance to hit, 0..1
    down: int            # its touch hits that would take you down (0 = unknown)
    acc_need: int | None = None   # ACC for never missing


def _attack(c: dict, ch: dict, level: int, skill: dict | None, lv: int) -> Attack:
    a = Attack(lo=int(ch.get("attack_lo") or c.get("lo", 0)), hi=int(ch.get("attack_hi") or c.get("hi", 0)),
               skill_pct=100, lines=1, element="", magic=bool(c.get("magic", True)), level=level,
               magic_total=int(ch.get("magic") or 0), int_total=int(ch.get("int") or 0),
               crit_rate=int(ch.get("crit_rate") or 5),
               crit_dmg=max(0, int(ch["crit_dmg"]) - 100) if int(ch.get("crit_dmg") or 0) >= 100 else 20)
    if skill:
        sl = skill_level(skill, lv)
        a.skill_pct = int(sl.get("damage") or sl.get("mad") or 100)
        a.lines = int(sl.get("attackCount") or 1)
        a.element = skill_element(skill["name"])
        a.magic = bool(sl.get("mad"))
        if sl.get("mastery"):
            a.mastery = (int(sl["mastery"]) * 5 + 10) / 100
    return a


def known_skills(gd: GameData, c: dict) -> list[tuple[dict, int]]:
    from rapidfuzz import fuzz, process
    seen = c.get("skills") or {}
    cands = attack_skills(gd)
    names = [k["name"] for k in cands]
    out = []
    for name, lv in seen.items():
        if lv:
            hit = process.extractOne(name, names, scorer=fuzz.ratio, score_cutoff=85)
            if hit:
                out.append((cands[hit[2]], int(lv)))
    return out


def verdict(gd: GameData, c: dict, mob: dict, level: int | None = None) -> Verdict | None:
    """None until the Stat window has been read once."""
    ch = c.get("char") or {}
    if not (ch.get("magic") or ch.get("attack_hi")) or not mob.get("hp"):
        return None
    level = int(level or ch.get("level") or 1)
    best = None
    for skill, lv in known_skills(gd, c) or [(None, 1)]:
        a = _attack(c, ch, level, skill, lv)
        r = against(a, mob, trials=300)
        if not r or not r.hi:
            continue
        casts = max(1, -(-r.hits_typical // max(1, a.lines)))
        if best is None or casts < best[0] or (casts == best[0] and r.avg > best[2]):
            best = (casts, r.hits_typical, r.avg, skill["name"] if skill else "")
    acc = int(ch.get("accuracy") or 0)
    p = hit_chance(acc, mob, level) if acc else 1.0
    lo, hi = touch_damage(mob, int(ch.get("weapon_def") or 0), level)
    hp = int(ch.get("hp_max") or 0)
    down = -(-hp // hi) if hp and hi else 0
    need = acc_for_sure_hit(mob, level)
    if best is None or p < 0.05:
        return Verdict("no", best[0] if best else 0, best[1] if best else 0, best[3] if best else "", p, down, need)
    casts, hits, _avg, name = best
    if p < 0.6 or (down and down <= 3) or casts >= 15:
        rating = "hard"
    elif casts <= 3 and p >= 0.9 and (not down or down >= 6):
        rating = "easy"
    else:
        rating = "ok"
    return Verdict(rating, casts, hits, name, p, down, need)
