"""Hunt tab: pick a monster, see everything it drops by category, open an
item for its drop stats, and start a Grind for it: a kill counter with a
progress bar from 0% to the expected number of kills."""
from __future__ import annotations

import time

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QStandardItem, QStandardItemModel
from PySide6.QtWidgets import (QCheckBox, QComboBox, QCompleter, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QProgressBar,
                               QPushButton, QScrollArea, QVBoxLayout, QWidget)

from ..config import Config
from ..drops import CREDIT as DROPS_CREDIT
from ..drops import GROUP_ORDER, Drop, DropData
from ..gamedata import MEOWDB_MOB, GameData
from ..i18n import tr
from ..combat import ELEMENTS, Attack, against
from ..planner import drop_odds, kills_for_chance, kills_to_level, parse_rate
from . import theme as T
from .widgets import AsyncIcon, Clickable, Stepper, chip, icon, panel, pixmap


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


def sender_is_combo(tab) -> bool:
    """True when the skill list itself changed (not the level box)."""
    return tab.sender() is tab.d_skill


def _pct(p: float) -> str:
    return f"{p * 100:.2f}%" if p < 0.1 else f"{p * 100:.1f}%"


class HuntTab(QScrollArea):
    def __init__(self, cfg: Config, worker) -> None:
        super().__init__()
        self.cfg, self.worker = cfg, worker
        self.gd: GameData | None = None
        self.dd: DropData | None = None
        self.icons: dict[int, str] = {}
        self.mob: dict | None = None
        self.drops: list[Drop] = []
        self.sel: Drop | None = None
        self._last_target_kills = 0
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        body = QWidget()
        self.setWidget(body)
        v = QVBoxLayout(body)
        v.setContentsMargins(10, 10, 10, 10)
        v.setSpacing(10)

        self.search = QLineEdit(placeholderText=tr("Type a monster name (e.g. Horny Mushroom)"))
        self.model = QStandardItemModel(self)
        comp = QCompleter(self.model, self)
        comp.setCaseSensitivity(Qt.CaseInsensitive)
        comp.setFilterMode(Qt.MatchContains)
        comp.setMaxVisibleItems(10)
        comp.activated.connect(self._pick)
        self.search.setCompleter(comp)
        self.search.returnPressed.connect(lambda: self._pick(self.search.text()))
        v.addWidget(self.search)

        # monster card
        card = panel()
        g = QGridLayout(card)
        g.setContentsMargins(12, 10, 12, 12)
        self.pic = QLabel(alignment=Qt.AlignCenter)
        self.pic.setFixedSize(72, 72)
        self.name = QLabel(tr("Pick a monster"), objectName="title")
        self.info = QLabel("", objectName="muted", wordWrap=True)
        self.maps = QLabel("", wordWrap=True, textFormat=Qt.PlainText)
        g.addWidget(self.pic, 0, 0, 3, 1)
        g.addWidget(self.name, 0, 1)
        g.addWidget(self.info, 1, 1)
        g.addWidget(self.maps, 2, 1)
        self.grind_btn = QPushButton(tr("▶  Start grinding this monster"))
        self.grind_btn.clicked.connect(self._start_mob_grind)
        self.grind_btn.hide()
        g.addWidget(self.grind_btn, 3, 0, 1, 2)
        v.addWidget(card)

        lvl = panel()
        lg = QHBoxLayout(lvl)
        lg.setContentsMargins(10, 8, 10, 10)
        f1, self.kills_left, self.kills_left_sub = chip(tr("Kills to level"))
        f2, self.per_kill, self.per_kill_sub = chip(tr("EXP per kill"))
        f3, self.time_left, self.time_left_sub = chip(tr("At your pace"))
        for f in (f1, f2, f3):
            lg.addWidget(f)
        v.addWidget(lvl)

        # the monster against you: its HP, what it hits you for, your accuracy, elements
        vs = panel()
        vg = QGridLayout(vs)
        vg.setContentsMargins(10, 8, 10, 10)
        vg.setSpacing(6)
        f1, self.v_hp, self.v_hp_sub = chip(tr("Monster HP"))
        f2, self.v_dmg, self.v_dmg_sub = chip(tr("Hits you for"))
        f3, self.v_acc, self.v_acc_sub = chip(tr("Your hit chance"))
        f4, self.v_elem, self.v_elem_sub = chip(tr("Element"))
        for i, f in enumerate((f1, f2, f3, f4)):
            vg.addWidget(f, i // 2, i % 2)
        for lab in (self.v_hp_sub, self.v_dmg_sub, self.v_acc_sub, self.v_elem_sub):
            lab.setWordWrap(True)
        v.addWidget(vs)

        # your damage against this monster
        self.dmg_box = panel()
        dv = QVBoxLayout(self.dmg_box)
        dv.setContentsMargins(12, 10, 12, 12)
        dv.setSpacing(8)
        head = QHBoxLayout()
        head.addWidget(QLabel(tr("Your hits"), objectName="big"))
        self.dmg_src = QLabel("", objectName="muted")
        head.addStretch(1)
        head.addWidget(self.dmg_src)
        dv.addLayout(head)
        self.d_stats = QLabel("", wordWrap=True, objectName="muted")
        dv.addWidget(self.d_stats)
        c = cfg.combat
        self.d_range_row = QWidget()
        r1 = QHBoxLayout(self.d_range_row)
        r1.setContentsMargins(0, 0, 0, 0)
        r1.setSpacing(6)
        r1.addWidget(QLabel(tr("Stat window range"), objectName="cap"))
        r1.addStretch(1)
        self.d_lo = Stepper(0, 99999, int(c.get("lo", 0)))
        self.d_hi = Stepper(0, 99999, int(c.get("hi", 0)))
        rng = QWidget()
        rng.setLayoutDirection(Qt.LeftToRight)          # min – max reads left to right in both languages
        rl = QHBoxLayout(rng)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(6)
        rl.addWidget(self.d_lo)
        rl.addWidget(QLabel("–"))
        rl.addWidget(self.d_hi)
        r1.addWidget(rng)
        dv.addWidget(self.d_range_row)
        r0 = QHBoxLayout()
        r0.setSpacing(6)
        r0.addWidget(QLabel(tr("Your skill"), objectName="cap"))
        self.d_skill = QComboBox()
        self.d_skill.addItem(tr("Best of your skills (auto)"), -1)
        self.d_skill.addItem(tr("(type the numbers yourself)"), 0)
        r0.addWidget(self.d_skill, 1)
        r0.addWidget(QLabel(tr("Lv."), objectName="cap"))
        self.d_slv = Stepper(1, 30, int(c.get("skill_lv", 1)))
        r0.addWidget(self.d_slv)
        dv.addLayout(r0)
        r2 = QHBoxLayout()
        r2.setSpacing(6)
        r2.addWidget(QLabel(tr("Skill %"), objectName="cap"))
        self.d_pct = Stepper(10, 2000, int(c.get("skill_pct", 100)))
        r2.addWidget(self.d_pct)
        r2.addStretch(1)
        r2.addWidget(QLabel(tr("Hits per cast"), objectName="cap"))
        self.d_lines = Stepper(1, 15, int(c.get("lines", 1)))
        r2.addWidget(self.d_lines)
        dv.addLayout(r2)
        r3 = QHBoxLayout()
        r3.setSpacing(6)
        r3.addWidget(QLabel(tr("Skill element"), objectName="cap"))
        self.d_elem = QComboBox()
        for e in ELEMENTS:
            self.d_elem.addItem(tr(e) if e else tr("None"), e)
        self.d_elem.setCurrentIndex(max(0, ELEMENTS.index(c.get("element", "")) if c.get("element", "") in ELEMENTS else 0))
        r3.addWidget(self.d_elem)
        r3.addStretch(1)
        self.d_magic = QCheckBox(tr("Magic attack"))
        self.d_magic.setChecked(bool(c.get("magic", True)))
        r3.addWidget(self.d_magic)
        dv.addLayout(r3)
        res = QHBoxLayout()
        f1, self.d_hit, self.d_hit_sub = chip(tr("Per hit"))
        f2, self.d_kill, self.d_kill_sub = chip(tr("Hits to kill"))
        f3, self.d_one, self.d_one_sub = chip(tr("One-cast kill"))
        for f in (f1, f2, f3):
            res.addWidget(f)
        dv.addLayout(res)
        note = QLabel(tr("Estimate: damage formula from MeowDB's Classic guide, monster DEF and elements from the game data."),
                      wordWrap=True, objectName="muted")
        note.setStyleSheet("font-size:10px;")
        dv.addWidget(note)
        for w in (self.d_lo, self.d_hi, self.d_pct, self.d_lines):
            w.valueChanged.connect(self._combat_changed)
        self.d_elem.currentIndexChanged.connect(self._combat_changed)
        self.d_magic.toggled.connect(self._combat_changed)
        self.d_skill.currentIndexChanged.connect(self._skill_changed)
        self.d_slv.valueChanged.connect(self._skill_changed)
        v.addWidget(self.dmg_box)
        self._hits = None

        # grind (shown while one is running)
        self.grind_box = QFrame(objectName="grind")
        self.grind_l = QVBoxLayout(self.grind_box)
        self.grind_l.setContentsMargins(12, 10, 12, 12)
        self.grind_l.setSpacing(6)
        v.addWidget(self.grind_box)

        # item detail (shown after clicking a drop)
        self.detail = panel()
        self.detail_l = QVBoxLayout(self.detail)
        self.detail_l.setContentsMargins(12, 10, 12, 12)
        self.detail_l.setSpacing(6)
        v.addWidget(self.detail)

        # drop list
        self.drops_box = panel()
        self.drops_l = QVBoxLayout(self.drops_box)
        self.drops_l.setContentsMargins(12, 10, 12, 12)
        self.drops_l.setSpacing(6)
        v.addWidget(self.drops_box)
        v.addStretch(1)
        self.detail.hide()
        self._render_grind()
        self._render_drops()

    # ---------------------------------------------------------------- data
    def set_data(self, gd: GameData) -> None:
        self.gd = gd
        self.dd = DropData(gd)
        self.worker.drop_matcher = lambda text: self.dd.match(self.mob, text) if self.dd else None
        self.worker.map_monsters = lambda name: [(int(m.get("exp") or 0), m["id"], m["name"])
                                                 for m in gd.monsters_on_map(name)]
        if hasattr(self.worker, "_load_map_monsters"):
            self.worker._load_map_monsters()
        self.model.clear()
        for m in sorted(gd.mobs.values(), key=lambda m: (m.get("level", 0), m["name"])):
            label = gd.mob_label(m) + (f"  ·  {tr('drops')}" if self.dd.has(m) else "")
            it = QStandardItem(label)
            it.setData(m["id"], Qt.UserRole)
            if m["id"] in self.icons:
                it.setIcon(icon(self.icons[m["id"]]))
            self.model.appendRow(it)
        self._fill_skills()
        mob_id = self.cfg.grind.get("mob_id") or self.cfg.hunt_mob_id
        if mob_id in gd.mobs:
            self._show(gd.mobs[mob_id])

    def set_icon(self, mob_id: int, path: str) -> None:
        self.icons[mob_id] = path
        for r in range(self.model.rowCount()):
            it = self.model.item(r)
            if it.data(Qt.UserRole) == mob_id:
                it.setIcon(icon(path))
        if self.mob and self.mob["id"] == mob_id:
            self.pic.setPixmap(pixmap(path, 64))

    def _pick(self, label: str) -> None:
        if not self.gd:
            return
        m = self.gd.mob_by_label(label.split("  ·  ")[0])
        if m:
            if m["id"] != self.cfg.hunt_mob_id:
                self.cfg.hunt_mob_id = m["id"]
                self.cfg.save()
            self._show(m)
            QTimer.singleShot(0, self.search.clear)

    def _show(self, m: dict) -> None:
        self.mob = m
        self.sel = None
        self.detail.hide()
        self.name.setText(self.gd.mob_label(m))
        boss = tr(" · BOSS") if m.get("is_boss") else ""
        self.info.setText(tr("Lv.{lv} · HP {hp} · EXP {exp}{boss}", lv=m.get('level', '?'), hp=f"{m.get('hp', 0):,}",
                             exp=f"{m.get('exp', 0):,}", boss=boss))
        sp = self.gd.spawns(m)[:3]
        # one map per line: a wrapped mix of Hebrew and English map names
        # reorders badly, and three short lines read faster anyway
        self.maps.setText("\n".join([tr("Best maps:")] + [tr("• {v}", v=f"{s.map_name} ({s.count})") for s in sp])
                          if sp else tr("No fixed spawn (summoned or event)"))
        if m["id"] in self.icons:
            self.pic.setPixmap(pixmap(self.icons[m["id"]], 64))
        s = self.worker.session
        s.target_exp = int(m.get("exp", 0))
        s.target_mob_id = m["id"]
        self._sync_grind_btn()
        if (self.cfg.combat.get("skill_id", -1)) == -1:
            self._skill_changed()             # the best skill depends on the monster
        else:
            self._render_damage()
        self._load_drops()

    # ---------------------------------------------------------------- damage
    def _attack(self, skill: dict | None = None, skill_lv: int | None = None) -> Attack:
        """Your attack from what the game windows showed (Stat window: MAGIC,
        INT, ATTACK, crits; Skill window: levels) plus the chosen skill."""
        from ..gamedata import skill_element, skill_level
        c = self.cfg.combat
        ch = c.get("char") or {}
        lvl = int(getattr(self, "_status", {}).get("level") or ch.get("level") or self.cfg.level or 1)
        lo, hi = int(c.get("lo", 0)), int(c.get("hi", 0))
        if c.get("source") != "typed" and ch.get("attack_hi"):
            lo, hi = int(ch["attack_lo"]), int(ch["attack_hi"])
        a = Attack(lo=lo, hi=hi, skill_pct=int(c.get("skill_pct", 100)), lines=int(c.get("lines", 1)),
                   element=c.get("element", ""), magic=bool(c.get("magic", True)), level=lvl,
                   magic_total=int(ch.get("magic") or 0), int_total=int(ch.get("int") or 0),
                   crit_rate=int(ch.get("crit_rate") or 5),
                   crit_dmg=max(0, int(ch["crit_dmg"]) - 100) if int(ch.get("crit_dmg") or 0) >= 100 else 20)
        if skill is not None:
            lv = skill_level(skill, skill_lv or 1)
            a.skill_pct = int(lv.get("damage") or lv.get("mad") or 100)
            a.lines = int(lv.get("attackCount") or 1)
            a.element = skill_element(skill["name"])
            a.magic = bool(lv.get("mad")) or a.magic
        m = c.get("mastery")
        if m:
            a.mastery = (int(m) * 5 + 10) / 100      # skill data's mastery step -> %
        return a

    def _known_skills(self) -> list[tuple[dict, int]]:
        """Your attack skills with the levels the Skill window showed."""
        from rapidfuzz import fuzz, process

        from ..gamedata import attack_skills
        seen = (self.cfg.combat.get("skills") or {})
        if not (self.gd and seen):
            return []
        cands = attack_skills(self.gd)
        names = [k["name"] for k in cands]
        out = []
        for name, lv in seen.items():
            if not lv:
                continue
            hit = process.extractOne(name, names, scorer=fuzz.ratio, score_cutoff=85)
            if hit:
                out.append((cands[hit[2]], int(lv)))
        return out

    def _best_skill(self) -> tuple[dict, int] | None:
        if not self.mob:
            return None
        best, score = None, 0.0
        for k, lv in self._known_skills():
            r = against(self._attack(k, lv), self.mob, trials=200)
            if r and r.hi:
                dmg = r.avg * max(1, self._attack(k, lv).lines)
                if dmg > score:
                    best, score = (k, lv), dmg
        return best

    def _combat_changed(self, *_):
        c = self.cfg.combat
        lo, hi = self.d_lo.value(), self.d_hi.value()
        if self.sender() in (self.d_lo, self.d_hi) and (lo, hi) != (c.get("lo"), c.get("hi")):
            c["source"] = "typed"
        c.update(lo=lo, hi=hi, skill_pct=self.d_pct.value(), lines=self.d_lines.value(),
                 element=self.d_elem.currentData() or "", magic=self.d_magic.isChecked())
        self.cfg.save()
        self._render_damage()

    def _fill_skills(self) -> None:
        from ..gamedata import attack_skills
        self.d_skill.blockSignals(True)
        while self.d_skill.count() > 2:
            self.d_skill.removeItem(2)
        for k in attack_skills(self.gd):
            self.d_skill.addItem(k["name"], k["id"])
            self.d_skill.setItemData(self.d_skill.count() - 1, k.get("class_name", ""), Qt.ToolTipRole)
        i = self.d_skill.findData(self.cfg.combat.get("skill_id", -1))
        self.d_skill.setCurrentIndex(max(0, i))
        self.d_skill.blockSignals(False)
        self._skill_changed()

    def _skill_changed(self, *_):
        """Picking your skill and its level fills in its damage %, hits per
        cast and element from the game data."""
        from ..gamedata import skill_element, skill_level
        sid = self.d_skill.currentData()
        sid = -1 if sid is None else sid
        c = self.cfg.combat
        k = None
        if sid == -1:                        # auto: your strongest skill on this monster
            best = self._best_skill()
            if best:
                k = best[0]
                self.d_slv.blockSignals(True)
                self.d_slv.setValue(best[1])
                self.d_slv.blockSignals(False)
        elif self.gd and sid:
            k = self.gd.skills.get(sid)
            known = dict((kk["id"], lv) for kk, lv in self._known_skills())
            if k and k["id"] in known and sender_is_combo(self):
                self.d_slv.blockSignals(True)
                self.d_slv.setValue(known[k["id"]])
                self.d_slv.blockSignals(False)
        c["skill_id"], c["skill_lv"] = sid, self.d_slv.value()
        c["auto_skill"] = k["name"] if (sid == -1 and k) else ""
        c["mastery"] = 0
        if k:
            c["mastery"] = int(skill_level(k, self.d_slv.value()).get("mastery") or 0)
            self.d_slv.blockSignals(True)
            self.d_slv._max = int(k.get("max_level") or 30)
            self.d_slv.setValue(min(self.d_slv.value(), self.d_slv._max))
            self.d_slv.blockSignals(False)
            lv = skill_level(k, self.d_slv.value())
            el = skill_element(k["name"])
            magic = bool(lv.get("mad")) or any(w in (k.get("class_name") or "") for w in
                                                ("Magician", "Wizard", "Cleric", "Mage", "Priest", "Bishop"))
            for w, val in ((self.d_pct, int(lv.get("damage") or lv.get("mad") or 100)),
                           (self.d_lines, int(lv.get("attackCount") or 1))):
                w.blockSignals(True)
                w.setValue(val)
                w.blockSignals(False)
            self.d_elem.blockSignals(True)
            self.d_elem.setCurrentIndex(max(0, self.d_elem.findData(el)))
            self.d_elem.blockSignals(False)
            self.d_magic.blockSignals(True)
            self.d_magic.setChecked(magic)
            self.d_magic.blockSignals(False)
        self._combat_changed()

    def apply_character(self, char: dict | None, skills: dict | None) -> None:
        """The Stat / Skill windows were read from the screen."""
        c = self.cfg.combat
        changed = False
        if char:
            # a half-read window (DETAIL panel closed) gives zeros: keep what we knew
            old = c.get("char") or {}
            merged = {**old, **{k: v for k, v in char.items() if v not in (0, "", None)}}
            if merged.get("level") and old.get("level") and merged["level"] != old["level"]:
                merged = {**merged, **char}           # a new level: take this read as it is
            merged["at"] = char.get("at", old.get("at", ""))
            if merged != old:
                c["char"] = merged
                c["source"] = "screen"
                changed = True
        if skills and self.gd:
            # only real skill names (OCR also reads tooltip text and half words)
            from rapidfuzz import fuzz, process
            names = [k["name"] for k in self.gd.skills.values()]
            exact = set(names)
            clean = {n: int(lv) for n, lv in skills.items() if n in exact}    # names read whole win
            for name, lv in skills.items():
                if name in exact or len(name) < 4:
                    continue
                hit = process.extractOne(name, names, scorer=fuzz.ratio, score_cutoff=88)
                if hit and hit[0] not in clean:
                    clean[hit[0]] = int(lv)
            known = {k: v for k, v in (c.get("skills") or {}).items() if k in names}
            if clean and {**known, **clean} != c.get("skills"):
                c["skills"] = {**known, **clean}
                changed = True
        if changed:
            self.cfg.save()
            self._skill_changed()

    def _render_versus(self) -> None:
        """HP, touch damage to you, your chance to hit and its elements."""
        from ..combat import acc_for_sure_hit, element_notes, hit_chance, magic_damage_taken, touch_damage
        from ..gamedata import skill_element
        m = self.mob
        if not m:
            return
        ch = self.cfg.combat.get("char") or {}
        lvl = int(getattr(self, "_status", {}).get("level") or ch.get("level") or self.cfg.level or 1)
        st = m.get("stats") or {}
        self.v_hp.setText(f"{int(m.get('hp', 0)):,}")
        self.v_hp_sub.setText(tr("Lv.{lv} · DEF {p} / MDEF {d}", lv=m.get("level", "?"),
                                 p=int(st.get("PDDamage") or 0), d=int(st.get("MDDamage") or 0)))
        # what it does to you
        if ch.get("weapon_def") or ch.get("hp_max"):
            lo, hi = touch_damage(m, int(ch.get("weapon_def") or 0), lvl)
            self.v_dmg.setText(f"{lo:,}–{hi:,}" if hi else "0")
            bits = []
            hp = int(ch.get("hp_max") or 0)
            if hp and hi:
                bits.append(tr("{p}% of your HP · {n} hits to down you", p=f"{hi * 100 / hp:.0f}", n=-(-hp // hi)))
            mlo, mhi = magic_damage_taken(m, int(ch.get("magic_def") or 0), lvl)
            if mhi:
                bits.append(tr("magic attack {a}–{b}", a=f"{mlo:,}", b=f"{mhi:,}"))
            self.v_dmg_sub.setText(" · ".join(bits) or tr("touch damage, after your DEF"))
        else:
            atk = int(st.get("PADamage") or 0)
            self.v_dmg.setText(f"~{int(atk * 1.2):,}–{int(atk * 1.4):,}" if atk else "0")
            self.v_dmg_sub.setText(tr("before your DEF: open your Stat window (S)"))
        # your accuracy
        acc = int(ch.get("accuracy") or 0)
        need = acc_for_sure_hit(m, lvl)
        need_s = f"{need:,}" if need is not None else "999+"
        if acc:
            p = hit_chance(acc, m, lvl)
            self.v_acc.setText(f"{p * 100:.0f}%")
            self.v_acc_sub.setText(tr("ACC {a} · {n} for 100%", a=acc, n=need_s))
            self.v_acc.setStyleSheet("" if p >= 1 else "color:#e9b949;" if p >= 0.8 else "color:#ef6461;")
        else:
            self.v_acc.setText("–")
            self.v_acc.setStyleSheet("")
            self.v_acc_sub.setText(tr("{n} ACC for 100%", n=need_s))
        # elements, against the elements of the skills you have
        notes = element_notes(m)
        mine = {}
        for k, _lv in self._known_skills():
            el = skill_element(k["name"])
            if el:
                mine.setdefault(el, k["name"])
        weak = [el for el, x in notes if x > 1]
        if not notes:
            self.v_elem.setText(tr("Neutral"))
            self.v_elem_sub.setText(tr("no element weakness"))
            self.v_elem.setStyleSheet("")
            return
        self.v_elem.setText(" / ".join(tr("Weak: {e}", e=tr(e)) if x > 1 else tr("Immune: {e}", e=tr(e)) if x == 0
                                       else tr("Resists: {e}", e=tr(e)) for e, x in notes))
        good = [mine[e] for e in weak if e in mine]
        bad = [mine[e] for e, x in notes if x < 1 and e in mine]
        if good:
            self.v_elem_sub.setText(tr("weak to your {s} (×1.25)", s=", ".join(good)))
            self.v_elem.setStyleSheet("color:#5ed29c;")
        elif bad:
            self.v_elem_sub.setText(tr("resists your {s}", s=", ".join(bad)))
            self.v_elem.setStyleSheet("color:#ef6461;")
        else:
            self.v_elem_sub.setText(tr("none of your skills use it") if mine or ch else "")
            self.v_elem.setStyleSheet("")

    def _render_damage(self) -> None:
        self._render_versus()
        c = self.cfg.combat
        ch = c.get("char") or {}
        src = c.get("source")
        self.dmg_src.setText(tr("from your Stat window {t}", t=ch.get("at", "")) if ch and src != "typed"
                             else tr("typed by you") if src == "typed" else "")
        if ch:
            bits = [tr("INT {v}", v=ch.get("int", 0)), tr("MAGIC {v}", v=ch.get("magic", 0)),
                    tr("ATTACK {a}–{b}", a=ch.get("attack_lo", 0), b=ch.get("attack_hi", 0)),
                    tr("crit {r}% / {d}%", r=ch.get("crit_rate", 0), d=ch.get("crit_dmg", 0))]
            if c.get("auto_skill"):
                bits.append(tr("best skill here: {s} Lv.{l}", s=c["auto_skill"], l=c.get("skill_lv", 1)))
            self.d_stats.setText(" · ".join(bits))
        else:
            self.d_stats.setText(tr("Open your Stat (S) and Skill (K) windows in the game once: the numbers fill in by themselves."))
        self.d_range_row.setVisible(not (c.get("magic", True) and ch.get("magic")))
        r = against(self._attack(), self.mob) if self.mob else None
        self._hits = r
        if not r:
            for lab in (self.d_hit, self.d_kill, self.d_one):
                lab.setText("–")
            self.d_hit_sub.setText(tr("enter your damage range"))
            self.d_kill_sub.setText("")
            self.d_one_sub.setText("")
            return
        if r.hi == 0:
            self.d_hit.setText("0")
            self.d_hit_sub.setText(tr("immune to this element"))
            self.d_kill.setText("∞")
            self.d_kill_sub.setText("")
            self.d_one.setText("0%")
            self.d_one_sub.setText("")
            return
        self.d_hit.setText(f"{r.lo:,}–{r.hi:,}")
        bits = [tr("DEF {d}", d=r.defense)]
        if r.element_mult != 1:
            bits.append(tr("element ×{m}", m=f"{r.element_mult:g}"))
        if r.level_scale < 1:
            bits.append(tr("level gap ×{m}", m=f"{r.level_scale:.2f}"))
        self.d_hit_sub.setText(" · ".join(bits))
        self.d_kill.setText(f"{r.hits_typical:,}")
        self.d_kill_sub.setText(tr("best {b} · worst {w}", b=r.hits_best, w=r.hits_worst))
        lines = max(1, int(self.cfg.combat.get("lines", 1)))
        if lines > 1:
            self.d_one.setText(f"{r.one_shot * 100:.0f}%")
            self.d_one_sub.setText(tr("{n} casts usually", n=r.casts_typical))
        else:
            self.d_one.setText(f"{r.one_shot * 100:.0f}%")
            self.d_one_sub.setText(tr("chance per cast"))

    def _grinding(self) -> bool:
        g = self.cfg.grind
        return bool(g.get("item") or g.get("monster"))

    def _sync_grind_btn(self) -> None:
        self.grind_btn.setVisible(bool(self.mob) and not self._grinding())

    def _mine(self) -> tuple[dict[str, int], int]:
        db = getattr(self.worker, "db", None)
        return db.mine(self.mob["id"]) if db and self.mob else ({}, 0)

    def _load_drops(self) -> None:
        if not (self.dd and self.mob):
            return
        mine, kills = self._mine()
        self.drops = self.dd.drops_for(self.mob, mine, kills)
        self._render_drops()

    # ---------------------------------------------------------------- drop list
    def _render_drops(self) -> None:
        _clear(self.drops_l)
        head = QHBoxLayout()
        head.addWidget(QLabel(tr("Drops"), objectName="title"))
        head.addStretch(1)
        if self.mob:
            b = QPushButton("MeowDB", objectName="flat")
            b.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(MEOWDB_MOB.format(id=self.mob["id"]))))
            head.addWidget(b)
        self.drops_l.addLayout(head)
        if not self.mob:
            self.drops_l.addWidget(QLabel(tr("Pick a monster to see what it drops."), objectName="muted"))
            return
        if not self.drops:
            self.drops_l.addWidget(QLabel(tr(
                "No drop table for this monster yet. Hunt it with the tool open: every drop you pick up "
                "is recorded here with your own rate."), wordWrap=True, objectName="muted"))
        groups: dict[str, list[Drop]] = {}
        for d in self.drops:
            groups.setdefault(d.group, []).append(d)
        for gname in GROUP_ORDER:
            items = groups.get(gname)
            if not items:
                continue
            self.drops_l.addWidget(QLabel(f"{tr(gname).upper()} · {len(items)}", objectName="cap"))
            grid = QGridLayout()
            grid.setSpacing(6)
            for i, d in enumerate(items):
                grid.addWidget(self._tile(d), i // 2, i % 2)
            self.drops_l.addLayout(grid)
        credit = QLabel(tr(DROPS_CREDIT), objectName="muted", wordWrap=True)
        credit.setStyleSheet("font-size:10px;")
        self.drops_l.addWidget(credit)

    def _tile(self, d: Drop) -> QWidget:
        on = self.sel is not None and self.sel.name == d.name
        t = Clickable("tile_on" if on else "tile")
        t.setToolTip(tr("{name}: click for drop stats", name=d.name))
        h = QHBoxLayout(t)
        h.setContentsMargins(6, 5, 8, 5)
        h.setSpacing(6)
        h.addWidget(AsyncIcon(d.icon_url, 30) if d.icon_url else QLabel("💰" if d.group == "Mesos" else ""))
        col = QVBoxLayout()
        col.setSpacing(1)
        nm = QLabel(d.name, wordWrap=True)
        nm.setStyleSheet("font-weight:800;")
        col.addWidget(nm)
        if d.rate:
            rate = QLabel(tr("1 in {n} · {p}", n=f"{d.one_in:,}", p=_pct(d.rate)) if d.one_in and d.one_in > 1
                          else _pct(d.rate),
                          objectName="rate")
        elif d.source == "meowdb":
            rate = QLabel(tr("seen dropping by {n} players", n=f"{d.extra.get('votes', 0):g}"), objectName="rate")
        else:
            rate = QLabel(tr("rate unknown"), objectName="rate")
        row = QHBoxLayout()
        row.setSpacing(4)
        row.addWidget(rate)
        if d.extra.get("rate_src") == "osmlib":
            ref = QLabel(tr("ref."), objectName="rate")
            ref.setToolTip(tr("OSMLib reference rate (old MapleSEA drop tables): Classic World may differ"))
            ref.setStyleSheet(f"color:{T.MUTED};")
            row.addWidget(ref)
        if d.mine_drops:
            you = QLabel(tr("you: {n}", n=d.mine_drops), objectName="rate")
            you.setStyleSheet(f"color:{T.UP};")
            row.addWidget(you)
        row.addStretch(1)
        col.addLayout(row)
        h.addLayout(col, 1)
        t.clicked.connect(lambda: self._select(d))
        return t

    # ---------------------------------------------------------------- item detail
    def _select(self, d: Drop) -> None:
        self.sel = d
        self._render_drops()
        _clear(self.detail_l)
        top = QHBoxLayout()
        top.addWidget(AsyncIcon(d.icon_url, 48) if d.icon_url else QLabel())
        col = QVBoxLayout()
        col.setSpacing(0)
        col.addWidget(QLabel(d.name, objectName="title", wordWrap=True))
        extra = " · ".join(x for x in (tr(d.group), d.sub, tr("req. Lv.{n}", n=d.req_level) if d.req_level else "") if x)
        col.addWidget(QLabel(extra, objectName="muted"))
        top.addLayout(col, 1)
        close = QPushButton("✕", objectName="flat")
        close.setFixedWidth(34)
        close.clicked.connect(self._close_detail)
        top.addWidget(close, 0, Qt.AlignTop)
        self.detail_l.addLayout(top)

        manual = self.cfg.grind.get("rates", {}).get(d.name) if isinstance(self.cfg.grind.get("rates"), dict) else None
        ref = d.extra.get("rate_src") == "osmlib"
        p = (parse_rate(manual) if manual else None) or d.rate if ref else d.rate or (parse_rate(manual) if manual else None)
        g = QGridLayout()
        g.setSpacing(6)
        if p:
            cells = [(tr("Drop rate"), _pct(p), tr("per kill")),
                     (tr("1 in"), f"{round(1 / p):,}", tr("kills on average")),
                     (tr("50% chance"), f"{kills_for_chance(p, .5):,}", tr("kills")),
                     (tr("90% chance"), f"{kills_for_chance(p, .9):,}", tr("kills")),
                     (tr("99% chance"), f"{kills_for_chance(p, .99):,}", tr("kills"))]
            if d.qty:
                cells.append((tr("Amount"), f"{d.qty[0]}–{d.qty[1]}", tr("per drop")))
            for i, (cap, val, sub) in enumerate(cells):
                f, lv, ls = chip(cap)
                lv.setText(val)
                ls.setText(sub)
                ls.setStyleSheet(f"color:{T.MUTED};")
                g.addWidget(f, i // 3, i % 3)
            self.detail_l.addLayout(g)
            if ref:
                votes = d.extra.get("votes")
                note = tr("Rate from OSMLib's reference tables (old MapleSEA, shown on MeowDB). Classic World may "
                          "differ{seen}. Know a better number? Type it:",
                          seen=tr(": {n} players saw it drop in Classic", n=f"{votes:g}") if votes else "")
                lab = QLabel(note, wordWrap=True, objectName="muted")
                self.detail_l.addWidget(lab)
                rate_in = QLineEdit(manual or "", placeholderText=tr("e.g. 1/500 or 0.2%"))
                rate_in.editingFinished.connect(lambda: self._set_manual(d, rate_in.text()))
                self.detail_l.addWidget(rate_in)
        else:
            self.detail_l.addWidget(QLabel(tr("No drop rate on record. Type one if you know it (MeowDB lists many):"),
                                           wordWrap=True, objectName="muted"))
            rate_in = QLineEdit(manual or "", placeholderText=tr("e.g. 1/500 or 0.2%"))
            rate_in.editingFinished.connect(lambda: self._set_manual(d, rate_in.text()))
            self.detail_l.addWidget(rate_in)

        lines = []
        if d.kills:
            lo, hi = d.ci
            when = f", {d.observed}" if d.observed else ""
            lines.append(tr("<b>Where the rate comes from:</b> {d} in {k} kills{when}{build}. With that sample "
                            "the real rate is likely between {lo} and {hi}.",
                            d=tr("1 drop") if d.drops == 1 else tr("{n} drops", n=f"{d.drops:,}"), k=f"{d.kills:,}",
                            when=when, build=f" ({d.build})" if d.build else "", lo=_pct(lo), hi=_pct(hi)))
            if d.kills < 300 or d.drops < 5:
                lines.append(f"<span style='color:{T.DOWN}'>{tr('Small sample: take this rate as a rough guess.')}</span>")
        if d.mine_kills:
            mine = d.mine_drops / d.mine_kills if d.mine_kills else 0
            lines.append(tr("<b>Your record:</b> {d} in {k} kills{pct}",
                            d=tr("1 drop") if d.mine_drops == 1 else tr("{n} drops", n=d.mine_drops),
                            k=f"{d.mine_kills:,}", pct=f" ({_pct(mine)})" if d.mine_drops else ""))
        db = getattr(self.worker, "db", None)
        hist = db.grind_history(d.name) if db else []
        if hist:
            got = [k for k, ok, _ in hist if ok]
            lines.append(tr("<b>Your past grinds:</b> {v}", v=", ".join(
                tr("got it at {n}" if ok else "stopped at {n}", n=f"{k:,}") for k, ok, _ in hist[:5])
                + (tr(" · average {n} kills", n=f"{round(sum(got) / len(got)):,}") if got else "")))
        for t in lines:
            lab = QLabel(t, wordWrap=True)
            self.detail_l.addWidget(lab)

        row = QHBoxLayout()
        go = QPushButton(tr("▶  Start grind"))
        go.setMinimumHeight(36)
        go.clicked.connect(lambda: self._start_grind(d))
        row.addWidget(go, 1)
        if d.source:
            src = QPushButton(tr("Wiki page"), objectName="flat")
            src.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(d.source)))
            row.addWidget(src)
        self.detail_l.addLayout(row)
        self.detail.show()
        QTimer.singleShot(0, lambda: self.ensureWidgetVisible(self.detail, 0, 0))

    def _close_detail(self) -> None:
        self.sel = None
        self.detail.hide()
        self._render_drops()

    def _set_manual(self, d: Drop, text: str) -> None:
        rates = self.cfg.grind.setdefault("rates", {})
        rates[d.name] = text.strip()
        self.cfg.save()
        self._select(d)

    # ---------------------------------------------------------------- grind
    def _grind_rate(self) -> float | None:
        gr = self.cfg.grind
        return gr.get("rate") or parse_rate(gr.get("rates", {}).get(gr.get("item", ""), "") or "")

    def _start_grind(self, d: Drop) -> None:
        g = self.cfg.grind
        if g.get("item") and g.get("kills"):
            self._log_grind(got=False)
        manual = g.get("rates", {}).get(d.name)
        self.cfg.grind = {"mob_id": self.mob["id"], "item": d.name, "icon_url": d.icon_url,
                          "rate": d.rate or (parse_rate(manual) if manual else None),
                          "kills": 0, "started": time.time(), "rates": g.get("rates", {})}
        self.cfg.save()
        self._last_target_kills = self.worker.session.target_kills
        self._render_grind()
        self._sync_grind_btn()
        QTimer.singleShot(0, lambda: self.ensureWidgetVisible(self.grind_box, 0, 0))

    def _start_mob_grind(self) -> None:
        """Grind a monster without picking an item: time, kills, kills/hour,
        mesos, EXP and drops from the moment you press start."""
        if not self.mob:
            return
        g = self.cfg.grind
        if self._grinding() and g.get("kills"):
            self._log_grind(got=False)
        s = self.worker.session
        self.cfg.grind = {"mob_id": self.mob["id"], "item": "", "monster": True, "kills": 0,
                          "started": time.time(), "mesos0": s.mesos, "exp0": s.exp_gained,
                          "drops0": dict(s.drops), "rates": g.get("rates", {})}
        self.cfg.save()
        self._last_target_kills = s.target_kills
        self._render_grind()
        QTimer.singleShot(0, lambda: self.ensureWidgetVisible(self.grind_box, 0, 0))

    def _log_grind(self, got: bool) -> None:
        g = self.cfg.grind
        db = getattr(self.worker, "db", None)
        if db and (g.get("item") or g.get("monster")):
            db.grind_log(g.get("started", time.time()), g.get("mob_id", 0), g.get("item") or "",
                         g.get("kills", 0), got)

    def _stop_grind(self, got: bool = False) -> None:
        g = self.cfg.grind
        self._log_grind(got)
        if got:
            self._celebrate = (g.get("item"), g.get("kills", 0))
        self.cfg.grind = {"rates": g.get("rates", {})}
        self.cfg.save()
        self._render_grind()
        self._sync_grind_btn()
        if self.sel:
            self._load_drops()
            self._select(next((d for d in self.drops if d.name == self.sel.name), self.sel))

    def _bump(self, n: int) -> None:
        if self._grinding():
            self.cfg.grind["kills"] = max(0, self.cfg.grind.get("kills", 0) + n)
            self.cfg.save()
            self._update_grind()

    def _render_grind(self) -> None:
        _clear(self.grind_l)
        g = self.cfg.grind
        if g.get("monster"):
            self._render_mob_grind()
            return
        if not g.get("item"):
            cel = getattr(self, "_celebrate", None)
            if cel:
                lab = QLabel(tr("🎉 Got {item} after {n} kills!", item=cel[0], n=f"{cel[1]:,}"), objectName="title", wordWrap=True)
                self.grind_l.addWidget(lab)
                self.grind_box.show()
                self._celebrate = None
            else:
                self.grind_box.hide()
            return
        self.grind_box.show()
        top = QHBoxLayout()
        top.addWidget(AsyncIcon(g.get("icon_url", ""), 40) if g.get("icon_url") else QLabel())
        col = QVBoxLayout()
        col.setSpacing(0)
        col.addWidget(QLabel(tr("GRINDING"), objectName="cap"))
        col.addWidget(QLabel(g["item"], objectName="title", wordWrap=True))
        mob = (self.gd.mobs.get(g.get("mob_id")) or {}).get("name", "") if self.gd else ""
        if mob:
            col.addWidget(QLabel(tr("from {v}", v=mob), objectName="muted"))
        top.addLayout(col, 1)
        self.grind_l.addLayout(top)

        self.g_bar = QProgressBar(objectName="grindbar", maximum=1000, textVisible=True)
        self.grind_l.addWidget(self.g_bar)
        self.g_split = QLabel("", alignment=Qt.AlignCenter)
        self.g_split.setStyleSheet("font-weight:800;")
        self.grind_l.addWidget(self.g_split)
        row = QHBoxLayout()
        minus = QPushButton("−1", objectName="flat")
        minus.setFixedWidth(44)
        self.g_count = QLabel("0", objectName="huge", alignment=Qt.AlignCenter)
        plus = QPushButton("+1")
        plus.setFixedWidth(44)
        minus.clicked.connect(lambda: self._bump(-1))
        plus.clicked.connect(lambda: self._bump(1))
        row.addWidget(minus)
        row.addWidget(self.g_count, 1)
        row.addWidget(plus)
        self.grind_l.addLayout(row)
        self.g_odds = QLabel("", wordWrap=True)
        self.grind_l.addWidget(self.g_odds)
        btns = QHBoxLayout()
        got = QPushButton(tr("🎉 Got it!"))
        stop = QPushButton(tr("Stop"), objectName="flat")
        got.clicked.connect(lambda: self._stop_grind(True))
        stop.clicked.connect(lambda: self._stop_grind(False))
        btns.addWidget(got, 1)
        btns.addWidget(stop)
        self.grind_l.addLayout(btns)
        hint = QLabel(tr("Kills count by themselves from the EXP bar; it stops when the drop shows up in your pickups."),
                      wordWrap=True, objectName="muted")
        hint.setStyleSheet("font-size:10px;")
        self.grind_l.addWidget(hint)
        self._update_grind()

    def _render_mob_grind(self) -> None:
        g = self.cfg.grind
        self.grind_box.show()
        self._sync_grind_btn()
        top = QHBoxLayout()
        pic = QLabel()
        if g.get("mob_id") in self.icons:
            pic.setPixmap(pixmap(self.icons[g["mob_id"]], 40))
        top.addWidget(pic)
        col = QVBoxLayout()
        col.setSpacing(0)
        col.addWidget(QLabel(tr("GRINDING"), objectName="cap"))
        mob = (self.gd.mobs.get(g.get("mob_id")) or {}).get("name", "") if self.gd else ""
        col.addWidget(QLabel(mob, objectName="title", wordWrap=True))
        top.addLayout(col, 1)
        self.g_time = QLabel("0:00", objectName="big")
        top.addWidget(self.g_time)
        self.grind_l.addLayout(top)

        row = QHBoxLayout()
        minus = QPushButton("−1", objectName="flat")
        minus.setFixedWidth(44)
        self.g_count = QLabel("0", objectName="huge", alignment=Qt.AlignCenter)
        plus = QPushButton("+1")
        plus.setFixedWidth(44)
        minus.clicked.connect(lambda: self._bump(-1))
        plus.clicked.connect(lambda: self._bump(1))
        row.addWidget(minus)
        row.addWidget(self.g_count, 1)
        row.addWidget(plus)
        self.grind_l.addLayout(row)
        self.g_how = QLabel("", objectName="muted", alignment=Qt.AlignCenter, wordWrap=True)
        self.grind_l.addWidget(self.g_how)

        grid = QHBoxLayout()
        f1, self.g_kph, self.g_kph_sub = chip(tr("Kills / hour"))
        f2, self.g_meso, self.g_meso_sub = chip(tr("Mesos"))
        f3, self.g_exp, self.g_exp_sub = chip(tr("EXP"))
        for f in (f1, f2, f3):
            grid.addWidget(f)
        self.grind_l.addLayout(grid)
        self.g_drops = QLabel("", wordWrap=True)
        self.grind_l.addWidget(self.g_drops)
        stop = QPushButton(tr("■  Stop grinding"))
        stop.clicked.connect(lambda: self._stop_grind(False))
        self.grind_l.addWidget(stop)
        hint = QLabel(tr("Kills come from the EXP bar: each gain is split into this map's monsters by their EXP (60 = Fire Boar, 43 + 60 = one of each), so only your monster counts. In a party EXP is shared, so kills are estimated: fix them with −1 / +1."),
                      wordWrap=True, objectName="muted")
        hint.setStyleSheet("font-size:10px;")
        self.grind_l.addWidget(hint)
        self._update_grind()

    def _update_mob_grind(self) -> None:
        g = self.cfg.grind
        if not hasattr(self, "g_time"):
            return
        s = self.worker.session
        el = max(0.0, time.time() - g.get("started", time.time()))
        h, rem = divmod(int(el), 3600)
        self.g_time.setText(f"{h}:{rem // 60:02d}:{rem % 60:02d}" if h else f"{rem // 60}:{rem % 60:02d}")
        n = g.get("kills", 0)
        self.g_count.setText(f"{n:,}")
        if s.party_mode():
            self.g_how.setText(tr("Party: your kills are the white EXP lines"))
            self.g_how.setStyleSheet("color:#e9b949;")
        elif s.map_exps:
            self.g_how.setText(tr("Exact count: kills matched to this map's monsters"))
            self.g_how.setStyleSheet("")
        else:
            self.g_how.setText(tr("Map not recognized yet: kills estimated from EXP"))
            self.g_how.setStyleSheet("")
        kph = n / el * 3600 if el >= 30 else 0
        self.g_kph.setText(f"{kph:,.0f}" if kph else "–")
        self.g_kph_sub.setText(tr("{v} kills/min", v=f"{kph / 60:.1f}") if kph else tr("keep hunting"))
        if s.mesos < g.get("mesos0", 0) or s.exp_gained < g.get("exp0", 0):   # session was reset
            g["mesos0"], g["exp0"], g["drops0"] = 0, 0, {}
        mesos = s.mesos - g.get("mesos0", 0)
        exp = s.exp_gained - g.get("exp0", 0)
        self.g_meso.setText(T.fmt_k(mesos))
        self.g_meso_sub.setText(tr("{v}/h", v=T.fmt_k(mesos / el * 3600)) if el >= 60 else "")
        self.g_exp.setText(T.fmt_k(exp))
        self.g_exp_sub.setText(tr("{v}/h", v=T.fmt_k(exp / el * 3600)) if el >= 60 else "")
        d0 = g.get("drops0", {})
        got = {k: c - d0.get(k, 0) for k, c in s.drops.items() if c - d0.get(k, 0) > 0}
        self.g_drops.setText(tr("<b>Drops:</b> {v}", v=", ".join(f"{k} x{c}" for k, c in
                                                             sorted(got.items(), key=lambda kv: -kv[1])))
                             if got else tr("No drops picked up yet"))

    def _update_grind(self) -> None:
        g = self.cfg.grind
        if g.get("monster"):
            self._update_mob_grind()
            return
        if not g.get("item") or not hasattr(self, "g_bar"):
            return
        n = g.get("kills", 0)
        self.g_count.setText(f"{n:,}")
        p = self._grind_rate()
        if not p:
            self.g_bar.setValue(0)
            self.g_bar.setFormat(tr("set a drop rate to see progress"))
            self.g_split.setText(tr("{n} kills", n=f"{n:,}"))
            self.g_odds.setText("")
            return
        exp_total = 1 / p
        done = n / exp_total
        self.g_bar.setValue(int(min(1.0, done) * 1000))
        if done < 1:
            self.g_bar.setFormat(tr("{p}% done", p=f"{done * 100:.0f}"))
            self.g_split.setText(tr("{d}% done · {l}% to go · {n} / ~{t} kills", d=f"{done * 100:.0f}",
                                    l=f"{100 - done * 100:.0f}", n=f"{n:,}", t=f"{round(exp_total):,}"))
        else:
            self.g_bar.setFormat(tr("{p}% · past the average", p=f"{done * 100:.0f}"))
            self.g_split.setText(tr("{n} kills · {x} past the average of {t}", n=f"{n:,}",
                                    x=f"{n - round(exp_total):,}", t=f"{round(exp_total):,}"))
        o = drop_odds(p, n)
        luck = tr("<b>{c}%</b> of players would have it by now. 50% mark in <b>{a}</b> kills, 90% mark in <b>{b}</b>.",
                  c=f"{o.chance_so_far * 100:.0f}", a=f"{o.left_to_typical:,}", b=f"{o.left_to_likely:,}")
        kph = self._kph()
        if kph:
            luck += tr(" At {k} kills/h the average is about {m} min away.", k=f"{kph:,.0f}",
                       m=f"{max(0, exp_total - n) / kph * 60:.0f}")
        self.g_odds.setText(luck)

    def _kph(self) -> float:
        s = getattr(self, "_status", {})
        return s["kills"] / s["active_s"] * 3600 if s.get("active_s", 0) > 60 and s.get("kills") else 0

    def on_drop(self, item: str) -> None:
        """A pickup came in: finish the grind if it's the item, refresh my stats."""
        g = self.cfg.grind
        if g.get("item") and item and item.lower() == g["item"].lower():
            self._stop_grind(got=True)
        elif g.get("monster"):
            self._update_grind()
        elif self.mob:
            self._load_drops()

    # ---------------------------------------------------------------- live numbers
    def update_status(self, s: dict) -> None:
        self._status = s
        tk = s.get("target_kills", 0)
        if tk < self._last_target_kills:      # session was reset
            self._last_target_kills = 0
        g = self.cfg.grind
        if self._grinding() and self.mob and g.get("mob_id") == self.mob["id"] and tk > self._last_target_kills:
            g["kills"] = g.get("kills", 0) + tk - self._last_target_kills
            if g["kills"] % 10 == 0:
                self.cfg.save()
        self._last_target_kills = tk
        if self._grinding():
            self._update_grind()          # the clock and the per-hour numbers move every tick

        per = s.get("per_kill") or (self.mob or {}).get("exp")
        rem = s.get("remaining")
        k = kills_to_level(rem, per) if rem and per else None
        self.kills_left.setText(f"{k:,}" if k else "–")
        self.kills_left_sub.setText(tr("{v}K EXP left", v=f"{rem / 1000:.1f}") if rem else tr("needs the EXP bar"))
        self.per_kill.setText(f"{per:,.0f}" if per else "–")
        data_exp = (self.mob or {}).get("exp")
        self.per_kill_sub.setText(tr("as seen in game") if s.get("per_kill") and data_exp and
                                  abs(s["per_kill"] - data_exp) > 0.5 else tr("from game data"))
        kph = self._kph()
        est = False
        if not kph and self._hits and self._hits.casts_typical:
            # no pace yet: about 0.9 s a cast plus ~2 s to find the next one
            kph, est = 3600 / (self._hits.casts_typical * 0.9 + 2.0), True
        self.time_left.setText(T.fmt_min(k / kph * 60) if k and kph else "–")
        self.time_left_sub.setText((tr("~{v} kills/h (estimate)", v=f"{kph:,.0f}") if est else
                                    tr("{v} kills/h", v=f"{kph:,.0f}")) if kph else tr("keep hunting"))
        lvl = s.get("level") or 0
        if lvl and lvl != getattr(self, "_dmg_level", 0):
            self._dmg_level = lvl
            self._render_damage()             # the level gap changes with your level
        if s.get("char") or s.get("skills"):
            self.apply_character(s.get("char"), s.get("skills"))
