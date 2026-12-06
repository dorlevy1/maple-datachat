# Data Chat for MapleStory Classic World

A free, **read-only** companion window for MapleStory Classic World. It reads
what the game already shows on your screen and turns it into a searchable chat
log, EXP / mesos per hour, kill and drop tracking, channel crowd history and
quest guides.

## Read-only by design

Data Chat only *looks* at the game window. In particular:

- **Screen capture only.** The game window is captured with the standard
  Windows Graphics Capture API (the same API OBS and Discord use) or a plain
  screenshot (`mss`), and the text is read locally with OCR (RapidOCR / ONNX).
  See `mdc/wgc.py`, `mdc/capture.py`, `mdc/ocr.py`.
- **No input to the game.** There is no `SendInput`, `keybd_event`,
  `mouse_event`, or any message sent to the game window. Nothing is clicked,
  pressed, moved or automated.
- **No memory, files or network.** The game's memory is never read or
  written, nothing is injected, game files are never touched, and game network
  traffic is never read or intercepted. Data Chat does not talk to Nexon's
  servers and never asks for account credentials.
- **The only process calls** are `OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION)`
  to read a window's *process name* (to find `maplestory.exe` and not, say, a
  browser tab titled "MapleStory"), and `WM_CLOSE` sent to *older copies of
  Data Chat itself* when a new one starts (`mdc/capture.py`).
- **Its own window is excluded from capture** (`WDA_EXCLUDEFROMCAPTURE`), so it
  never appears in screenshots, recordings or its own OCR.

Everything it records (chat, EXP, drops, crowd counts) stays in a local SQLite
file on your PC.

## Features

- **Chat**: every line kept and searchable; trade ads (S>/B>) sorted out;
  party, friend and system lines tagged.
- **EXP / mesos**: gains from the EXP bar and the pickup notices, per hour,
  time to level, misreads filtered out.
- **Hunt**: monster stats, spawns, drops (wiki rates, MeowDB community drops,
  OSMLib reference rates) and how many casts *your* character needs, based on
  the game's own Stat (S) and Skill (K) windows when you open them.
- **Grind tracker**: kills, EXP and mesos for one monster or item, solo or in
  a party (your kills are the white "You received EXP" lines).
- **Quests**: reads the game's Quest window, shows where each quest item drops
  and how to get there.
- **Channels**: players on the map per channel, remembered by map and hour.
- **Claude Desktop** (optional): `mcp_server.py` lets Claude answer questions
  from the same data (read-only, local).

## Running from source (Windows)

1. Python 3.12.
2. `setup.bat` (creates `.venv` and installs `requirements.txt`).
3. `run.bat`. The game must run in Windowed or Borderless mode.

`build.bat` makes a standalone build and installer (Nuitka).

## Data sources and credits

- Game data: OSMS dataset, CC BY 4.0.
- Drop rates: Classic Maple Wiki contributors (classicmaple.wiki), CC BY-NC-SA 4.0.
- Community drops and OSMLib reference rates: MeowDB (meowdb.com), used with
  permission and credited in the app. Fetched at runtime, not stored in this repo.
- Fonts: Fredoka, Nunito, Varela Round (SIL Open Font License, see `assets/fonts`).

Data Chat is a fan-made, non-commercial project and is not affiliated with or
endorsed by Nexon. MapleStory is a trademark of Nexon.
