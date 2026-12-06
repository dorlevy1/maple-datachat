"""How hard you hit a monster and how many hits it takes.

Formulas: MeowDB's MapleStory Classic damage guide
(meowdb.com/msclassic/guides/explaining-the-damage-formula), applied to the
range your Stat window shows (which leaves out skill %, monster defense,
element, level gap and crits):

    spell = skill% × MAGIC × (1 + INT × mastery / 125) .. skill% × MAGIC × (1 + INT / 125)
    hit   = that (or the ATTACK range × skill%) × 100 / (DEF + 100) × element × level scale
    crit  = hit × (1 + crit damage), with chance = crit rate
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass

# monster element ratings in the game data -> damage multiplier for that element
ELEMENT_MULT = {"Weak": 1.25, "Strong": 0.75, "Immune": 0.0}
ELEMENTS = ("", "Fire", "Ice", "Lightning", "Poison", "Holy", "Dark")


@dataclass
class Attack:
    lo: int = 0                  # Stat window range
    hi: int = 0
    skill_pct: int = 100         # the skill's damage %
    lines: int = 1               # hits per cast (Magic Claw: 2)
    element: str = ""            # the skill's element
    magic: bool = True           # magic uses the monster's magic DEF
    crit_rate: int = 5           # %
    crit_dmg: int = 20           # % extra (the Stat window's 121% = 21 extra)
    level: int = 1               # your level (for the level gap)
    magic_total: int = 0         # MAGIC in the Stat window (spells are worked out from it)
    int_total: int = 0           # INT in the Stat window
    mastery: float = 0.0         # the spell's mastery, 0..1 (raises the low end)

    @property
    def ok(self) -> bool:
        return (self.magic and self.magic_total > 0) or 0 < self.lo <= self.hi

    def base_range(self) -> tuple[float, float]:
        """Before the monster: spells from MAGIC and INT, weapon attacks from
        the Stat window's ATTACK range, both times the skill's %."""
        s = self.skill_pct / 100
        if self.magic and self.magic_total:
            hi = s * self.magic_total * (1 + self.int_total / 125)
            lo = s * self.magic_total * (1 + self.int_total * self.mastery / 125)
            return lo, hi
        return s * self.lo, s * self.hi


@dataclass
class HitResult:
    lo: int                      # one hit on this monster, no crit
    hi: int
    avg: float                   # average with crits
    mult: float                  # everything the monster takes off/adds
    defense: int
    element_mult: float
    level_scale: float
    hits_best: int
    hits_typical: int            # median
    hits_worst: int
    casts_typical: int
    one_shot: float              # chance a single cast kills


def level_scale(mob_level: int, player_level: int) -> float:
    gap = mob_level - player_level
    if gap <= 0:
        return 1.0
    if gap < 10:
        return 1 / (1 + gap * gap * 0.005)
    return 1 / (1 + gap * 0.05)


def element_mult(mob: dict, element: str) -> float:
    if not element:
        return 1.0
    return ELEMENT_MULT.get((mob.get("elements") or {}).get(element, ""), 1.0)


def monster_def(mob: dict, magic: bool) -> int:
    st = mob.get("stats") or {}
    return int(st.get("MDDamage" if magic else "PDDamage") or 0)


def against(att: Attack, mob: dict, trials: int = 3000, seed: int = 7) -> HitResult | None:
    if not att.ok or not mob.get("hp"):
        return None
    d = monster_def(mob, att.magic)
    em = element_mult(mob, att.element)
    ls = level_scale(int(mob.get("level", 0)), att.level)
    mult = 100 / (d + 100) * em * ls
    blo, bhi = att.base_range()
    lo = max(1, math.trunc(blo * mult)) if em else 0
    hi = max(1, math.trunc(bhi * mult)) if em else 0
    c, cd = att.crit_rate / 100, att.crit_dmg / 100
    avg = (lo + hi) / 2 * (1 + c * cd)
    hp = int(mob["hp"])
    if hi <= 0:
        return HitResult(0, 0, 0, mult, d, em, ls, 0, 0, 0, 0, 0.0)
    best = math.ceil(hp / (hi * (1 + cd)))
    worst = math.ceil(hp / lo)
    rng = random.Random(seed)
    lines = max(1, att.lines)
    counts, casts, one = [], [], 0
    for _ in range(trials):
        left, n = hp, 0
        while left > 0 and n < 10_000:
            dmg = rng.uniform(lo, hi)
            if rng.random() < c:
                dmg *= 1 + cd
            left -= max(1, int(dmg))
            n += 1
        counts.append(n)
        casts.append(math.ceil(n / lines))
        one += n <= lines
    counts.sort()
    casts.sort()
    return HitResult(lo, hi, avg, mult, d, em, ls, best, counts[len(counts) // 2], worst,
                     casts[len(casts) // 2], one / trials)


# ---------------------------------------------------------------- the monster vs you
# MeowDB Classic guides: damage taken (formulas/damage-taken) and accuracy.

def _taken(raw: float, defense: int, level: int) -> int:
    t = raw * (1 - defense / (defense + 300 + 2 * raw)) - (defense / 25 + level / 10)
    return int(max(1, min(50_000_000, t)))


def touch_damage(mob: dict, weapon_def: int, level: int) -> tuple[int, int]:
    """What bumping into it costs you: (min, max). Touch hits have no element."""
    atk = int((mob.get("stats") or {}).get("PADamage") or 0)
    if not atk:
        return 0, 0
    return _taken(atk * 1.2, weapon_def, level), _taken(atk * 1.4, weapon_def, level)


def magic_damage_taken(mob: dict, magic_def: int, level: int) -> tuple[int, int]:
    """Its magic attack, if it has one (before elemental resistance)."""
    atk = int((mob.get("stats") or {}).get("MADamage") or 0)
    if not atk:
        return 0, 0
    return _taken(atk * 1.2, magic_def, level), _taken(atk * 1.4, magic_def, level)


def hit_chance(acc: int, mob: dict, player_level: int) -> float:
    eva = int((mob.get("stats") or {}).get("eva") or 0)
    if eva <= 0:
        return 1.0
    gap = max(0, int(mob.get("level", 0)) - player_level)
    a = acc * 100 / (10 * gap + 255)
    if a <= 0:
        return 0.0
    d = a - eva
    if d >= 25 + gap * (0.5 * player_level + 15):
        return 1.0
    f = 0.15 + 0.20 / (1 + math.exp(max(-50, min(50, d / 12))))
    q = eva / a
    if q <= 1 - f:
        return 1.0
    if q >= 1 + f:
        return 0.0
    return (1 + f - q) / (2 * f)


def acc_for_sure_hit(mob: dict, player_level: int, limit: int = 999) -> int | None:
    """The lowest ACC that never misses this monster (None if above limit)."""
    lo, hi = 0, limit
    if hit_chance(hi, mob, player_level) < 1.0:
        return None
    while lo < hi:
        mid = (lo + hi) // 2
        if hit_chance(mid, mob, player_level) >= 1.0:
            hi = mid
        else:
            lo = mid + 1
    return lo


def element_notes(mob: dict) -> list[tuple[str, float]]:
    """[(element, multiplier)] for the elements this monster reacts to."""
    return [(el, ELEMENT_MULT.get(v, 1.0)) for el, v in (mob.get("elements") or {}).items()]
