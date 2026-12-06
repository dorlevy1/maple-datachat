"""Session math: EXP/h from the EXP bar, mesos/h from pickups, channel picks."""
from __future__ import annotations

import time
from collections import Counter, deque
from statistics import median
from dataclasses import dataclass, field

from .parsers import ExpBar


@dataclass
class Session:
    idle_pause: float = 30.0
    started: float = field(default_factory=time.time)
    exp_gained: int = 0
    mesos: int = 0
    drops: Counter = field(default_factory=Counter)
    active_s: float = 0.0
    _last_gain_ts: float | None = None
    _bar: ExpBar | None = None        # last confirmed reading
    _pending: ExpBar | None = None    # needs a second agreeing read
    last_delta: int = 0
    meso_log: deque = field(default_factory=lambda: deque(maxlen=20000))   # (ts, mesos)
    exp_log: deque = field(default_factory=lambda: deque(maxlen=20000))    # (ts, exp)
    kill_exp: deque = field(default_factory=lambda: deque(maxlen=60))      # single-kill EXP notices
    target_exp: int = 0               # that monster's EXP per kill (0 = no target)
    target_mob_id: int = 0
    _notice_ts: float = 0.0
    map_exps: dict = field(default_factory=dict)   # EXP per kill -> monster id, for monsters on this map
    in_party: bool = False            # party EXP is shared, so kills can only be estimated
    _odd: deque = field(default_factory=lambda: deque(maxlen=6))   # recent gains: True = not one of this map's kills
    _frac: float = 0.0                # leftover fraction of a kill (estimated counting)
    _bar_ts: float = 0.0
    _party_ts: float = 0.0
    _now: float = 0.0
    _notices: deque = field(default_factory=lambda: deque(maxlen=40))   # (EXP, yours?) party notices
    kills_estimated: bool = False     # the last kills came from EXP / per-kill, not exact matches
    last_kills: dict = field(default_factory=dict)  # monster id -> kills, from the last gain
    # Kills are counted by two sources that miss different things: the white
    # 'You received EXP' notices (one per kill, but one hidden behind a monster
    # is lost) and, solo, the EXP bar split into this map's monsters (exact,
    # but blind in a party). Each keeps its own total; the count is the larger,
    # so whichever saw more wins and nothing is counted twice.
    _kb: int = 0                      # kills from the bar
    _kn: int = 0                      # kills from notices
    _ke: int = 0                      # estimated (neither source usable)
    _tb: int = 0
    _tn: int = 0
    _te: int = 0
    _kbase: int = 0
    _tbase: int = 0
    _mob_b: Counter = field(default_factory=Counter)
    _mob_n: Counter = field(default_factory=Counter)
    _mob_e: Counter = field(default_factory=Counter)
    _was_party: bool = False
    _size: float = 0.0                # EXP bar size at this level (exp / pct), to catch misreads
    rejected: int = 0                 # EXP bar readings thrown out as misreads
    _rej: deque = field(default_factory=lambda: deque(maxlen=8))

    @property
    def kills(self) -> int:
        return self._kbase + max(self._kb, self._kn) + self._ke

    @kills.setter
    def kills(self, v: int) -> None:
        self._kbase = v - (max(self._kb, self._kn) + self._ke)

    @property
    def target_kills(self) -> int:
        return self._tbase + max(self._tb, self._tn) + self._te

    @target_kills.setter
    def target_kills(self, v: int) -> None:
        self._tbase = v - (max(self._tb, self._tn) + self._te)

    def mob_kills(self) -> Counter:
        """Kills per monster id, the same way (larger of the two sources)."""
        out = Counter(self._mob_e)
        for k in set(self._mob_b) | set(self._mob_n):
            out[k] += max(self._mob_b[k], self._mob_n[k])
        return out

    def _sync_sources(self) -> None:
        """Entering or leaving a party: the bar stops (or starts) seeing kills,
        so both totals start again from the larger one."""
        self._kb = self._kn = max(self._kb, self._kn)
        self._tb = self._tn = max(self._tb, self._tn)
        for k in set(self._mob_b) | set(self._mob_n):
            self._mob_b[k] = self._mob_n[k] = max(self._mob_b[k], self._mob_n[k])

    def _check_mode(self, now: float) -> bool:
        p = bool(self.party_mode(now))
        if p != self._was_party:
            self._sync_sources()
            self._was_party = p
        return p

    def set_map_monsters(self, pairs) -> None:
        """[(exp, mob_id)] of the monsters that spawn on the current map."""
        self.map_exps = {}
        for exp, mid in pairs:
            if exp > 0:
                self.map_exps.setdefault(int(exp), mid)
        self._odd.clear()

    def mark_party(self, now: float | None = None) -> None:
        """Seen just now: a 'Bonus EXP for PARTY' line or a party notice."""
        self._party_ts = now or time.time()

    def leave_party(self) -> None:
        self.in_party = False
        self._party_ts = 0.0

    def party_mode(self, now: float | None = None) -> bool:
        """In a party with someone on the map (party bonus EXP seen lately), or
        the gains stopped matching this map's monsters (EXP shared)."""
        now = now or self._now or time.time()
        return (self.in_party or (self._party_ts and now - self._party_ts < 120)
                or (len(self._odd) >= 4 and sum(self._odd) >= 3))

    def feed_bar(self, r: ExpBar, now: float | None = None) -> int:
        """Returns EXP gained by this reading (0 if none). A changed reading
        only counts once two reads in a row agree, which filters OCR noise."""
        now = now or time.time()
        self._now = now
        if self._bar is None:
            if self._pending and (self._pending.exp, self._pending.pct) == (r.exp, r.pct):
                self._bar = r
                self._learn_size(r, fresh=True)
            self._pending = r
            return 0
        if (r.exp, r.pct) == (self._bar.exp, self._bar.pct):
            self._pending = None
            self._bar_ts = now               # last time the bar still showed the old value
            return 0
        if self._pending is None or (self._pending.exp, self._pending.pct) != (r.exp, r.pct):
            self._pending = r
            return 0
        old = self._bar
        levelup = r.pct + 50 < old.pct and old.pct > 0
        if not levelup and not self._plausible(r, old):
            # '46,727' read as '4,672' or '146,727': exp and % don't fit this
            # level's bar, so it's the OCR, not EXP. Keep the old reading.
            self._pending = None
            self.rejected += 1
            # ...unless the readings keep agreeing with each other: then the
            # reading we kept was the misread one. Start over from these.
            self._rej.append(r)
            last = list(self._rej)[-3:]
            if len(last) == 3 and all(abs(x.pct - r.pct) < 2 and abs(x.exp - r.exp) <= 0.02 * max(1, r.exp)
                                      for x in last):
                self._bar, self._size = r, 0.0
                self._learn_size(r, fresh=True)
                self._rej.clear()
                self._bar_ts = now
            return 0
        self._bar, self._pending = r, None
        self._rej.clear()
        self._learn_size(r, fresh=levelup)
        if r.exp > old.exp:
            gain = r.exp - old.exp
        elif levelup:
            # Level up: rest of the old bar (size inferred from exp/pct) + new bar.
            bar_size = old.exp / (old.pct / 100)
            gain = int(max(0, bar_size - old.exp)) + r.exp
        else:
            self._bar_ts = now
            return 0  # death penalty: rebase silently
        elapsed = now - self._bar_ts if self._bar_ts else 5.0     # how long these kills had to happen
        self._bar_ts = now
        self._add_time(now)
        self.exp_gained += gain
        self.last_delta = gain
        self.exp_log.append((now, gain))
        # Kills come from the bar when this map's monsters are known (exact, and a
        # notice hidden behind a monster can't be missed) or in a party; else
        # from the 'You received EXP' notices while they're visible.
        party = self._check_mode(now)
        if (self.map_exps and not party) or not self.notices_active(now):
            self._count_kills(gain, elapsed)
        return gain

    def _plausible(self, r: ExpBar, old: ExpBar) -> bool:
        size = self._size
        if size and r.pct >= 0.3:
            tol = 0.03 + 0.01 / r.pct          # the % has two decimals: less exact near 0%
            if abs(r.exp / (r.pct / 100) / size - 1) > tol:
                return False
        if size and r.exp - old.exp > 0.3 * size:   # a third of a level in one reading: no
            return False
        return True

    def _learn_size(self, r: ExpBar, fresh: bool = False) -> None:
        if r.pct < 1:
            if fresh:
                self._size = 0.0              # new level, too early to tell
            return
        sz = r.exp / (r.pct / 100)
        self._size = sz if (fresh or not self._size) else 0.8 * self._size + 0.2 * sz

    def _count_kills(self, gain: int, elapsed: float) -> None:
        """Turn one EXP gain into kills.

        Solo, every gain is a sum of this map's monsters' EXP (43 + 60 = one
        Dark Axe Stump and one Fire Boar), so it's split exactly and only the
        target's share counts toward the grind. A gain no sum of kills can make
        in the time since the last reading (a quest reward, 4,090) isn't kills.
        In a party EXP is shared, so kills are estimated from the EXP."""
        self.last_kills = {}
        cap = int(8 + 3 * min(elapsed, 30))          # kills that fit in the time since the last reading
        combo = decompose(gain, list(self.map_exps), cap) if self.map_exps else None
        if self.map_exps:
            self._odd.append(combo is None)
        if combo and not self.party_mode():
            self.kills_estimated = False
            self._kb += sum(combo.values())
            for exp, k in combo.items():
                mid = self.map_exps[exp]
                self.last_kills[mid] = self.last_kills.get(mid, 0) + k
                self._mob_b[mid] += k
            if self.target_exp in combo:
                self._tb += combo[self.target_exp]
            return
        if self.notices_active():
            return                                   # the notices count these kills
        per = self.per_kill_exp()
        if not per:
            return
        top = max([per, *self.map_exps])
        if combo is None and not self.party_mode() and self.map_exps and gain > 3 * top:
            return                                   # a quest reward or the like, not kills
        if gain > cap * per:
            return
        self.kills_estimated = True
        self._frac += gain / per
        n = int(self._frac + 1e-9)
        self._frac -= n
        self._ke += n
        if self.target_exp:
            self._te += n
            if n and self.target_mob_id:
                self.last_kills[self.target_mob_id] = n
                self._mob_e[self.target_mob_id] += n

    def _add_time(self, now: float) -> None:
        if self._last_gain_ts is not None:
            gap = now - self._last_gain_ts
            self.active_s += min(gap, self.idle_pause)
        self._last_gain_ts = now

    def add_meso(self, v: int, now: float | None = None) -> None:
        now = now or time.time()
        self._add_time(now)          # picking up mesos is hunting time too
        self.mesos += v
        self.meso_log.append((now, v))

    def add_kill_notice(self, exp: int, now: float | None = None, bonus: bool = False,
                        own: bool | None = None) -> int:
        """One 'You received EXP (+N)' line.

        The game draws it white for your own kill and yellow for your share of
        a party member's kill ('Bonus EXP for PARTY' lines are extra, not
        kills). Solo on a known map the EXP bar already splits kills exactly,
        so a notice only adds a kill when you're in a party or the map isn't
        known. While the EXP bar can't be read the notices carry the EXP
        totals. Returns the kills counted (self.last_kills says which monster)."""
        if exp < 0 or (exp == 0 and (bonus or own is False)):
            return 0                         # 0: the number was hidden, but it's still a kill
        now = now or time.time()
        self._now = now
        self._notice_ts = now
        self.last_kills = {}
        if bonus or own is False:
            self.mark_party(now)
        n = 0
        party = self._check_mode(now)
        if not bonus:
            if not exp:
                pass
            elif party:
                self._notices.append((exp, own is not False))
            elif own is not False:
                self.kill_exp.append(exp)
            if own is not False:                 # a white line: one kill of yours
                n = 1
                self._kn += 1
                self.kills_estimated = False
                mid = self._which_monster(exp) if self.map_exps and exp else 0
                if mid:
                    self.last_kills[mid] = 1
                    self._mob_n[mid] += 1
                if self.target_exp and (not mid or mid == self.target_mob_id
                                        or self.map_exps.get(self.target_exp) == mid):
                    self._tn += 1
                    if not mid and self.target_mob_id:
                        self._mob_n[self.target_mob_id] += 1
        if self._bar is None and exp:
            self._add_time(now)
            self.exp_gained += exp
            self.exp_log.append((now, exp))
        return n

    def party_share(self) -> float:
        """Your share of a party kill, learnt from the notices. Party EXP:
        20% to whoever damaged the monster, 80% split by level, so a party
        member's kill gives you 0.8 x EXP x share and your own kill
        0.2 x EXP + that. The share that explains the most notices wins."""
        vals = list(self._notices)
        exps = list(self.map_exps)
        if not vals or not exps:
            return 1.0
        best, err_best = 1.0, float("inf")
        for i in range(5, 101):
            sh = i / 100
            err = 0.0
            for v, own in vals:
                err += min(min(abs(v - e * (0.2 + 0.8 * sh) if own else v - 0.8 * e * sh), 6.0) for e in exps)
            if err < err_best - 1e-9:
                best, err_best = sh, err
        return best

    def _which_monster(self, exp: int) -> int:
        """The monster on this map that one kill of yours worth `exp` was."""
        sh = self.party_share() if self.party_mode() else 1.0
        e = min(self.map_exps, key=lambda e: abs(exp - e * (0.2 + 0.8 * sh)))
        return self.map_exps[e]

    def notices_active(self, now: float | None = None) -> bool:
        return (now or time.time()) - self._notice_ts < 30

    def per_kill_exp(self) -> float:
        """EXP of one kill: what the game actually shows when it matches the
        target monster, else the target's data EXP, else what we've seen."""
        seen = median(self.kill_exp) if self.kill_exp else 0
        if self.target_exp:
            if seen and 0.5 * self.target_exp <= seen <= 3 * self.target_exp:
                return seen
            return self.target_exp
        return seen

    def window(self, log: deque, seconds: float, now: float | None = None) -> int:
        """Sum over the last `seconds` (wall clock: what you made in that time)."""
        now = now or time.time()
        return sum(v for ts, v in log if ts >= now - seconds)

    def remaining_exp(self) -> float | None:
        b = self._bar
        if not b or not b.pct:
            return None
        return b.exp / (b.pct / 100) - b.exp

    def add_drop(self, name: str) -> None:
        self.drops[name] += 1

    @property
    def bar(self) -> ExpBar | None:
        return self._bar

    def per_hour(self, value: int) -> float:
        return value / self.active_s * 3600 if self.active_s >= 20 else 0.0

    def pct_per_hour(self) -> float:
        if not self._bar or not self._bar.exp or not self._bar.pct:
            return 0.0
        bar_size = self._bar.exp / (self._bar.pct / 100)
        return self.per_hour(self.exp_gained) / bar_size * 100

    def time_to_level_min(self) -> float | None:
        p = self.pct_per_hour()
        if not p or not self._bar:
            return None
        return (100 - self._bar.pct) / p * 60


def decompose(gain: int, values: list[int], cap: int = 40) -> Counter | None:
    """The fewest kills whose EXP adds up to `gain` exactly ({exp: kills}),
    or None. Values are the EXP per kill of the monsters on the map."""
    values = sorted({v for v in values if v > 0})
    if not values or gain <= 0 or gain > cap * values[-1]:
        return None
    INF = cap + 1
    best = [0] + [INF] * gain
    pick = [0] * (gain + 1)
    for g in range(1, gain + 1):
        for v in values:
            if v <= g and best[g - v] + 1 < best[g]:
                best[g], pick[g] = best[g - v] + 1, v
    if best[gain] > cap:
        return None
    out: Counter = Counter()
    g = gain
    while g:
        out[pick[g]] += 1
        g -= pick[g]
    return out


@dataclass
class ChannelPick:
    channel: int
    last_players: int | None
    age_min: float | None
    hour_avg: float | None


def rank_channels(rows, total_channels: int, fresh_min: float = 30) -> list[ChannelPick]:
    """Fresh samples first, fewest players first; channels never seen on this
    map come next (unknown); stale samples last."""
    now = time.time()
    seen = {ch: ChannelPick(ch, last, (now - ts) / 60, avg) for ch, last, ts, avg in rows}
    picks = list(seen.values()) + [ChannelPick(c, None, None, None)
                                   for c in range(1, total_channels + 1) if c not in seen]

    def key(p: ChannelPick):
        if p.age_min is None:
            return (1, 0, p.channel)
        if p.age_min <= fresh_min:
            return (0, p.last_players, p.age_min)
        est = p.hour_avg if p.hour_avg is not None else p.last_players
        return (2, est, p.age_min)

    return sorted(picks, key=key)
