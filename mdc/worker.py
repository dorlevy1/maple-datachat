"""Capture loop on a background thread. Emits plain dicts to the UI."""
from __future__ import annotations

import collections
import json
import threading
import time
import traceback

import cv2

from PySide6.QtCore import QThread, Signal

from . import minimap, parsers
from .channel_dialog import ChannelWatcher, find_selected_tile, read_tile
from .charwin import WindowReader
from .capture import Grabber, find_game_window, lower_priority
from .config import Config, app_dir
from .db import Db
from .dedupe import new_lines, new_rows
from .config import Region
from .ocr import Ocr, bright_text, find_expbar, merge_wrapped, read_level
from .i18n import tr
from .stats import Session


_FAST_PNG = [cv2.IMWRITE_PNG_COMPRESSION, 1]   # debug pictures: cheap to write, size doesn't matter


class Worker(QThread):
    events = Signal(list)    # list[dict]: {"kind","value","text","channel","name"}
    status = Signal(dict)    # header numbers
    error = Signal(str)

    def __init__(self, cfg: Config) -> None:
        super().__init__()
        self.cfg = cfg
        self.session = Session(idle_pause=cfg.idle_pause_seconds)
        self._stop = False
        self._prev: dict[str, list[str]] = {"chat": [], "pickups": []}
        self._next: dict[str, float] = {}
        self.map_name = ""
        self.players = 0
        self.level = 0
        self._level_pending = 0
        self._next_level = 0.0
        self._mm_pending: tuple[int, int] | None = None
        self._last_crowd: dict[tuple[str, int], float] = {}
        self.db: Db | None = None
        self.win = None
        self.drop_matcher = None      # set by the UI once drop tables load: text -> item name
        self.map_monsters = None      # set by the UI once game data loads: map name -> [(exp, mob id, name)]
        self._mob_names: dict[int, str] = {}
        self._dump_at: dict[str, float] = {}
        self.chwatch = ChannelWatcher()
        self._next_chdlg = 0.0
        self._next_status = 0.0
        self._exp_fail = 0
        self._next_exp_find = 0.0
        self.winreader = WindowReader()
        self._next_win = 0.0
        self.char: dict = {}
        self.skills: dict = {}
        self.questwin: dict = {}
        self._cpu0 = (time.process_time(), time.time())
        self.perf: dict[str, list[float]] = {}     # section -> [calls, total seconds]
        self.recent: collections.deque = collections.deque(maxlen=40)   # last events, for debug/status.json
        self.events.connect(self.recent.extend)

    def _dump(self, name: str, img, prep=None) -> None:
        """Keep the latest crop of each region in data/debug, so a bad read
        can be checked by eye."""
        now = time.time()
        if now - self._dump_at.get(name, 0) < 15:
            return
        self._dump_at[name] = now
        d = app_dir() / "debug"
        d.mkdir(exist_ok=True)
        cv2.imwrite(str(d / f"{name}.png"), img, _FAST_PNG)
        if prep is not None:
            cv2.imwrite(str(d / f"{name}_prep.png"), prep, _FAST_PNG)

    def _timed(self, name: str, fn, *a, **k):
        t0 = time.perf_counter()
        try:
            return fn(*a, **k)
        finally:
            v = self.perf.setdefault(name, [0, 0.0])
            v[0] += 1
            v[1] += time.perf_counter() - t0

    def _active(self):
        """Origin of the game window, or None while we should not read."""
        win = self.win
        if win and self.cfg.only_when_foreground and not win.foreground:
            return None
        return (win.left, win.top) if win else (0, 0)

    def _chat_loop(self) -> None:
        """Chat is the biggest region, so it gets its own thread and OCR
        engine: it never delays EXP, mesos or drops."""
        try:
            ocr = Ocr(upscale=1.25, threads=1)
            grab = Grabber()
        except Exception:
            self.error.emit(traceback.format_exc())
            return
        while not self._stop:
            t0 = time.time()
            try:
                origin = self._active()
                if origin is not None and "chat" in self.cfg.regions:
                    img = grab.grab(self.cfg.regions["chat"], origin)
                    self._dump("chat", img)
                    if img.shape[0] <= 50:     # the collapsed one-line chat bar
                        lines = self._timed("chat", ocr.read_one_line, img, key="chat")
                    else:
                        lines = merge_wrapped(self._timed("chat", ocr.read_lines, img, key="chat"))
                    out = []
                    for t in new_lines(self._prev["chat"], lines):
                        ev = parsers.parse_chat(t)
                        if ev.kind == "typing":      # your own half-typed line in the chat box
                            continue
                        if ev.channel == "party" or (ev.channel == "system" and parsers.PARTY_JOIN.search(ev.text)):
                            self.session.mark_party()
                        elif ev.channel == "system" and parsers.PARTY_LEAVE.search(ev.text):
                            self.session.leave_party()
                        out.append({"kind": "chat", "channel": ev.channel, "name": ev.name, "text": ev.text})
                        self.db.chat(ev.channel, ev.name, ev.text)
                    self._prev["chat"] = lines
                    if out:
                        self.events.emit(out)
                        self.db.commit()
            except Exception:
                self.error.emit(traceback.format_exc(limit=3))
            # a one- or two-line chat box is cheap to read, so read it often:
            # every message passes through that line, and the feed keeps them all
            r = self.cfg.regions.get("chat")
            interval = 0.3 if r and r.height <= 70 else self.cfg.chat_interval
            time.sleep(max(0.1, interval - (time.time() - t0)))
        grab.close()

    def stop(self) -> None:
        self._stop = True

    def _load_map_monsters(self) -> None:
        """Which monsters live here: their EXP values let the EXP bar's gains be
        split into kills."""
        mons = []
        if self.map_monsters and self.map_name:
            try:
                mons = self.map_monsters(self.map_name) or []
            except Exception as e:                 # never let game data stop the reader
                self.error.emit(f"map monsters: {e}")
        self._mob_names.update({mid: name for _exp, mid, name in mons})
        self.session.set_map_monsters([(exp, mid) for exp, mid, _name in mons])

    def _flush_kills(self) -> None:
        """Per-monster kill totals into the database, as they grow."""
        cur = self.session.mob_kills()
        seen = getattr(self, "_mob_seen", collections.Counter())
        for mid, n in cur.items():
            if n > seen.get(mid, 0):
                self.db.add_kills(mid, n - seen.get(mid, 0))
        self._mob_seen = cur

    def reset_session(self) -> None:
        old = self.session
        self.session = Session(idle_pause=self.cfg.idle_pause_seconds)
        self.session.target_exp = old.target_exp
        self.session.target_mob_id = old.target_mob_id
        self.session.target_kills = old.target_kills  # the drop counter survives a session reset
        self.session.in_party = old.in_party
        self._mob_seen = collections.Counter()
        self.session._party_ts = old._party_ts
        self.session.map_exps = old.map_exps

    def _due(self, name: str, interval: float, now: float) -> bool:
        if name not in self.cfg.regions or now < self._next.get(name, 0):
            return False
        self._next[name] = now + interval
        return True

    def run(self) -> None:
        try:
            lower_priority()
            self.db = Db(app_dir() / "datachat.sqlite3")
            ocr = Ocr(upscale=self.cfg.ocr_upscale, threads=1)
            grab = Grabber()
        except Exception:
            self.error.emit(traceback.format_exc())
            return
        self.events.emit([{"kind": "system", "text": tr("OCR ready, reading the screen")}])
        threading.Thread(target=self._chat_loop, daemon=True).start()
        win = None
        win_check = 0.0
        announced = "start"
        while not self._stop:
            now = time.time()
            try:
                if now >= win_check:
                    win = self.win = find_game_window(self.cfg.window_title)
                    win_check = now + 1
                    state = (win.method if win else None)
                    if state != announced:
                        announced = state
                        if not win:
                            msg = tr("Game window not found: reading the whole primary screen")
                        elif win.method == "window":
                            msg = tr("Reading the game window directly: works even with other windows on top")
                        else:
                            from .wgc import SOURCE
                            msg = tr("Game window found") + (f" ({SOURCE.error})" if SOURCE.error else "")
                        self.events.emit([{"kind": "system", "text": msg}])
                if win and self.cfg.only_when_foreground and not win.foreground:
                    st = self._status(paused=True)
                    self.status.emit(st)
                    self._write_status(st, now)
                    time.sleep(0.5)
                    continue
                origin = (win.left, win.top) if win else (0, 0)
                out: list[dict] = []
                if now - self._dump_at.get("frame", 0) >= 60:
                    # the whole game window as we see it (our own windows are
                    # excluded from capture), for checking the setup by eye
                    self._dump_at["frame"] = now
                    d = app_dir() / "debug"
                    d.mkdir(exist_ok=True)
                    cv2.imwrite(str(d / "frame.png"), grab.grab_full(win), _FAST_PNG)
                R = self.cfg.regions

                if win and ("expbar" not in R or self._exp_fail >= 8) and now >= self._next_exp_find:
                    # the EXP area is missing or isn't showing an EXP reading: look for it
                    self._next_exp_find = now + 45
                    strip_h = min(100, win.height)
                    strip = grab.grab(Region(0, win.height - strip_h, win.width, strip_h), origin)
                    found = self._timed("find_expbar", find_expbar, ocr, strip, 1.5)
                    if found:
                        x, y, w, h = found
                        R["expbar"] = Region(x, win.height - strip_h + y, w, h)
                        self.cfg.save()
                        self._exp_fail = 0
                        ocr._cache.pop("expbar", None)
                        out.append({"kind": "system", "text": tr("Found the EXP bar on the screen")})

                if self._due("expbar", self.cfg.expbar_interval, now):
                    img = grab.grab(R["expbar"], origin)
                    self._dump("expbar", img)
                    # one line of text: the recogniser alone (~40ms) instead of full OCR (~1s)
                    text = " ".join(self._timed("expbar", ocr.read_one_line, img, key="expbar1", upscale=1.5))
                    bar = parsers.parse_expbar(text)
                    if not bar and self._exp_fail % 5 == 4:       # now and then, the slow careful read
                        text = " ".join(l.text for l in self._timed("expbar_full", ocr.read_lines, img, key="expbar"))
                        bar = parsers.parse_expbar(text)
                    self._exp_fail = 0 if bar else self._exp_fail + 1
                    if bar:
                        gain = self.session.feed_bar(bar, now)
                        lk = self.session.last_kills if gain else {}
                        self._flush_kills()
                        exact = bool(lk) and not self.session.kills_estimated
                        if gain and (exact or not self.session.notices_active(now)):   # else the notices show it
                            b = self.session.bar
                            who = ""
                            if lk and not self.session.kills_estimated:
                                who = "  · " + ", ".join(f"{n}× {self._mob_names.get(mid, '?')}" for mid, n in lk.items())
                            elif self.session.party_mode():
                                who = "  · " + tr("party (shared EXP)")
                            out.append({"kind": "exp", "value": gain,
                                        "text": f"EXP: {b.exp - gain:,} + {gain:,} = {b.exp:,} ({b.pct:.2f}%){who}"})
                        if gain:
                            self.db.event("exp", gain, "", self.map_name)

                if self._due("pickups", self.cfg.pickups_interval, now):
                    img = grab.grab(R["pickups"], origin)
                    self._dump("pickups", img, bright_text(img))
                    rows = self._timed("pickups", ocr.read_text_rows_colored, img, upscale=2.0)
                    lines = [(t, y) for t, _c, y in rows]
                    fresh = [rows[i] for i in new_rows(self._prev["pickups"], lines)]
                    for t, colour, _y in fresh:
                        ev = parsers.parse_pickup(t)
                        if not ev:
                            continue
                        if ev.kind in ("exp", "exp_bonus"):
                            bonus = ev.kind == "exp_bonus"
                            own = None if bonus else (colour != "yellow")     # white: your kill, yellow: a party member's
                            n = self.session.add_kill_notice(ev.value, now, bonus=bonus, own=own)
                            self._flush_kills()
                            self.db.event("exp_notice", ev.value, ("bonus" if bonus else "own" if own else "party"),
                                          self.map_name)
                            solo_exact = self.session.map_exps and not self.session.party_mode() and self.session.bar
                            if not ev.value and not n:
                                continue
                            if not solo_exact:       # solo on a known map the EXP bar line shows the kills
                                v = f"{ev.value:,}" if ev.value else "?"
                                if bonus:
                                    text = tr("+{v} party bonus EXP", v=v)
                                elif n:
                                    who = ", ".join(self._mob_names.get(m, "") for m in self.session.last_kills)
                                    text = tr("+{v} EXP · your kill{m}", v=v, m=f": {who}" if who.strip() else "")
                                else:
                                    text = tr("+{v} EXP · party member's kill", v=v)
                                out.append({"kind": "exp", "value": ev.value, "text": text})
                            continue
                        if ev.kind == "meso":
                            self.session.add_meso(ev.value, now)
                            out.append({"kind": "meso", "value": ev.value, "text": tr("+{v} Mesos", v=f"{ev.value:,}")})
                        else:
                            name = ev.text
                            if self.drop_matcher:
                                name = self.drop_matcher(ev.text) or ev.text
                            ev.text = name
                            self.session.add_drop(name)
                            if self.session.target_mob_id:
                                self.db.seen_drop(self.session.target_mob_id, name)
                            out.append({"kind": "drop", "value": 0, "text": tr("Drop: {v}", v=name), "item": name})
                        self.db.event(ev.kind, ev.value, ev.text, self.map_name)
                    self._prev["pickups"] = lines

                if self._due("mapname", 3.0, now):
                    # the minimap title has two lines (area, then map: 'Hidden Street' /
                    # 'Free Market <9>'); a tight crop easily cuts the second, so pad it
                    r = R["mapname"]
                    padded = Region(max(0, r.left - 10), max(0, r.top - 8), r.width + 20, r.height + 16)
                    img = grab.grab(padded, origin)
                    self._dump("mapname", img)
                    names = [l.text for l in ocr.read_lines(img, key="mapname") if len(l.text) >= 3]
                    t = names[-1] if names else ""
                    if t and t != self.map_name:
                        self.map_name = t
                        self._load_map_monsters()
                        out.append({"kind": "system", "text": tr("Map: {v}", v=t)})

                if self._due("channel", 3.0, now):
                    t = " ".join(l.text for l in ocr.read_lines(grab.grab(R["channel"], origin), key="channel"))
                    ch = parsers.parse_channel(t)
                    if ch and ch != self.cfg.current_channel:
                        self.cfg.current_channel = ch
                        out.append({"kind": "system", "text": tr("Channel {v}", v=ch)})

                if win and now >= self._next_chdlg:
                    # the Change Channel window shows the channel you're on in blue
                    self._next_chdlg = now + 1.0
                    frame = grab.grab_full(win)
                    rect = self._timed("chdialog", find_selected_tile, frame)
                    ch = read_tile(ocr, frame, rect) if rect else None
                    dark = float(frame[::16, ::16].mean()) < 22     # the fade while switching
                    new = self.chwatch.feed(ch, rect is not None, dark, now)
                    if rect is not None:
                        self._dump("chdialog", frame[rect[1]:rect[1] + rect[3], rect[0]:rect[0] + rect[2]])
                    if new and new != self.cfg.current_channel:
                        self.cfg.current_channel = new
                        out.append({"kind": "system", "text": tr("Channel {v} (from the Change Channel window)", v=new)})
                    if now >= self._next_win:
                        # Character Stat (S) and Skill Inventory (K): read them when they're open
                        self._next_win = now + 2.0
                        st, sk = self._timed("statwin", self.winreader.read, ocr, frame)
                        c = self.cfg.combat
                        if st:
                            ch = {**st.as_dict(), "at": time.strftime("%H:%M")}
                            if {k: v for k, v in ch.items() if k != "at"} != \
                                    {k: v for k, v in (c.get("char") or {}).items() if k != "at"}:
                                out.append({"kind": "system", "text": tr(
                                    "Read your Stat window: INT {i}, MAGIC {m}, ATTACK {a}–{b}",
                                    i=st.int_, m=st.magic, a=st.attack_lo, b=st.attack_hi)})
                            self.char = ch
                        if sk:
                            new_sk = {k: v for k, v in sk.items() if (c.get("skills") or {}).get(k) != v}
                            if new_sk:
                                out.append({"kind": "system", "text": tr("Read your skills: {v}", v=", ".join(
                                    f"{k} {v}" for k, v in new_sk.items()))})
                            self.skills = {**self.skills, **sk}
                        qw: dict = {}
                        if self.winreader.quests:
                            qw.update(self.winreader.quests)
                            out.append({"kind": "system", "text": tr("Read your quests from the Quest window")})
                        if self.winreader.helper:
                            # the Quest Helper stays on screen: progress updates as you play
                            qw["helper"] = self.winreader.helper
                        if qw:
                            self.questwin = {**qw, "n": self.questwin.get("n", 0) + 1}

                if now >= self._next_level and ("level" in R or "expbar" in R):
                    self._next_level = now + 8
                    lv = self._timed("level", read_level, ocr, grab.grab(self._level_region(), origin))
                    if lv and lv == self._level_pending and lv != self.level:
                        self.level = lv
                        out.append({"kind": "system", "text": tr("Level {n} (read from the screen)", n=lv),
                                    "level": lv})
                    self._level_pending = lv or 0

                if self._due("minimap", self.cfg.minimap_interval, now):
                    img = None
                    if win:
                        # the minimap's size changes with every map: find its picture each time
                        corner = grab.grab(Region(0, 0, min(700, win.width), min(600, win.height)), origin)
                        box = minimap.find_map_box(corner)
                        if box:
                            x, y, w, h = box
                            img = corner[y:y + h, x:x + w]
                    if img is None:
                        img = grab.grab(R["minimap"], origin)
                    self._dump("minimap", img)
                    n = self._timed("minimap", minimap.count_players, img)
                    self.players = n
                    self._record_crowd(n, now)

                if out:
                    self.events.emit(out)
                    self.db.commit()
                if out or now >= self._next_status:
                    # the overlay repaints on every status: twice a second is plenty
                    self._next_status = now + 0.5
                    st = self._status()
                    self.status.emit(st)
                    self._write_status(st, now)
            except Exception:
                self.error.emit(traceback.format_exc(limit=3))
                time.sleep(1)
            time.sleep(0.05)
        grab.close()

    def _record_crowd(self, n: int, now: float) -> None:
        """Store a crowd sample once two reads agree (loading screens and
        channel changes give one-off garbage), at most every 20 s."""
        ch = self.cfg.current_channel
        if not ch:
            return
        key = (n, ch)
        if self._mm_pending != key:
            self._mm_pending = key
            return
        mkey = (self.map_name or "?", ch)
        if now - self._last_crowd.get(mkey, 0) >= 20:
            self.db.crowd(mkey[0], ch, n)
            self._last_crowd[mkey] = now
            self.db.commit()

    def _level_region(self) -> Region:
        """The LV badge: its own region if set up, else the strip of the
        bottom bar to the left of the EXP text (where the badge sits)."""
        R = self.cfg.regions
        if "level" in R:
            return R["level"]
        e = R["expbar"]
        x0 = max(0, e.left - 720)
        y0 = max(0, e.top - 10)
        h = e.height + 20
        if self.win:
            h = max(1, min(h, self.win.height - y0))
        return Region(x0, y0, e.left - x0, h)

    def _write_status(self, st: dict, now: float) -> None:
        """data/debug/status.json: what the overlay shows right now plus the
        last events, so a reading can be checked without looking at the UI."""
        if now - self._dump_at.get("status", 0) < 3:
            return
        self._dump_at["status"] = now
        try:
            d = app_dir() / "debug"
            d.mkdir(exist_ok=True)
            pt, wt = time.process_time(), time.time()
            cpu = (pt - self._cpu0[0]) / max(1e-6, wt - self._cpu0[1]) * 100
            self._cpu0 = (pt, wt)
            perf = {k: f"{v[0]:.0f}x {v[1] / max(1, v[0]) * 1000:.0f}ms" for k, v in self.perf.items()}
            self.perf = {}
            from .wgc import SOURCE
            data = {"time": time.strftime("%H:%M:%S"), "status": st,
                    "perf": {"cpu_pct_of_one_core": round(cpu), "window_frames": SOURCE.frames, **perf},
                    "window": vars(self.win) if self.win else None,
                    "recent": list(self.recent)[-12:]}
            tmp = d / "status.json.tmp"
            tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
            tmp.replace(d / "status.json")
        except Exception:
            pass

    def crowd_rows(self):
        return self.db.crowd_rows(self.map_name or "?") if self.db else []

    def _status(self, paused: bool = False) -> dict:
        s = self.session
        b = s.bar
        return {
            "paused": paused,
            "players": self.players,
            "mesos": s.mesos,
            "exp": b.exp if b else None,
            "pct": b.pct if b else None,
            "exp_h": s.per_hour(s.exp_gained),
            "pct_h": s.pct_per_hour(),
            "meso_h": s.per_hour(s.mesos),
            "meso_10m": s.window(s.meso_log, 600),
            "meso_60m": s.window(s.meso_log, 3600),
            "exp_10m": s.window(s.exp_log, 600),
            "exp_60m": s.window(s.exp_log, 3600),
            "kills": s.kills,
            "target_kills": s.target_kills,
            "per_kill": s.per_kill_exp(),
            "party": s.party_mode(),
            "kills_estimated": s.kills_estimated,
            "map_monsters": len(s.map_exps),
            "remaining": s.remaining_exp(),
            "session_min": (time.time() - s.started) / 60,
            "ttl": s.time_to_level_min(),
            "active_s": s.active_s,
            "map": self.map_name,
            "channel": self.cfg.current_channel,
            "level": self.level,
            "capture": self.win.method if self.win else "none",
            "char": self.char,
            "skills": self.skills,
            "questwin": self.questwin,
        }
