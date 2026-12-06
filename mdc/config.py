"""Settings, stored as JSON next to the user's app data."""
from __future__ import annotations

import json
import os
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

# Regions the user marks once in calibration. Coordinates are relative to the
# game window's client area (or to the screen when the window can't be found).
REGION_NAMES = {
    "chat": "the game's chat box",
    "pickups": "the pickup messages on the right (You gained EXP / mesos / an item)",
    "expbar": "the EXP text on the bottom bar, e.g. EXP. 15,712 [33.28%]",
    "level": "the LV number on the bottom bar",
    "minimap": "the minimap itself, without its title bar",
    "mapname": "the map name at the top of the minimap",
    "channel": "the channel number, if it shows on screen",
}
REQUIRED_REGIONS = ("chat", "pickups", "expbar", "minimap")


def is_compiled() -> bool:
    """True in the installed build (Nuitka sets __compiled__ in every module)."""
    return "__compiled__" in globals()


def install_dir() -> Path:
    """Where the program's own read-only files are: the folder of
    DataChat.exe when installed, the project folder when run from source."""
    if is_compiled():
        return Path(sys.argv[0]).resolve().parent
    return Path(__file__).resolve().parents[1]


def assets_dir() -> Path:
    return install_dir() / "assets"


def app_dir() -> Path:
    """Settings, database, caches and logs. From source: data/ in the project.
    Installed: %LOCALAPPDATA%\\Data Chat, because Program Files is read-only
    and an update replaces the program folder."""
    env = os.environ.get("DATACHAT_HOME")
    if env:
        d = Path(env)
    elif is_compiled():
        d = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "Data Chat"
    else:
        d = install_dir() / "data"
    d.mkdir(parents=True, exist_ok=True)
    return d


@dataclass
class Region:
    left: int
    top: int
    width: int
    height: int

    def as_dict(self, ox: int = 0, oy: int = 0) -> dict:
        return {"left": self.left + ox, "top": self.top + oy, "width": self.width, "height": self.height}


@dataclass
class Config:
    window_title: str = "MapleStory"
    regions: dict[str, Region] = field(default_factory=dict)
    chat_interval: float = 0.6       # seconds between chat reads (own thread; skipped when unchanged)
    pickups_interval: float = 0.35   # notifications fade fast, read them often
    expbar_interval: float = 0.7
    minimap_interval: float = 2.0
    only_when_foreground: bool = True
    idle_pause_seconds: int = 30     # stop the EXP/h clock after this long with no EXP
    ocr_upscale: float = 2.0         # small game font reads better enlarged
    current_channel: int = 0         # set from the overlay, or read from the 'channel' region
    level: int = 0                   # your level, for quest advice
    hunt_mob_id: int = 0             # Hunt tab: monster you're farming
    hunt_drop: str = ""              # Hunt tab: the drop you're after
    hunt_rate: str = ""              # its drop rate as typed ('1/500', '0.2%')
    hunt_kills: int = 0              # kills counted toward that drop (survives restarts)
    quests: list = field(default_factory=list)  # quest ids picked in the Quests tab
    grind: dict = field(default_factory=dict)   # active grind: mob_id, item, rate, kills, started
    quest_pinned: dict = field(default_factory=dict)    # chain name -> exact quest step seen in the Quest window
    quest_progress: dict = field(default_factory=dict)  # quest id -> {"Dragon Skin": "2/10"}
    quest_open: list = field(default_factory=list)      # quests shown in full in the Quests grid
    quest_plan_open: bool = True                        # the "Your plan" box in the Quests tab
    combat: dict = field(default_factory=dict)  # your damage: lo, hi, skill_pct, lines, element, magic, source
    lang: str = ""                   # 'en' or 'he' ('' = not chosen yet)
    overlay_pos: list = field(default_factory=list)   # [x, y] where the window was last left
    window_capture: bool = True      # read the game window itself (sees through windows on top)

    @classmethod
    def path(cls) -> Path:
        return app_dir() / "config.json"

    @classmethod
    def load(cls) -> "Config":
        p = cls.path()
        if not p.exists():
            return cls()
        raw = json.loads(p.read_text(encoding="utf-8"))
        regions = {k: Region(**v) for k, v in raw.pop("regions", {}).items()}
        known = {k: v for k, v in raw.items() if k in cls.__dataclass_fields__}
        return cls(regions=regions, **known)

    def save(self) -> None:
        data = asdict(self)
        self.path().write_text(json.dumps(data, indent=2), encoding="utf-8")

    def missing_regions(self) -> list[str]:
        return [r for r in REQUIRED_REGIONS if r not in self.regions]
