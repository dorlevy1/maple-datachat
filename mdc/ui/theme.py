"""MesoWatch-style look: sky background, cream panels with a wood border,
orange tabs. Colors match meso.watch's own CSS variables."""

SKY_TOP, SKY_BOTTOM = "#6ec6ff", "#d9f1ff"
WOOD, WOOD_DARK = "#7a3b0c", "#4a2306"
ORANGE, ORANGE_LIGHT = "#f58a1f", "#ffb44d"
CREAM, CREAM_2 = "#fff8e7", "#fdecc8"
INK, MUTED = "#3b1d06", "#74553a"
UP, DOWN, GOLD = "#23803a", "#c2302a", "#f6c33b"

# text colors per feed kind, dark enough to read on cream (>= 4.5:1)
KIND = {"exp": "#6b2fa3", "meso": "#8a5a00", "drop": "#1d6b31", "global": INK,
        "trade": "#a3245e", "friend": "#a14a00", "party": "#1f5f99", "system": MUTED}
TAG = {"exp": "EXP", "meso": "MESO", "drop": "DROP", "global": "CHAT", "trade": "TRADE",
       "friend": "BUDDY", "party": "PARTY", "system": "INFO"}   # translated where shown

# Nunito and Fredoka have no Hebrew letters: Varela Round (also rounded) fills in
FONT = "'Nunito', 'Varela Round', 'Segoe UI', sans-serif"
DISPLAY = "'Fredoka', 'Varela Round', 'Nunito', 'Segoe UI', sans-serif"

QSS = f"""
QWidget#root {{
  background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {SKY_TOP}, stop:1 {SKY_BOTTOM});
  border: 3px solid {WOOD}; border-radius: 16px;
}}
QWidget {{ font-family: {FONT}; color: {INK}; font-size: 12px; }}
QFrame#panel {{
  background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {CREAM}, stop:1 {CREAM_2});
  border: 3px solid {WOOD}; border-radius: 14px;
}}
QFrame#chip {{ background: {CREAM}; border: 2px solid {WOOD}; border-radius: 10px; }}
QLabel#title {{ font-family: {DISPLAY}; font-size: 20px; font-weight: 700; }}
QLabel#big {{ font-family: {DISPLAY}; font-size: 17px; font-weight: 700; }}
QLabel#huge {{ font-family: {DISPLAY}; font-size: 30px; font-weight: 700; }}
QLabel#cap {{ font-size: 10px; font-weight: 800; color: {MUTED}; }}
QLabel#sub {{ font-size: 10px; font-weight: 700; color: {UP}; }}
QLabel#muted {{ color: {MUTED}; font-weight: 700; }}
QLabel#pill {{ background: {ORANGE}; border: 2px solid {WOOD_DARK}; border-radius: 10px;
  padding: 2px 9px; font-weight: 800; }}
QProgressBar {{ background: {CREAM}; border: 2px solid {WOOD}; border-radius: 8px; height: 12px;
  text-align: center; font-size: 10px; font-weight: 800; color: {INK}; }}
QProgressBar::chunk {{ background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #ffd66b, stop:1 {GOLD});
  border-radius: 6px; }}
QFrame#tabs {{ background: {CREAM}; border: 3px solid {WOOD}; border-radius: 14px; }}
QFrame#tabstrip {{ background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {ORANGE_LIGHT}, stop:1 {ORANGE});
  border: 0; border-bottom: 3px solid {WOOD}; border-top-left-radius: 11px; border-top-right-radius: 11px; }}
QStackedWidget#tabpage {{ background: {CREAM}; border: 0; border-bottom-left-radius: 11px;
  border-bottom-right-radius: 11px; }}
QPushButton#tab {{ background: transparent; border: 2px solid transparent; border-radius: 9px;
  padding: 5px 4px; min-height: 20px; font-weight: 800; color: {INK}; }}
QPushButton#tab:hover {{ background: rgba(255, 248, 231, 0.45); }}
QPushButton#tab:checked {{ background: {CREAM}; border: 2px solid {WOOD}; }}
QTextBrowser, QListWidget, QTableWidget, QScrollArea {{ background: {CREAM}; border: 0; }}
QScrollArea > QWidget > QWidget {{ background: {CREAM}; }}
QHeaderView::section {{ background: {CREAM_2}; color: {MUTED}; border: 0; padding: 4px; font-weight: 800; }}
QLineEdit, QSpinBox {{ background: #fffdf6; border: 2px solid {WOOD}; border-radius: 8px; padding: 4px 8px;
  selection-background-color: {ORANGE_LIGHT}; }}
QSpinBox {{ padding-right: 20px; }}
QSpinBox::up-button, QSpinBox::down-button {{ width: 18px; background: {CREAM_2}; border-left: 2px solid {WOOD}; }}
QSpinBox::up-button {{ border-top-right-radius: 6px; }}
QSpinBox::down-button {{ border-bottom-right-radius: 6px; }}
QSpinBox::up-arrow {{ width: 0; height: 0; border-left: 4px solid transparent; border-right: 4px solid transparent;
  border-bottom: 5px solid {WOOD}; }}
QSpinBox::down-arrow {{ width: 0; height: 0; border-left: 4px solid transparent; border-right: 4px solid transparent;
  border-top: 5px solid {WOOD}; }}
QFrame#best {{ background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #fffbe9, stop:1 #fff1c4);
  border: 3px solid #c98a00; border-radius: 12px; }}
QFrame#chrow {{ background: #fffdf6; border: 2px solid #e5c999; border-radius: 10px; }}
QFrame#chrow_me {{ background: #fff1c4; border: 2px solid {ORANGE}; border-radius: 10px; }}
QFrame#tile {{ background: #fffdf6; border: 2px solid #e5c999; border-radius: 10px; }}
QFrame#tile:hover, QFrame#tile:focus {{ border-color: {ORANGE}; }}
QFrame#tile_on {{ background: #fff1c4; border: 2px solid {ORANGE}; border-radius: 10px; }}
QFrame#grind {{ background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #fffbe9, stop:1 #fff1c4);
  border: 3px solid #c98a00; border-radius: 14px; }}
QProgressBar#grindbar {{ height: 26px; border-radius: 13px; font-size: 13px; font-weight: 900; }}
QProgressBar#grindbar::chunk {{ border-radius: 11px;
  background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {ORANGE_LIGHT}, stop:1 {ORANGE}); }}
QLabel#rate {{ background: {CREAM_2}; border: 1.5px solid {WOOD}; border-radius: 8px; padding: 0 6px;
  font-size: 10px; font-weight: 800; }}
QFrame#stepper {{ background: {CREAM}; border: 2px solid {WOOD}; border-radius: 17px; }}
QLineEdit#stepval {{ background: transparent; border: 0; padding: 0; font-family: {DISPLAY};
  font-size: 17px; font-weight: 700; color: {INK}; }}
QPushButton#stepbtn {{ background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {ORANGE_LIGHT}, stop:1 {ORANGE});
  border: 2px solid {WOOD_DARK}; border-radius: 13px; padding: 0; min-height: 0; font-size: 16px;
  font-weight: 900; color: {INK}; }}
QPushButton#stepbtn:disabled {{ background: {CREAM_2}; border-color: #c9a77f; color: #b59877; }}
QPushButton {{ background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {ORANGE_LIGHT}, stop:1 {ORANGE});
  border: 2px solid {WOOD_DARK}; border-radius: 8px; padding: 5px 12px; font-weight: 800; min-height: 22px; }}
QPushButton:hover {{ background: {ORANGE_LIGHT}; }}
QPushButton:pressed {{ background: {ORANGE}; padding-top: 6px; }}
QPushButton#flat {{ background: {CREAM}; border: 2px solid {WOOD}; }}
QPushButton#seg {{ background: {CREAM}; border: 2px solid {WOOD}; border-radius: 12px; padding: 3px 10px; }}
QPushButton#seg:checked {{ background: {ORANGE}; border-color: {WOOD_DARK}; }}
QCheckBox {{ font-weight: 700; }}
QMenu {{ background: {CREAM}; border: 2px solid {WOOD}; }}
QMenu::item:selected {{ background: {ORANGE_LIGHT}; }}
QAbstractItemView {{ background: #fffdf6; border: 2px solid {WOOD}; selection-background-color: {ORANGE_LIGHT};
  selection-color: {INK}; }}
QScrollBar:vertical {{ background: {CREAM_2}; width: 10px; border-radius: 5px; }}
QScrollBar::handle:vertical {{ background: {WOOD}; border-radius: 5px; min-height: 24px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
"""


def fmt_k(v: float | None) -> str:
    if v is None:
        return "–"
    v = float(v)
    if abs(v) >= 1e6:
        return f"{v / 1e6:.1f}M"
    if abs(v) >= 1e3:
        return f"{v / 1e3:.1f}K"
    return f"{v:.0f}"


def fmt_min(m: float | None) -> str:
    if not m:
        return "–"
    from ..i18n import tr
    m = int(m)
    return tr("{h}h {m}m", h=m // 60, m=f"{m % 60:02d}") if m >= 60 else tr("{n} min", n=m)
