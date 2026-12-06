"""Add Data Chat to Claude Desktop as a local MCP server, so Claude can look
up game data and your Data Chat records. Run it through connect_claude.bat.

It edits Claude Desktop's claude_desktop_config.json (a backup is kept next
to it as .bak) and adds one entry, "data-chat". Run it again any time: it
only replaces that entry."""
from __future__ import annotations

import glob
import json
import os
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NAME = "data-chat"


def config_files() -> list[Path]:
    appdata = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    local = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    found = [appdata / "Claude" / "claude_desktop_config.json"]
    # the Microsoft Store build keeps its settings in a package folder
    for d in glob.glob(str(local / "Packages" / "Claude_*" / "LocalCache" / "Roaming" / "Claude")):
        found.append(Path(d) / "claude_desktop_config.json")
    existing = [p for p in found if p.exists() or p.parent.exists()]
    return existing or [found[0]]


REPORT = ROOT / "data" / "connect_report.txt"


def _report(lines: list[str]) -> None:
    """What was done, where, for troubleshooting (no settings contents besides our entry)."""
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    rep = [f"python: {sys.executable}", f"APPDATA: {os.environ.get('APPDATA')}",
           f"LOCALAPPDATA: {os.environ.get('LOCALAPPDATA')}"]
    appdata = Path(os.environ.get("APPDATA", ""))
    for d in (appdata / "Claude", *map(Path, glob.glob(str(Path(os.environ.get("LOCALAPPDATA", "")) / "Packages" / "Claude*")))):
        try:
            rep.append(f"dir {d}: {'exists' if d.exists() else 'missing'}"
                       + (f" -> {sorted(x.name for x in d.iterdir())[:40]}" if d.exists() else ""))
        except Exception as e:
            rep.append(f"dir {d}: {e}")
    py = Path(sys.executable)
    pyw = py.with_name("python.exe") if py.name.lower() == "pythonw.exe" else py
    home = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "Data Chat"
    entry = {"command": str(pyw), "args": [str(ROOT / "mcp_server.py")],
             "env": {"DATACHAT_HOME": str(home), "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}}
    for cfg in config_files():
        cfg.parent.mkdir(parents=True, exist_ok=True)
        data = {}
        if cfg.exists():
            try:
                data = json.loads(cfg.read_text(encoding="utf-8") or "{}")
            except json.JSONDecodeError:
                print(f"!! {cfg} isn't valid JSON, not touching it. Fix or delete it and run again.")
                return 1
            shutil.copy2(cfg, cfg.with_suffix(".json.bak"))
        data.setdefault("mcpServers", {})[NAME] = entry
        cfg.write_text(json.dumps(data, indent=2), encoding="utf-8")
        print(f"OK  {cfg}")
        rep.append(f"wrote {cfg}: servers now {sorted(data['mcpServers'])}")
    _report(rep)
    print()
    print('Done. Quit Claude Desktop completely (right-click its tray icon > Quit), open it again,')
    print('and "data-chat" appears under the tools (+) menu. Try: "Can my character take Drakes?"')
    return 0


if __name__ == "__main__":
    sys.exit(main())
