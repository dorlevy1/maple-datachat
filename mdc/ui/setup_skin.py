"""The look of setup.exe and of the uninstall window: the MesoWatch style
(sky, wood, orange, cream) as one frameless Qt window. Imports only Qt and
the standard library, so setup.exe stays small."""
from __future__ import annotations

import tempfile
from pathlib import Path

from PySide6.QtCore import QByteArray, QPoint, QRectF, Qt, Signal
from PySide6.QtGui import QFont, QFontDatabase, QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (QButtonGroup, QFrame, QHBoxLayout, QLabel, QPushButton,
                               QRadioButton, QSizePolicy, QStackedWidget, QVBoxLayout, QWidget)

INK, MUTED = "#3b1d06", "#74553a"
WOOD, WOOD_D = "#7a3b0c", "#4a2306"
CREAM, CREAM_D = "#fff8e7", "#fdecc8"
ORANGE, ORANGE_L, GOLD = "#f58a1f", "#ffb44d", "#f6c33b"
UP, DOWN = "#23803a", "#c2302a"
BODY = "'Nunito', 'Varela Round', 'Segoe UI'"
DISPLAY = "'Fredoka', 'Varela Round', 'Segoe UI'"

ICONS = {
    "logo": '<path d="M4 5h16v11H9l-5 4z"/><path d="M8 10h8"/>',
    "trend": '<path d="M3 17l6-6 4 4 8-8"/><path d="M15 7h6v6"/>',
    "map": '<path d="M9 4L3 6v14l6-2 6 2 6-2V4l-6 2z"/><path d="M9 4v14M15 6v14"/>',
    "eye": '<path d="M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
    "globe": ('<circle cx="12" cy="12" r="9"/><path d="M3 12h18"/>'
              '<path d="M12 3c2.5 2.6 3.8 5.6 3.8 9s-1.3 6.4-3.8 9c-2.5-2.6-3.8-5.6-3.8-9S9.5 5.6 12 3z"/>'),
    "check": '<path d="M5 12l5 5L19 7"/>',
    "minus": '<path d="M5 12h14"/>',
    "close": '<path d="M6 6l12 12M18 6L6 18"/>',
    "trash": '<path d="M4 7h16"/><path d="M9 7V4h6v3"/><path d="M6 7l1 13h10l1-13"/><path d="M10 11v6M14 11v6"/>',
    "alert": '<path d="M12 3l10 18H2z"/><path d="M12 10v5"/><path d="M12 18h.01"/>',
}

S = {
    "en": {
        "setup": "Data Chat · Setup", "remove_t": "Data Chat · Uninstall",
        "lang_he": "באיזו שפה להמשיך?", "lang_en": "Choose your language",
        "en_sub": "Setup and Data Chat in English, left to right",
        "he_sub": "ההתקנה ו־Data Chat בעברית, מימין לשמאל",
        "detected": "Detected from Windows · \u2067זוהה מ־Windows\u2069",
        "later": "You can change it later · \u2067אפשר לשנות אחר כך\u2069", "cont_both": "\u2067המשך\u2069 · Continue",
        "tagline": "Your chat, mesos and EXP in MapleStory Classic World",
        "f1": "Chat, mesos and EXP live", "f1s": "Per 10 minutes and per hour, kills to level, drop counter",
        "f2": "Quest guides with maps", "f2s": "Where the NPC and monsters are, hidden portals, the route",
        "f3": "Only reads the screen", "f3s": "Never touches the game, never clicks or types for you",
        "version": "Version {v}", "update_note": "Version {old} is installed: this updates it and keeps your settings",
        "cancel": "Cancel", "continue": "Continue", "back": "Back", "install": "Install", "update": "Update",
        "where": "Where to install?", "browse": "Browse…", "need": "Needs about {mb} MB · {free} GB free",
        "for_whom": "Install for", "me": "Just me", "me_sub": "No administrator prompt",
        "all": "All users", "all_sub": "Windows asks for administrator approval",
        "desk": "Desktop shortcut", "start": "Start menu shortcut", "auto": "Start with Windows",
        "installing": "Installing Data Chat…", "updating": "Updating Data Chat…",
        "keep_playing": "You can keep playing meanwhile",
        "s1": "Checking free space", "s2": "Closing Data Chat if it's running", "s3": "Copying the program",
        "s4": "Shortcuts", "s5": "Registering in Installed apps",
        "copying": "Copying {name}",
        "done": "Data Chat is installed!", "done_u": "Data Chat is up to date!",
        "done_sub": "A shortcut is waiting on your desktop",
        "tip": "On first start you mark 4 areas of the game screen with the Windows snipping tool. It takes about a minute.",
        "launch": "Start Data Chat now", "finish": "Finish",
        "fail": "Setup didn't finish", "retry": "Try again", "close": "Close",
        "nospace": "Not enough free space on that drive", "inuse": "Data Chat is still running: close it and try again",
        "remove_q": "Uninstall Data Chat?", "remove_sub": "The program and its shortcuts will be removed",
        "keep": "Keep my settings and history",
        "keep_sub": "Screen areas, channel history and drop counters wait for you if you reinstall",
        "stay": "Keep it", "remove": "Uninstall", "removed": "Data Chat was removed",
        "removed_sub": "Thanks for playing with it", "minimize": "Minimize",
    },
    "he": {
        "setup": "Data Chat · התקנה", "remove_t": "Data Chat · הסרה",
        "lang_he": "באיזו שפה להמשיך?", "lang_en": "Choose your language",
        "en_sub": "Setup and Data Chat in English, left to right",
        "he_sub": "ההתקנה ו־Data Chat בעברית, מימין לשמאל",
        "detected": "Detected from Windows · \u2067זוהה מ־Windows\u2069",
        "later": "You can change it later · \u2067אפשר לשנות אחר כך\u2069", "cont_both": "\u2067המשך\u2069 · Continue",
        "tagline": "הצ'אט, המזוס וה־EXP שלך ב־MapleStory Classic World",
        "f1": "צ'אט, מזוס ו־EXP בזמן אמת", "f1s": "קצב ל־10 דקות ולשעה, הריגות עד הרמה הבאה ומונה דרופים",
        "f2": "מדריכי משימות עם מפות", "f2s": "איפה ה־NPC, איפה המפלצות, פורטלים נסתרים ומסלול",
        "f3": "רק קורא את המסך", "f3s": "לא נוגע במשחק, לא לוחץ ולא מקליד בשבילך",
        "version": "גרסה {v}", "update_note": "גרסה {old} מותקנת: זה יעדכן אותה וישמור את ההגדרות שלך",
        "cancel": "ביטול", "continue": "המשך", "back": "חזרה", "install": "התקן", "update": "עדכן",
        "where": "איפה להתקין?", "browse": "עיון…", "need": "דרוש בערך {mb}MB · פנוי {free}GB",
        "for_whom": "למי להתקין", "me": "רק בשבילי", "me_sub": "בלי חלון הרשאות מנהל",
        "all": "לכל המשתמשים", "all_sub": "Windows יבקש אישור מנהל",
        "desk": "קיצור דרך בשולחן העבודה", "start": "קיצור דרך בתפריט התחלה", "auto": "להפעיל יחד עם Windows",
        "installing": "מתקין את Data Chat…", "updating": "מעדכן את Data Chat…",
        "keep_playing": "אפשר להמשיך לשחק בינתיים",
        "s1": "בודק מקום פנוי", "s2": "סוגר את Data Chat אם הוא פתוח", "s3": "מעתיק את התוכנה",
        "s4": "קיצורי דרך", "s5": "רישום ב\"אפליקציות מותקנות\"",
        "copying": "מעתיק {name}",
        "done": "Data Chat מותקן!", "done_u": "Data Chat מעודכן!",
        "done_sub": "קיצור דרך מחכה לך בשולחן העבודה",
        "tip": "בפתיחה הראשונה תסמן 4 אזורים במסך של המשחק עם כלי החיתוך של Windows. זה לוקח בערך דקה.",
        "launch": "להפעיל את Data Chat עכשיו", "finish": "סיום",
        "fail": "ההתקנה לא הסתיימה", "retry": "לנסות שוב", "close": "סגור",
        "nospace": "אין מספיק מקום פנוי בכונן הזה", "inuse": "Data Chat עדיין פתוח: סגור אותו ונסה שוב",
        "remove_q": "להסיר את Data Chat?", "remove_sub": "התוכנה וקיצורי הדרך יימחקו מהמחשב",
        "keep": "לשמור את ההגדרות וההיסטוריה שלי",
        "keep_sub": "אזורי המסך, היסטוריית הערוצים ומוני הדרופים יחכו אם תתקין שוב",
        "stay": "להשאיר", "remove": "הסר", "removed": "Data Chat הוסר",
        "removed_sub": "תודה ששיחקת איתו", "minimize": "מזער",
    },
}


def strings(lang: str) -> dict[str, str]:
    """Hebrew lines start with a right-to-left mark, so a line that opens
    with an English word ('Data Chat מותקן!') still reads right to left."""
    if lang != "he":
        return S["en"]
    return {k: "\u200f" + v for k, v in S["he"].items()}


def load_fonts(assets: Path) -> None:
    for f in sorted((assets / "fonts").glob("*.ttf")):
        QFontDatabase.addApplicationFont(str(f))
    for fam in ("Nunito", "Fredoka"):
        QFont.insertSubstitution(fam, "Varela Round")


def svg_pixmap(name: str, size: int, color: str, width: float = 2.4, ratio: float = 2.0) -> QPixmap:
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" '
           f'stroke-width="{width}" stroke-linecap="round" stroke-linejoin="round">{ICONS[name]}</svg>')
    pm = QPixmap(int(size * ratio), int(size * ratio))
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    QSvgRenderer(QByteArray(svg.encode())).render(p, QRectF(0, 0, pm.width(), pm.height()))
    p.end()
    pm.setDevicePixelRatio(ratio)
    return pm


def _indicator_files() -> dict[str, str]:
    """Checkbox/radio marks as PNGs for the stylesheet (needs no SVG plugin)."""
    d = Path(tempfile.gettempdir()) / "datachat-setup-ui"
    d.mkdir(exist_ok=True)
    out = {}
    pm = svg_pixmap("check", 14, CREAM, 3.6)
    out["check"] = str(d / "check.png").replace("\\", "/")
    pm.save(out["check"])
    dot = QPixmap(20, 20)
    dot.fill(Qt.transparent)
    p = QPainter(dot)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(Qt.white)
    p.drawEllipse(6, 6, 8, 8)
    p.end()
    out["dot"] = str(d / "dot.png").replace("\\", "/")
    dot.save(out["dot"])
    return out


def qss() -> str:
    ind = _indicator_files()
    grad = lambda a, b: f"qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {a}, stop:1 {b})"
    return f"""
QWidget {{ font-family: {BODY}; color: {INK}; font-size: 14px; }}
#outer {{ border: 3px solid {WOOD_D}; border-radius: 16px; background: {grad('#6ec6ff', '#d9f1ff')}; }}
#titlebar {{ background: {grad('#8a4712', WOOD)}; border: none; border-bottom: 3px solid {WOOD_D};
  border-top-left-radius: 13px; border-top-right-radius: 13px; }}
#titletext {{ font-family: {DISPLAY}; font-weight: 600; font-size: 15px; color: {CREAM}; }}
#logo_s {{ border: 2px solid {WOOD_D}; border-radius: 7px; background: {grad(ORANGE_L, ORANGE)}; }}
#logo_l {{ border: 3px solid {WOOD}; border-bottom: 6px solid {WOOD_D}; border-radius: 18px; background: {grad(ORANGE_L, ORANGE)}; }}
QPushButton#winbtn {{ border: 2px solid {WOOD_D}; border-radius: 8px; background: {CREAM_D}; padding: 0; }}
QPushButton#winbtn:hover {{ background: {CREAM}; }}
QPushButton#winclose {{ border: 2px solid {WOOD_D}; border-radius: 8px; background: {ORANGE_L}; padding: 0; }}
QPushButton#winclose:hover {{ background: {ORANGE}; }}
#card {{ background: {grad(CREAM, CREAM_D)}; border: 3px solid {WOOD}; border-bottom: 7px solid {WOOD_D}; border-radius: 14px; }}
QLabel#h1 {{ font-family: {DISPLAY}; font-weight: 700; font-size: 32px; }}
QLabel#h2 {{ font-family: {DISPLAY}; font-weight: 700; font-size: 22px; }}
QLabel#h3 {{ font-family: {DISPLAY}; font-weight: 600; font-size: 17px; color: {MUTED}; }}
QLabel#b {{ font-weight: 800; font-size: 14px; }}
QLabel#muted {{ font-weight: 700; font-size: 13px; color: {MUTED}; }}
QLabel#small {{ font-weight: 700; font-size: 12px; color: {MUTED}; }}
QLabel#foot {{ font-weight: 800; font-size: 12px; color: {WOOD_D}; background: transparent; }}
QLabel#err {{ font-weight: 800; font-size: 13px; color: {DOWN}; }}
#feature {{ border: 2px solid #e4c48f; border-radius: 12px; background: {CREAM}; }}
#iconbox {{ border: 2px solid {WOOD}; border-radius: 10px; background: {CREAM_D}; }}
#tip {{ border: 2px dashed #c9a46a; border-radius: 12px; background: {CREAM}; }}
#key {{ border: 2px solid {WOOD}; border-bottom: 5px solid {WOOD_D}; border-radius: 8px; background: {CREAM_D};
  font-weight: 800; font-size: 13px; padding: 4px 8px; }}
#choice {{ border: 2px solid #e4c48f; border-radius: 14px; background: {CREAM}; }}
#choice[selected="true"] {{ border: 3px solid {WOOD}; border-bottom: 6px solid {WOOD_D}; background: {CREAM}; }}
#pill {{ border: 2px solid {WOOD}; border-radius: 12px; background: {CREAM}; font-size: 12px; font-weight: 800; padding: 3px 10px; }}
#okcircle {{ border: 3px solid #155224; border-bottom: 6px solid #155224; border-radius: 38px; background: {UP}; }}
#badcircle {{ border: 3px solid {WOOD}; border-bottom: 6px solid {WOOD_D}; border-radius: 16px; background: {CREAM_D}; }}
QPushButton {{ font-family: {DISPLAY}; font-weight: 600; font-size: 16px; color: {INK}; min-height: 38px; padding: 0 22px;
  border: 2px solid {WOOD_D}; border-bottom: 5px solid {WOOD_D}; border-radius: 12px; }}
QPushButton:pressed {{ border-bottom-width: 2px; margin-top: 3px; }}
QPushButton:disabled {{ color: #a08060; border-color: #b08a5a; }}
QPushButton#primary {{ background: {grad(ORANGE_L, ORANGE)}; }}
QPushButton#primary:hover {{ background: {grad('#ffc46b', '#ff9a33')}; }}
QPushButton#secondary {{ background: {CREAM}; }}
QPushButton#secondary:hover {{ background: #ffffff; }}
QPushButton#danger {{ background: {DOWN}; color: #ffffff; border-color: #6e1512; }}
QPushButton#danger:hover {{ background: #d63b34; }}
QPushButton#small {{ font-family: {BODY}; font-weight: 800; font-size: 14px; min-height: 32px; padding: 0 14px;
  background: {CREAM}; border-bottom-width: 4px; border-radius: 10px; }}
QLineEdit {{ border: 2px solid {WOOD}; border-radius: 10px; background: {CREAM}; min-height: 34px; padding: 0 10px;
  font-weight: 700; font-size: 13px; selection-background-color: {ORANGE}; }}
QCheckBox, QRadioButton {{ spacing: 10px; font-weight: 700; font-size: 14px; background: transparent; }}
QCheckBox::indicator {{ width: 18px; height: 18px; border: 2px solid {WOOD}; border-radius: 5px; background: {CREAM}; }}
QCheckBox::indicator:checked {{ background: {ORANGE}; border-color: {WOOD_D}; image: url({ind['check']}); }}
QRadioButton::indicator {{ width: 18px; height: 18px; border: 2px solid {WOOD}; border-radius: 11px; background: {CREAM}; }}
QRadioButton::indicator:checked {{ background: {ORANGE}; border-color: {WOOD_D}; image: url({ind['dot']}); }}
QProgressBar {{ border: 3px solid {WOOD}; border-bottom: 5px solid {WOOD_D}; border-radius: 13px; background: {CREAM};
  min-height: 22px; max-height: 22px; text-align: center; font-weight: 800; font-size: 12px; }}
QProgressBar::chunk {{ background: {grad('#ffd66b', GOLD)}; border-radius: 9px; }}
"""


# ---------- small builders ----------
def label(text: str, obj: str = "", wrap: bool = False) -> QLabel:
    lb = QLabel(text)
    if obj:
        lb.setObjectName(obj)
    lb.setWordWrap(wrap)
    return lb


def button(text: str, kind: str = "primary") -> QPushButton:
    b = QPushButton(text)
    b.setObjectName(kind)
    b.setCursor(Qt.PointingHandCursor)
    return b


def icon_box(name: str, size: int = 34, icon: int = 18, obj: str = "iconbox", color: str = WOOD) -> QLabel:
    lb = QLabel()
    lb.setObjectName(obj)
    lb.setFixedSize(size, size)
    lb.setAlignment(Qt.AlignCenter)
    lb.setPixmap(svg_pixmap(name, icon, color))
    return lb


def card() -> tuple[QFrame, QVBoxLayout]:
    f = QFrame()
    f.setObjectName("card")
    v = QVBoxLayout(f)
    v.setContentsMargins(20, 16, 20, 18)
    v.setSpacing(12)
    return f, v


def dots(n: int, current: int) -> QWidget:
    w = QWidget()
    h = QHBoxLayout(w)
    h.setContentsMargins(0, 0, 0, 0)
    h.setSpacing(6)
    for i in range(n):
        d = QLabel()
        if i == current:
            d.setFixedSize(26, 14)
            d.setStyleSheet(f"background:{ORANGE}; border:2px solid {WOOD_D}; border-radius:7px;")
        else:
            d.setFixedSize(14, 14)
            bg = GOLD if i < current else CREAM
            d.setStyleSheet(f"background:{bg}; border:2px solid {WOOD}; border-radius:7px;")
        h.addWidget(d)
    return w


def feature(icon: str, title: str, sub: str) -> QFrame:
    f = QFrame()
    f.setObjectName("feature")
    h = QHBoxLayout(f)
    h.setContentsMargins(12, 8, 12, 8)
    h.setSpacing(12)
    h.addWidget(icon_box(icon))
    v = QVBoxLayout()
    v.setSpacing(0)
    v.addWidget(label(title, "b"))
    v.addWidget(label(sub, "small", wrap=True))
    h.addLayout(v, 1)
    return f


class Choice(QFrame):
    """A big selectable card holding a radio button (language, scope)."""
    picked = Signal()

    def __init__(self, title: str, sub: str, group: QButtonGroup, direction=None) -> None:
        super().__init__()
        self.setObjectName("choice")
        self.setCursor(Qt.PointingHandCursor)
        if direction is not None:
            self.setLayoutDirection(direction)
        v = QVBoxLayout(self)
        v.setContentsMargins(12, 8, 12, 8)
        v.setSpacing(2)
        top = QHBoxLayout()
        self.radio = QRadioButton()
        group.addButton(self.radio)
        t = label(title, "h2")
        top.addWidget(t, 1)
        top.addWidget(self.radio)
        v.addLayout(top)
        v.addWidget(label(sub, "small", wrap=True))
        self.radio.toggled.connect(self._sync)

    def mousePressEvent(self, e) -> None:
        self.radio.setChecked(True)
        self.picked.emit()

    def _sync(self, on: bool) -> None:
        self.setProperty("selected", "true" if on else "false")
        self.style().unpolish(self)
        self.style().polish(self)


class SetupWindow(QWidget):
    """Frameless 640×460 window: wood title bar, sky background, pages."""

    def __init__(self, title: str) -> None:
        super().__init__(None, Qt.FramelessWindowHint | Qt.Window)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setFixedSize(640, 460)
        self.setWindowTitle(title)
        self._drag: QPoint | None = None
        outer_l = QVBoxLayout(self)
        outer_l.setContentsMargins(0, 0, 0, 0)
        outer = QFrame()
        outer.setObjectName("outer")
        outer_l.addWidget(outer)
        v = QVBoxLayout(outer)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)

        self.bar = QFrame()
        self.bar.setObjectName("titlebar")
        self.bar.setFixedHeight(44)
        h = QHBoxLayout(self.bar)
        h.setContentsMargins(12, 0, 10, 0)
        h.setSpacing(8)
        h.addWidget(icon_box("logo", 26, 15, "logo_s", CREAM))
        self.title = label(title, "titletext")
        h.addWidget(self.title, 1)
        self.min_btn = QPushButton()
        self.min_btn.setObjectName("winbtn")
        self.close_btn = QPushButton()
        self.close_btn.setObjectName("winclose")
        for b, ic in ((self.min_btn, "minus"), (self.close_btn, "close")):
            b.setFixedSize(28, 28)
            b.setStyleSheet("min-height:0; padding:0;")
            b.setIcon(QIcon(svg_pixmap(ic, 12, INK, 3)))
            b.setCursor(Qt.PointingHandCursor)
            h.addWidget(b)
        self.min_btn.clicked.connect(self.showMinimized)
        self.close_btn.clicked.connect(self.close)
        v.addWidget(self.bar)

        self.pages = QStackedWidget()
        body = QWidget()
        bl = QVBoxLayout(body)
        bl.setContentsMargins(14, 14, 14, 12)
        bl.addWidget(self.pages)
        v.addWidget(body, 1)

    def set_texts(self, title: str, minimize: str, close: str) -> None:
        self.setWindowTitle(title.split(" · ")[0])
        self.title.setText(title)
        self.min_btn.setToolTip(minimize)
        self.min_btn.setAccessibleName(minimize)
        self.close_btn.setToolTip(close)
        self.close_btn.setAccessibleName(close)

    def page(self) -> tuple[QWidget, QVBoxLayout]:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(12)
        return w, v

    def show_page(self, w: QWidget) -> None:
        if self.pages.indexOf(w) < 0:
            self.pages.addWidget(w)
        old = self.pages.currentWidget()
        self.pages.setCurrentWidget(w)
        if old is not None and old is not w:
            self.pages.removeWidget(old)
            old.deleteLater()

    # drag by the title bar
    def mousePressEvent(self, e) -> None:
        if e.button() == Qt.LeftButton and e.position().y() <= self.bar.height():
            self._drag = e.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, e) -> None:
        if self._drag is not None and e.buttons() & Qt.LeftButton:
            self.move(e.globalPosition().toPoint() - self._drag)

    def mouseReleaseEvent(self, e) -> None:
        self._drag = None


def footer(left: QWidget | None, *buttons: QPushButton) -> QHBoxLayout:
    h = QHBoxLayout()
    h.setSpacing(10)
    if left is not None:
        h.addWidget(left)
    h.addStretch(1)
    for b in buttons:
        h.addWidget(b)
    return h


def expanding() -> QSizePolicy:
    return QSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
