"""Dev tool: turn a Classic Maple Wiki checkout's YAML into the JSON shape
its site publishes (classicmaple.wiki/data/*.json), as a bundled snapshot.

    python tools/build_drops.py path/to/classicmaple-wiki
Data: Classic Maple Wiki contributors (https://classicmaple.wiki), CC BY-NC-SA 4.0.
"""
import glob
import json
import sys
from pathlib import Path

import yaml

src = Path(sys.argv[1])
out = {"monsters": [], "items": []}
for kind in ("monsters", "items"):
    for f in sorted(glob.glob(str(src / "data" / kind / "*.yaml"))):
        out[kind].append(yaml.safe_load(open(f, encoding="utf-8")))
dest = Path(__file__).resolve().parents[1] / "data" / "gamedata" / "drops_snapshot.json"
dest.write_text(json.dumps(out, ensure_ascii=False, default=str), encoding="utf-8")
print(dest, len(out["monsters"]), len(out["items"]))
