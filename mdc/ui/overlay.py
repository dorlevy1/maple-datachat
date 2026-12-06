"""The Data Chat window, styled like meso.watch: header stats, then tabs
Feed · Rates · Hunt · Quests · Channels. Always on top, draggable."""
from __future__ import annotations

import time
from html import escape

from PySide6.QtCore import QPoint, Qt, QTimer
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (QButtonGroup, QFrame, QGridLayout, QHBoxLayout, QLabel, QMenu, QProgressBar,
                               QPushButton, QScrollArea, QTextBrowser,
                               QVBoxLayout, QWidget)

from ..config import Config
from ..stats import rank_channels
from ..worker import Worker
from . import theme as T
from .hunt import HuntTab
from .quests import QuestsTab
from ..i18n import is_rtl, tr
from .widgets import DataLoader, NavTabs, Stepper, chip, panel

MAX_LINES = 500
FILTERS = [("all", "All"), ("global", "Global"), ("trade", "Trade"), ("party", "Party"), ("exp", "XP"),
           ("drop", "Drops")]
FILTER_KINDS = {"all": None, "global": {"global", "friend", "system"}, "trade": {"trade"},
                "party": {"party"}, "exp": {"exp"}, "drop": {"drop", "meso"}}


class Overlay(QWidget):
    def __init__(self, cfg: Config, worker: Worker, on_calibrate, on_manual=None, on_lang=None) -> None:
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground)  # needs FramelessWindowHint on Windows
        self.setWindowTitle("Data Chat")
        self.cfg, self.worker, self.on_calibrate = cfg, worker, on_calibrate
        self.on_manual = on_manual
        self.on_lang = on_lang
        self.setLayoutDirection(Qt.RightToLeft if is_rtl() else Qt.LeftToRight)
        self._drag: QPoint | None = None
        self._feed: list[tuple[str, str]] = []       # (kind, html line), newest last
        self._filter = "all"
        self.resize(480, 760)

        root = QWidget(self, objectName="root")
        root.setStyleSheet(T.QSS)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(root)
        lay = QVBoxLayout(root)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(10)
        lay.addWidget(self._header())

        self.tabs = NavTabs()
        self.tabs.addTab(self._feed_tab(), tr("Feed"))
        self.tabs.addTab(self._rates_tab(), tr("Rates"))
        self.hunt = HuntTab(cfg, worker)
        self.tabs.addTab(self.hunt, tr("Hunt"))
        self.quests = QuestsTab(cfg)
        self.tabs.addTab(self.quests, tr("Quests"))
        self.tabs.addTab(self._channels_tab(), tr("Channels"))
        from .web import WebTab
        self.tabs.addTab(WebTab(), "meso.watch")
        lay.addWidget(self.tabs, 1)
        foot = QLabel(tr("Reads your screen only · right-click for settings"), objectName="muted",
                      alignment=Qt.AlignCenter)
        lay.addWidget(foot)

        self._push("system", tr("Loading OCR models (a few seconds)…"))
        worker.events.connect(self.add_events)
        worker.status.connect(self.update_status)
        worker.error.connect(lambda e: self._push("system", tr("error: {e}", e=e.strip().splitlines()[-1])))
        QTimer(self, interval=5000, timeout=self.refresh_channels).start()
        QTimer(self, interval=15000, timeout=self._snapshot).start()

        self.loader = DataLoader()
        self.loader.loaded.connect(self._data_loaded)
        self.loader.icon.connect(self._icon_loaded)
        self._icon_timer = QTimer(self, singleShot=True, interval=1500, timeout=self.quests.render)
        self.loader.start()

    # ---------- header ----------
    def _header(self) -> QWidget:
        p = panel()
        v = QVBoxLayout(p)
        v.setContentsMargins(12, 10, 12, 12)
        v.setSpacing(8)
        top = QHBoxLayout()
        self.title = QLabel("Data Chat", objectName="title")
        self.where = QLabel("", objectName="muted")
        self.live = QLabel(tr("● Live"), objectName="muted")
        self.ch = QLabel(tr("Ch ?"), objectName="pill")
        top.addWidget(self.title)
        top.addWidget(self.where, 1)
        top.addWidget(self.live)
        top.addWidget(self.ch)
        v.addLayout(top)
        self.bar = QProgressBar(maximum=10000, textVisible=True)
        self.bar.setFormat("EXP –")
        v.addWidget(self.bar)
        g = QGridLayout()
        g.setSpacing(6)
        f1, self.h_players, s1 = chip(tr("On map"))
        s1.setText(tr("players"))
        f2, self.h_m10, self.h_m10s = chip(tr("Mesos 10 min"))
        f3, self.h_m60, self.h_m60s = chip(tr("Mesos 1 hour"))
        f4, self.h_exph, self.h_exphs = chip(tr("EXP / hour"))
        for i, f in enumerate((f1, f2, f3, f4)):
            g.addWidget(f, 0, i)
        v.addLayout(g)
        return p

    # ---------- feed ----------
    def _feed_tab(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(8, 8, 8, 8)
        row = QHBoxLayout()
        row.setSpacing(4)
        self._seg = QButtonGroup(self)
        for key, label in FILTERS:
            b = QPushButton(tr(label), objectName="seg", checkable=True)
            b.setChecked(key == "all")
            b.clicked.connect(lambda _=False, k=key: self._set_filter(k))
            self._seg.addButton(b)
            row.addWidget(b)
        row.addStretch(1)
        v.addLayout(row)
        self.feed = QTextBrowser(openLinks=False)
        v.addWidget(self.feed, 1)
        return w

    def _line(self, kind: str, text: str, who: str = "", chat: bool = False) -> str:
        color = T.KIND.get(kind, T.INK)
        tag = tr(T.TAG.get(kind, ""))
        stamp = time.strftime("%H:%M")
        who_html = f"<b>{escape(who)}:</b> " if who else ""
        tag_td = (f"<td width='52'><span style='color:{color}; font-size:9px; font-weight:800; "
                  f"border:1px solid {color}'>&nbsp;{tag}&nbsp;</span></td>")
        # chat is shown exactly as typed (left to right); our own lines follow the UI language
        body = f"{who_html}{escape(text)}"
        rtl = is_rtl() and not chat and kind not in ("global", "trade", "friend", "party")
        text_td = (f"<td align='{'right' if is_rtl() else 'left'}' dir='{'rtl' if rtl else 'ltr'}'>"
                   f"<span style='color:{color}'>{body}</span></td>")
        time_td = (f"<td width='38' align='{'left' if is_rtl() else 'right'}'>"
                   f"<span style='color:{T.MUTED}; font-size:10px'>{stamp}</span></td>")
        cells = (time_td + text_td + tag_td) if is_rtl() else (tag_td + text_td + time_td)
        return f"<table width='100%' cellspacing='0' cellpadding='2'><tr>{cells}</tr></table>"

    def _push(self, kind: str, text: str, who: str = "", chat: bool = False) -> None:
        html = self._line(kind, text, who, chat)
        self._feed.append((kind, html))
        if len(self._feed) > MAX_LINES:
            self._feed = self._feed[-MAX_LINES:]
        keep = FILTER_KINDS[self._filter]
        if keep is None or kind in keep:
            sb = self.feed.verticalScrollBar()
            at_bottom = sb.value() >= sb.maximum() - 4
            self.feed.append(html)
            if at_bottom:
                sb.setValue(sb.maximum())

    def _set_filter(self, key: str) -> None:
        self._filter = key
        keep = FILTER_KINDS[key]
        self.feed.setHtml("".join(h for k, h in self._feed if keep is None or k in keep))
        self.feed.verticalScrollBar().setValue(self.feed.verticalScrollBar().maximum())

    def add_events(self, events: list[dict]) -> None:
        for e in events:
            if e["kind"] == "chat":
                self._push(e.get("channel", "global"), e["text"], e.get("name", ""), chat=True)
            else:
                self._push(e["kind"], e["text"])
                if e["kind"] == "drop":
                    self.hunt.on_drop(e.get("item", ""))

    # ---------- rates ----------
    def _rates_tab(self) -> QWidget:
        w = QWidget()
        g = QGridLayout(w)
        g.setContentsMargins(10, 10, 10, 10)
        g.setSpacing(8)
        self.rates = {}
        cells = [("meso10", "Mesos · last 10 min"), ("meso60", "Mesos · last hour"),
                 ("mesoh", "Mesos / hour (avg)"), ("mesos", "Mesos this session"),
                 ("exp10", "EXP · last 10 min"), ("exp60", "EXP · last hour"),
                 ("exph", "EXP / hour (avg)"), ("ttl", "Time to level"),
                 ("kills", "Kills this session"), ("time", "Hunting time")]
        for i, (key, label) in enumerate(cells):
            f, val, sub = chip(tr(label))
            val.setObjectName("huge")
            self.rates[key] = (val, sub)
            g.addWidget(f, i // 2, i % 2)
        g.setRowStretch(len(cells) // 2, 1)
        return w

    # ---------- channels ----------
    def _channels_tab(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(10, 10, 10, 10)
        row = QHBoxLayout()
        row.addWidget(QLabel(tr("Current channel"), objectName="muted"))
        self.ch_spin = Stepper(minimum=0, maximum=99, value=self.cfg.current_channel, prefix=tr("Ch {n}", n="").strip() + " ")
        self.ch_spin.valueChanged.connect(self._set_channel)
        row.addWidget(self.ch_spin)
        row.addWidget(QLabel(tr("of"), objectName="muted"))
        self.ch_total = Stepper(minimum=1, maximum=99, value=40)
        row.addWidget(self.ch_total)
        row.addStretch(1)
        v.addLayout(row)
        self.ch_best = QFrame(objectName="best")
        bl = QVBoxLayout(self.ch_best)
        bl.setContentsMargins(12, 8, 12, 10)
        bl.setSpacing(0)
        bl.addWidget(QLabel(tr("BEST KNOWN FOR THIS MAP"), objectName="cap"))
        self.ch_hint = QLabel(tr("No fresh data yet"), objectName="title")
        bl.addWidget(self.ch_hint)
        self.ch_hint_sub = QLabel(tr("Every channel you visit gets recorded"), objectName="muted")
        bl.addWidget(self.ch_hint_sub)
        v.addWidget(self.ch_best)
        head = QHBoxLayout()
        for text, stretch in (("CH", 0), ("PLAYERS", 1), ("SEEN", 0), ("AVG NOW", 0)):
            lab = QLabel(tr(text), objectName="cap")
            if not stretch:
                lab.setFixedWidth(70 if text != "CH" else (78 if is_rtl() else 54))
            head.addWidget(lab, stretch)
        head.setContentsMargins(12, 4, 22, 0)
        v.addLayout(head)
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        body = QWidget()
        self.ch_rows = QVBoxLayout(body)
        self.ch_rows.setContentsMargins(0, 0, 6, 0)
        self.ch_rows.setSpacing(5)
        area.setWidget(body)
        v.addWidget(area, 1)
        return w

    def _set_channel(self, ch: int) -> None:
        self.cfg.current_channel = ch
        self.cfg.save()

    def _ch_row(self, p, mine: bool) -> QFrame:
        f = QFrame(objectName="chrow_me" if mine else "chrow")
        h = QHBoxLayout(f)
        h.setContentsMargins(10, 5, 10, 5)
        ch = QLabel(tr("Ch {n}", n=p.channel), objectName="big")
        ch.setFixedWidth(78 if is_rtl() else 54)
        h.addWidget(ch)
        cell = QHBoxLayout()
        cell.setSpacing(8)
        if p.last_players is None:
            cell.addWidget(QLabel("?", objectName="muted"))
        else:
            n = p.last_players
            color = T.UP if n <= 2 else T.ORANGE if n <= 6 else T.DOWN
            bar = QFrame()
            bar.setFixedSize(max(8, min(120, n * 10)), 10)
            bar.setStyleSheet(f"background:{color}; border-radius:5px;")
            cell.addWidget(bar)
            num = QLabel(str(n), objectName="big")
            cell.addWidget(num)
        cell.addStretch(1)
        h.addLayout(cell, 1)
        seen = tr("never") if p.age_min is None else (tr("now") if p.age_min < 1 else tr("{n} min", n=f"{p.age_min:.0f}"))
        for text, width in ((seen, 70), ("" if p.hour_avg is None else f"{p.hour_avg:.1f}", 70)):
            lab = QLabel(text, objectName="muted")
            lab.setFixedWidth(width)
            h.addWidget(lab)
        return f

    def refresh_channels(self) -> None:
        picks = rank_channels(self.worker.crowd_rows(), self.ch_total.value())
        while self.ch_rows.count():
            it = self.ch_rows.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        for p in picks:
            self.ch_rows.addWidget(self._ch_row(p, p.channel == self.cfg.current_channel))
        self.ch_rows.addStretch(1)
        best = next((p for p in picks if p.age_min is not None and p.age_min <= 30), None)
        if best:
            key = "Channel {ch} · 1 player" if best.last_players == 1 else "Channel {ch} · {n} players"
            self.ch_hint.setText(tr(key, ch=best.channel, n=best.last_players))
            self.ch_hint_sub.setText(tr("seen {n} min ago", n=f"{best.age_min:.0f}"))
        else:
            self.ch_hint.setText(tr("No fresh data yet"))
            self.ch_hint_sub.setText(tr("Every channel you visit gets recorded"))

    # ---------- data ----------
    def _data_loaded(self, gd) -> None:
        self.hunt.set_data(gd)
        self.quests.set_data(gd)

    def _icon_loaded(self, mob_id: int, path: str) -> None:
        self.hunt.set_icon(mob_id, path)
        self._icon_timer.start()   # re-render quest pictures once the burst settles

    # ---------- live status ----------
    def update_status(self, s: dict) -> None:
        self.live.setText(tr("⏸ Paused") if s["paused"] else tr("● Live"))
        self.ch.setText(tr("Ch {n}", n=s['channel'] or '?'))
        self.where.setText(f"  {s['map']}" if s.get("map") else "")
        if s["exp"] is not None:
            self.bar.setValue(int(s["pct"] * 100))
            self.bar.setFormat(f"EXP {s['exp']:,}  ·  {s['pct']:.2f}%")
        self.h_players.setText(str(s["players"]))
        self.h_m10.setText(T.fmt_k(s["meso_10m"]))
        self.h_m10s.setText(tr("≈ {v}/h pace", v=T.fmt_k(s['meso_10m'] * 6)))
        self.h_m60.setText(T.fmt_k(s["meso_60m"]))
        self.h_m60s.setText(tr("session {v}", v=T.fmt_k(s['mesos'])))
        self.h_exph.setText(T.fmt_k(s["exp_h"]))
        self.h_exphs.setText(tr("{v}%/h", v=f"{s['pct_h']:.1f}"))
        r = self.rates
        sets = {
            "meso10": (T.fmt_k(s["meso_10m"]), tr("what you picked up")),
            "meso60": (T.fmt_k(s["meso_60m"]), tr("wall clock, breaks included")),
            "mesoh": (T.fmt_k(s["meso_h"]), tr("active hunting only")),
            "mesos": (T.fmt_k(s["mesos"]), ""),
            "exp10": (T.fmt_k(s["exp_10m"]), ""),
            "exp60": (T.fmt_k(s["exp_60m"]), ""),
            "exph": (T.fmt_k(s["exp_h"]), tr("{v}% of a level", v=f"{s['pct_h']:.2f}")),
            "ttl": (T.fmt_min(s["ttl"]), tr("at this pace")),
            "kills": (f"{s['kills']:,}", tr("{v} EXP each", v=T.fmt_k(s['per_kill'])) if s.get("per_kill") else ""),
            "time": (T.fmt_min(s["active_s"] / 60), tr("of {v} online", v=T.fmt_min(s['session_min']))),
        }
        for k, (val, sub) in sets.items():
            r[k][0].setText(val)
            r[k][1].setText(sub)
        lv = s.get("level") or 0
        if lv and lv != self.cfg.level:
            self.cfg.level = lv
            self.quests.level.setValue(lv)      # re-renders the quest advice for the real level
            self.cfg.save()
        self.hunt.update_status(s)
        qw = s.get("questwin") or {}
        if qw.get("n") and qw["n"] != getattr(self, "_questwin_n", 0):
            self._questwin_n = qw["n"]
            self.quests.apply_questwin(qw)
        if s["channel"] and s["channel"] != self.ch_spin.value():
            self.ch_spin.blockSignals(True)
            self.ch_spin.setValue(s["channel"])
            self.ch_spin.blockSignals(False)
            self.refresh_channels()          # the Channels tab follows at once

    def _snapshot(self) -> None:
        """Our windows are hidden from screen captures, so keep a picture of
        the overlay (and where it is) in data/debug for checking by eye."""
        if not self.isVisible():
            return
        try:
            import json
            from ..config import app_dir
            d = app_dir() / "debug"
            d.mkdir(exist_ok=True)
            self.grab().save(str(d / "overlay.png"))
            g = self.frameGeometry()
            scr = self.screen()
            info = {"x": g.x(), "y": g.y(), "w": g.width(), "h": g.height(),
                    "dpr": scr.devicePixelRatio() if scr else 1.0,
                    "screen": scr.name() if scr else "", "tab": self.tabs.stack.currentIndex()}
            (d / "overlay.json").write_text(json.dumps(info), encoding="utf-8")
        except Exception:
            pass

    # ---------- window behaviour ----------
    def mousePressEvent(self, e) -> None:
        if e.button() == Qt.LeftButton:
            self._drag = e.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, e) -> None:
        if self._drag is not None and e.buttons() & Qt.LeftButton:
            self.move(e.globalPosition().toPoint() - self._drag)

    def mouseReleaseEvent(self, e) -> None:
        if self._drag is not None:
            self.cfg.overlay_pos = [self.x(), self.y()]
        self._drag = None

    def contextMenuEvent(self, e) -> None:
        m = QMenu(self)
        items = [(tr("Set up regions (Win+Shift+S)…"), self.on_calibrate)]
        for label, fn in items + [
                          (tr("Reset session"), self.worker.reset_session),
                          (tr("Quit"), self.close)]:
            a = QAction(label, m)
            a.triggered.connect(fn)
            m.addAction(a)
        if self.on_lang:
            lm = m.addMenu("Language / שפה")
            for code, label in (("en", "English"), ("he", "עברית")):
                a = QAction(label, lm, checkable=True, checked=(self.cfg.lang or "en") == code)
                a.triggered.connect(lambda _=False, c=code: self.on_lang(c))
                lm.addAction(a)
        m.exec(e.globalPos())

    def closeEvent(self, e) -> None:
        self.cfg.overlay_pos = [self.x(), self.y()]
        self.cfg.save()
        self.worker.stop()
        self.worker.wait(3000)
        super().closeEvent(e)
