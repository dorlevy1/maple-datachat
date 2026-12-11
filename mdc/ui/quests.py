"""Quests tab: add the quests you have and get a step-by-step guide for
each one, with the map, where the NPC stands, where the monsters spawn,
hidden portals and the way there from the nearest town."""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QStandardItem, QStandardItemModel
from PySide6.QtWidgets import (QCompleter, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton,
                               QScrollArea, QVBoxLayout, QWidget)

from ..config import Config
from ..gamedata import CREDIT, GameData, cached_image
from ..i18n import is_rtl, tr
from ..planner import plan_quests, quest_card, quest_steps
from . import theme as T
from .mapview import MapView
from .widgets import Clickable, Stepper, pixmap

STEP_COLOR = {"talk": T.ORANGE, "hunt": "#e0352b", "get": "#1aa3d9", "return": T.UP}


def _clear(layout) -> None:
    while layout.count():
        it = layout.takeAt(0)
        if it.widget():
            w = it.widget()
            w.hide()             # gone now, not when deleteLater runs
            w.setParent(None)
            w.deleteLater()
        elif it.layout():
            _clear(it.layout())


def _icons(urls: list[str], size: int = 34) -> QWidget:
    w = QWidget()
    h = QHBoxLayout(w)
    h.setContentsMargins(0, 0, 0, 0)
    h.setSpacing(2)
    for u in urls[:3]:
        p = cached_image(u)
        lab = QLabel()
        lab.setFixedSize(size, size)
        lab.setAlignment(Qt.AlignCenter)
        if p:
            lab.setPixmap(pixmap(str(p), size))
        h.addWidget(lab)
    return w


def _tag(text: str, bg: str, fg: str = T.INK) -> QLabel:
    lab = QLabel(text)
    lab.setStyleSheet(f"background:{bg}; color:{fg}; border:2px solid {T.WOOD}; border-radius:9px;"
                      "padding:1px 8px; font-weight:800; font-size:11px;")
    return lab


RATING = {"easy": ("#1f8a3b", "#dff5e3"), "ok": ("#8a5a00", "#fff1c4"),
          "hard": ("#b3261e", "#ffe1dc"), "no": ("#b3261e", "#ffe1dc")}


def _verdict_text(v) -> str:
    if v.rating == "no":
        if v.casts and v.hit < 0.05:
            return tr("You miss it every time: needs {n} ACC", n=v.acc_need or "999+")
        return tr("can't hurt it (immune to your skills)")
    bits = [tr("{n} casts", n=v.casts) if v.casts != 1 else tr("1 cast")]
    if v.skill:
        bits[0] += f" · {v.skill}"
    if v.hit < 0.995:
        bits.append(tr("{p}% hit (ACC {n} for 100%)", p=f"{v.hit * 100:.0f}", n=v.acc_need or "999+"))
    if v.down:
        bits.append(tr("downs you in {n} hits", n=v.down))
    head = {"easy": tr("Easy"), "ok": tr("Doable"), "hard": tr("Hard")}[v.rating]
    return f"{head}: " + " · ".join(bits)


def _mob_line(gd: GameData, name: str, count: int | None, map_id: int | None, judge) -> QWidget:
    """'Drake ×23' and, once your stats are known, whether you can take it."""
    w = QWidget()
    h = QHBoxLayout(w)
    h.setContentsMargins(0, 0, 0, 0)
    h.setSpacing(6)
    lab = QLabel(f"{name} ×{count}" if count else name)
    lab.setStyleSheet("font-weight:800;")
    h.addWidget(lab)
    mob = None
    cands = [m for m in gd.mobs.values() if m["name"] == name]
    if map_id:
        cands = [m for m in cands if any(s.get("map_id") == map_id for s in m.get("spawns") or [])] or cands
    mob = cands[0] if cands else None
    v = judge(mob) if (judge and mob) else None
    if mob:
        lv = QLabel(tr("Lv.{n}", n=mob.get("level", "?")), objectName="muted")
        h.addWidget(lv)
    if v:
        fg, bg = RATING[v.rating]
        t = QLabel(_verdict_text(v), wordWrap=True)
        t.setStyleSheet(f"background:{bg}; color:{fg}; border-radius:7px; padding:1px 7px; font-weight:800;"
                        "font-size:11px;")
        h.addWidget(t, 1)
    else:
        h.addStretch(1)
    return w


class StepView(QFrame):
    def __init__(self, gd: GameData, n: int, st, judge=None) -> None:
        super().__init__()
        self.setStyleSheet("StepView { background:#fffdf6; border:2px solid #e5c999; border-radius:12px; }")
        g = QGridLayout(self)
        g.setContentsMargins(10, 8, 10, 10)
        g.setHorizontalSpacing(10)
        num = QLabel(str(n))
        num.setFixedSize(28, 28)
        num.setAlignment(Qt.AlignCenter)
        num.setStyleSheet(f"background:{STEP_COLOR.get(st.kind, T.ORANGE)}; color:white; border:2px solid {T.WOOD_DARK};"
                          "border-radius:14px; font-weight:900; font-size:13px;")
        g.addWidget(num, 0, 0, Qt.AlignTop)
        head = QVBoxLayout()
        head.setSpacing(2)
        head.addWidget(QLabel(st.title, objectName="big", wordWrap=True))
        for line in st.lines:
            lab = QLabel(line, wordWrap=True)
            lab.setStyleSheet("font-weight:700;")
            head.addWidget(lab)
        for line in st.notes:
            lab = QLabel(line, wordWrap=True)
            lab.setStyleSheet(f"color:{T.MUTED};")
            head.addWidget(lab)
        if st.route and len(st.route) > 1:
            # one map per line: long English names inside a Hebrew sentence wrap badly
            cap = QLabel(tr("Getting there ({n} maps):", n=len(st.route) - 1))
            cap.setStyleSheet("font-weight:800; margin-top:4px;")
            head.addWidget(cap)
            for i, name in enumerate(st.route):
                mark = "●" if i == 0 else ("◆" if i == len(st.route) - 1 else "↓")
                lab = QLabel(f"{mark}  {name}")
                lab.setStyleSheet(("font-weight:800;" if i in (0, len(st.route) - 1) else "")
                                  + f"color:{T.INK if i in (0, len(st.route) - 1) else T.MUTED};")
                lab.setLayoutDirection(Qt.LeftToRight)
                lab.setAlignment((Qt.AlignRight if is_rtl() else Qt.AlignLeft) | Qt.AlignVCenter)
                head.addWidget(lab)
        g.addLayout(head, 0, 1)
        g.addWidget(_icons(st.icon_urls), 0, 2, Qt.AlignTop | Qt.AlignRight)
        row = 1
        if st.options:
            # several maps can give this item: one button each, tap to open the way there
            self.gd = gd
            box = QVBoxLayout()
            box.setSpacing(6)
            self._opt_btns = []
            for o in st.options:
                b = Clickable("tile")
                bl = QVBoxLayout(b)
                bl.setContentsMargins(10, 6, 10, 7)
                bl.setSpacing(3)
                mp = QLabel(o["map_name"])
                mp.setStyleSheet("font-weight:900;")
                bl.addWidget(mp)
                if o["mobs"]:
                    for m, c in o["mobs"]:
                        bl.addWidget(_mob_line(gd, m, c, o["map_id"], judge))
                else:
                    bl.addWidget(QLabel(tr("named in the quest"), objectName="muted"))
                b.clicked.connect(lambda o=o, b=b: self._open_option(o, b))
                box.addWidget(b)
                self._opt_btns.append(b)
            g.addLayout(box, row, 0, 1, 3)
            row += 1
            self._opt_area = QVBoxLayout()
            g.addLayout(self._opt_area, row, 0, 1, 3)
            row += 1
        if st.mob_ids and st.kind == "hunt" and judge:
            for mid in dict.fromkeys(st.mob_ids):
                m = gd.mobs.get(mid)
                if m:
                    g.addWidget(_mob_line(gd, m["name"], None, st.map_id, judge), row, 0, 1, 3)
                    row += 1
        if st.map_id and st.kind != "return":
            mv = MapView(gd, st.map_id, st.mob_ids, st.npc_id, width=340)
            g.addWidget(mv, row, 0, 1, 3, Qt.AlignHCenter)
            row += 1
            hidden = [m.label for m in mv.markers if m.kind == "hidden"]
            if hidden:
                h = QLabel(tr("Hidden portal here (purple ?): {v}", v=", ".join(dict.fromkeys(hidden))), wordWrap=True)
                h.setStyleSheet("color:#6a2fae; font-weight:700;")
                g.addWidget(h, row, 0, 1, 3)
                row += 1
        if st.links:
            lr = QHBoxLayout()
            for label, url in st.links:
                if url:
                    b = QPushButton(label, objectName="flat")
                    b.clicked.connect(lambda _=False, u=url: QDesktopServices.openUrl(QUrl(u)))
                    lr.addWidget(b)
            lr.addStretch(1)
            g.addLayout(lr, row, 0, 1, 3)


    def _open_option(self, o: dict, btn) -> None:
        for b in self._opt_btns:
            b.setObjectName("tile_on" if b is btn else "tile")
            b.style().unpolish(b)
            b.style().polish(b)
        _clear(self._opt_area)
        if len(o["route"]) > 1:
            cap = QLabel(tr("Getting there ({n} maps):", n=len(o["route"]) - 1))
            cap.setStyleSheet("font-weight:800; margin-top:4px;")
            self._opt_area.addWidget(cap)
            for i, name in enumerate(o["route"]):
                mark = "●" if i == 0 else ("◆" if i == len(o["route"]) - 1 else "↓")
                lab = QLabel(f"{mark}  {name}")
                lab.setStyleSheet(("font-weight:800;" if i in (0, len(o["route"]) - 1) else "")
                                  + f"color:{T.INK if i in (0, len(o['route']) - 1) else T.MUTED};")
                lab.setLayoutDirection(Qt.LeftToRight)
                lab.setAlignment((Qt.AlignRight if is_rtl() else Qt.AlignLeft) | Qt.AlignVCenter)
                self._opt_area.addWidget(lab)
        mv = MapView(self.gd, o["map_id"], o.get("mob_ids", []), None, width=340)
        self._opt_area.addWidget(mv, 0, Qt.AlignHCenter)
        hidden = [m.label for m in mv.markers if m.kind == "hidden"]
        if hidden:
            h = QLabel(tr("Hidden portal here (purple ?): {v}", v=", ".join(dict.fromkeys(hidden))), wordWrap=True)
            h.setStyleSheet("color:#6a2fae; font-weight:700;")
            self._opt_area.addWidget(h)


class QuestView(QFrame):
    def __init__(self, gd: GameData, qid: int, level: int | None, on_remove, progress: dict | None = None,
                 on_close=None, judge=None) -> None:
        super().__init__(objectName="panel")
        c = quest_card(gd, qid, level)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 12)
        v.setSpacing(8)
        head = QFrame(objectName="qhead")
        head.setStyleSheet(f"QFrame#qhead {{ background: qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 {T.ORANGE_LIGHT}, stop:1 {T.ORANGE});"
                           f"border:0; border-bottom:3px solid {T.WOOD}; border-top-left-radius:11px;"
                           "border-top-right-radius:11px; }")
        hl = QHBoxLayout(head)
        hl.setContentsMargins(12, 8, 8, 8)
        name = QLabel(c.name, objectName="title", wordWrap=True)
        hl.addWidget(name, 1)
        hl.addWidget(_tag(tr("Lv.{n}", n=c.level_min or 1), T.CREAM))
        if on_close:
            mn = QPushButton(tr("▾ Minimize"), objectName="flat")
            mn.setToolTip(tr("Back to the quest grid"))
            mn.clicked.connect(lambda: on_close(qid))
            hl.addWidget(mn)
        x = QPushButton("✕", objectName="flat")
        x.setFixedWidth(34)
        x.setToolTip(tr("Remove this quest"))
        x.clicked.connect(lambda: on_remove(qid))
        hl.addWidget(x)
        v.addWidget(head)
        body = QVBoxLayout()
        body.setContentsMargins(12, 0, 12, 0)
        body.setSpacing(8)
        if progress:
            from ..i18n import bidi
            pr = QLabel(tr("<b>Your progress:</b> {v}", v="") + "<br>" +
                        "<br>".join("• " + bidi(f"{k} {v}") for k, v in progress.items()), wordWrap=True)
            pr.setStyleSheet(f"color:{T.UP};")
            body.addWidget(pr)
        if c.description:
            d = QLabel(c.description, wordWrap=True)
            d.setStyleSheet(f"color:{T.MUTED}; font-style:italic;")
            body.addWidget(d)
        for w in c.warnings:
            lab = QLabel("⚠ " + w, wordWrap=True)
            lab.setStyleSheet(f"color:{T.DOWN}; font-weight:800;")
            body.addWidget(lab)
        for i, st in enumerate(quest_steps(gd, qid), 1):
            body.addWidget(StepView(gd, i, st, judge))
        rw = QHBoxLayout()
        rw.setSpacing(6)
        rw.addWidget(QLabel(tr("REWARD"), objectName="cap"))
        if c.reward_exp:
            rw.addWidget(_tag(tr("{n} EXP", n=f"{c.reward_exp:,}"), "#f3e6ff", "#6b2fa3"))
        if c.reward_mesos:
            rw.addWidget(_tag(tr("{n} mesos", n=f"{c.reward_mesos:,}"), "#fff1c4", "#8a5a00"))
        rw.addStretch(1)
        body.addLayout(rw)
        for it in c.reward_items:
            lab = QLabel("+ " + it, wordWrap=True)
            lab.setStyleSheet(f"color:{T.UP}; font-weight:700;")
            body.addWidget(lab)
        if c.next_name:
            body.addWidget(QLabel(tr("Next in the chain: {v}", v=c.next_name), objectName="muted"))
        v.addLayout(body)


class QuestTile(Clickable):
    """A quest in the grid: what it needs at a glance. Click to open it."""

    def __init__(self, gd: GameData, qid: int, level: int | None, progress: dict | None, on_open) -> None:
        super().__init__("tile")
        c = quest_card(gd, qid, level)
        self.setToolTip(tr("Click to open the full guide"))
        v = QVBoxLayout(self)
        v.setContentsMargins(8, 7, 8, 8)
        v.setSpacing(4)
        top = QHBoxLayout()
        top.setSpacing(6)
        top.addWidget(_icons([n.icon_url for n in c.needs if n.icon_url], 28))
        top.addStretch(1)
        lv = _tag(tr("Lv.{n}", n=c.level_min or 1), T.CREAM)
        top.addWidget(lv, 0, Qt.AlignTop)
        v.addLayout(top)
        name = QLabel(c.name, wordWrap=True)
        name.setStyleSheet("font-weight:900;")
        v.addWidget(name)
        from ..i18n import bidi
        done = progress or {}
        for n in c.needs[:3]:
            have = next((val for k, val in done.items() if k.lower().startswith(n.name.lower()[:6])), None)
            what = (tr("kill {n} {v}", n=n.count, v=n.name) if n.kind == "mob"
                    else tr("{n} {v}", n=n.count, v=n.name))
            row = QHBoxLayout()
            row.setSpacing(4)
            lab = QLabel(bidi(what), wordWrap=True)
            lab.setStyleSheet(f"color:{T.MUTED}; font-size:11px; font-weight:700;")
            row.addWidget(lab, 1)
            if have:
                row.addWidget(_tag(str(have), "#dff5e3", T.UP), 0, Qt.AlignTop)
            v.addLayout(row)
        if not c.needs:
            lab = QLabel(tr("Talk / deliver"), objectName="muted")
            lab.setStyleSheet("font-size:11px;")
            v.addWidget(lab)
        if c.warnings:
            w = QLabel("⚠ " + tr("{n} notes inside", n=len(c.warnings)) if len(c.warnings) > 1 else "⚠ " + c.warnings[0],
                       wordWrap=True)
            w.setStyleSheet(f"color:{T.DOWN}; font-size:10px; font-weight:700;")
            v.addWidget(w)
        v.addStretch(1)
        if c.reward_exp:
            r = QLabel(tr("{n} EXP", n=f"{c.reward_exp:,}"))
            r.setStyleSheet("color:#6b2fa3; font-size:11px; font-weight:800;")
            v.addWidget(r)
        self.clicked.connect(lambda: on_open(qid))


class QuestsTab(QWidget):
    def __init__(self, cfg: Config) -> None:
        super().__init__()
        self.cfg = cfg
        self.gd: GameData | None = None
        v = QVBoxLayout(self)
        v.setContentsMargins(10, 10, 10, 6)
        v.setSpacing(8)

        row = QHBoxLayout()
        row.addWidget(QLabel(tr("Your level"), objectName="muted"))
        self.level = Stepper(minimum=1, maximum=200, value=cfg.level or 1, prefix=tr("Lv. "))
        self.level.valueChanged.connect(self._level)
        row.addWidget(self.level)
        row.addStretch(1)
        clear = QPushButton(tr("Clear all"), objectName="flat")
        clear.clicked.connect(self._clear_all)
        row.addWidget(clear)
        v.addLayout(row)

        self.auto = QLabel(tr("Open the Quest window in the game (Q, In Progress tab): your quests show up here by "
                              "themselves. Click a quest there to pin its exact step and progress."),
                           wordWrap=True, objectName="muted")
        v.addWidget(self.auto)
        self.search = QLineEdit(placeholderText=tr("Add a quest you have (type its name)"))
        self.model = QStandardItemModel(self)
        comp = QCompleter(self.model, self)
        comp.setCaseSensitivity(Qt.CaseInsensitive)
        comp.setFilterMode(Qt.MatchContains)
        comp.activated.connect(self._add)
        self.search.setCompleter(comp)
        self.search.returnPressed.connect(lambda: self._add(self.search.text()))
        v.addWidget(self.search)

        self.area = QScrollArea()
        self.area.setWidgetResizable(True)
        self.area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.body = QWidget()
        self.list = QVBoxLayout(self.body)      # plan, then the grid of quests
        self.list.setContentsMargins(0, 0, 6, 0)
        self.list.setSpacing(12)
        self.area.setWidget(self.body)
        v.addWidget(self.area, 1)
        credit = QLabel(CREDIT, objectName="muted", wordWrap=True)
        credit.setStyleSheet("font-size:10px;")
        v.addWidget(credit)
        self._pending = QTimer(self, singleShot=True, interval=50, timeout=self._render_now)
        self.render()

    def set_data(self, gd: GameData) -> None:
        self.gd = gd
        self.model.clear()
        for q in sorted(gd.quests.values(), key=lambda q: (q.get("level_min") or 0, q["name"])):
            it = QStandardItem(f'{q["name"]} · Lv.{q.get("level_min") or 1} · {q.get("region", "")}')
            it.setData(q["id"], Qt.UserRole)
            self.model.appendRow(it)
        self.render()

    def apply_questwin(self, data: dict) -> None:
        """The Quest window (In Progress tab) was read: your quests are what
        it lists. Clicking a quest there pins its exact step and progress."""
        if not (self.gd and self.gd.ok and data):
            return
        from ..questread import read_helper, resolve
        changed = False
        pinned = dict(self.cfg.quest_pinned or {})
        prog_all = dict(self.cfg.quest_progress or {})
        quests = list(self.cfg.quests)
        gq = self.gd.quests

        def put(ids: list[int]) -> None:
            """New quests in, and a chain's next step replaces its old one."""
            for q in ids:
                ch = gq[q].get("chain")
                if ch:
                    quests[:] = [x for x in quests if x == q or gq.get(x, {}).get("chain") != ch]
                if q not in quests:
                    quests.append(q)

        if data.get("list"):
            ids, pinned, qid, progress = resolve(self.gd, data, pinned)
            put(ids)
            # the whole list fits in the window (not scrolled): what isn't there is done or dropped
            if ids and len(data["list"]) < 14:
                quests[:] = [q for q in quests if q in ids]
            if qid and progress:
                prog_all[str(qid)] = progress
        for qid, progress in read_helper(self.gd, data.get("helper") or [], pinned):
            put([qid])
            if progress:
                prog_all[str(qid)] = progress
        if quests != self.cfg.quests:
            self.cfg.quests = quests
            changed = True
        if pinned != (self.cfg.quest_pinned or {}):
            self.cfg.quest_pinned = pinned
            changed = True
        if prog_all != (self.cfg.quest_progress or {}):
            self.cfg.quest_progress = prog_all
            changed = True
        if changed:
            self.cfg.save()
            self.render()

    def _add(self, text: str) -> None:
        if not self.gd:
            return
        name = text.split(" · ")[0].strip().lower()
        hit = next((q for q in self.gd.quests.values() if q["name"].lower() == name), None)
        if hit and hit["id"] not in self.cfg.quests:
            self.cfg.quests.append(hit["id"])
            self.cfg.save()
        QTimer.singleShot(0, self.search.clear)
        self.render()

    def _judge(self, mob: dict):
        """Can you take this monster? From the Stat/Skill windows read in the Hunt tab."""
        from ..myfight import verdict
        try:
            return verdict(self.gd, self.cfg.combat or {}, mob, self.cfg.level or None)
        except Exception:
            return None

    def _toggle_plan(self) -> None:
        self.cfg.quest_plan_open = not self.cfg.quest_plan_open
        self.cfg.save()
        self.render()

    def _open(self, qid: int) -> None:
        self._focus = qid
        if qid not in (self.cfg.quest_open or []):
            self.cfg.quest_open = [*(self.cfg.quest_open or []), qid]
            self.cfg.save()
        self.render()

    def _close(self, qid: int) -> None:
        self.cfg.quest_open = [q for q in (self.cfg.quest_open or []) if q != qid]
        self.cfg.save()
        self.render()

    def _remove(self, qid: int) -> None:
        self.cfg.quests = [q for q in self.cfg.quests if q != qid]
        self.cfg.save()
        self.render()

    def _level(self, lv: int) -> None:
        self.cfg.level = lv
        self.cfg.save()
        self.render()

    def _clear_all(self) -> None:
        self.cfg.quests = []
        self.cfg.save()
        self.render()

    def render(self) -> None:
        self._pending.start()     # coalesce bursts (typing the level, icons arriving)

    def _render_now(self) -> None:
        _clear(self.list)
        if not self.gd or not self.gd.ok:
            self.list.addWidget(QLabel(tr("Loading game data…"), objectName="muted"))
            self.list.addStretch(1)
            return
        if not self.cfg.quests:
            self.list.addWidget(QLabel(tr(
                "Add the quests you have. Each one becomes a step-by-step guide: the map, where the NPC "
                "stands, where the monsters spawn, hidden portals and the way there."), wordWrap=True,
                objectName="muted"))
            self.list.addStretch(1)
            return
        level = self.cfg.level or None
        plan = plan_quests(self.gd, self.cfg.quests, level)
        if len(plan.cards) > 1 and (plan.tips or plan.stops):
            box = QFrame(objectName="panel")
            b = QVBoxLayout(box)
            b.setContentsMargins(12, 10, 12, 12)
            hd = QHBoxLayout()
            hd.addWidget(QLabel(tr("Your plan"), objectName="title"), 1)
            tog = QPushButton(tr("▾ Minimize") if self.cfg.quest_plan_open else tr("▸ Show"), objectName="flat")
            tog.clicked.connect(self._toggle_plan)
            hd.addWidget(tog)
            b.addLayout(hd)
            if not self.cfg.quest_plan_open:
                plan.stops, plan.tips = [], []
            if plan.stops:
                b.addWidget(QLabel(tr("ONE TRIP, IN THIS ORDER"), objectName="cap"))
                for i, (mp, todo) in enumerate(plan.stops, 1):
                    b.addWidget(QLabel(f"<b>{i}. {mp}</b><br><span style='color:{T.MUTED}'>"
                                       + "<br>".join(todo) + "</span>", wordWrap=True))
            for t in plan.tips:
                lab = QLabel(tr("Tip: {v}", v=t), wordWrap=True)
                lab.setStyleSheet("font-weight:700;")
                b.addWidget(lab)
            self.list.addWidget(box)
        # the quests as a grid of small tiles; an opened one spans the full width
        # right where it sits, with a Minimize button to fold it back
        opened = set(self.cfg.quest_open or [])
        grid = QGridLayout()
        grid.setSpacing(8)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        r = col = 0
        for qid in self.cfg.quests:
            if qid not in self.gd.quests:
                continue
            prog = (self.cfg.quest_progress or {}).get(str(qid))
            if qid in opened:
                if col:
                    r, col = r + 1, 0
                qv = QuestView(self.gd, qid, level, self._remove, prog, on_close=self._close, judge=self._judge)
                grid.addWidget(qv, r, 0, 1, 2)
                if qid == getattr(self, "_focus", None):
                    self._focus = None
                    QTimer.singleShot(60, lambda w=qv: self.area.verticalScrollBar().setValue(max(0, w.y() - 6)))
                r += 1
                continue
            grid.addWidget(QuestTile(self.gd, qid, level, prog, self._open), r, col)
            col += 1
            if col == 2:
                r, col = r + 1, 0
        self.list.addLayout(grid)
        self.list.addStretch(1)
