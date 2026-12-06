"""Pack the compiled program folder into payload.zip for setup.exe.

    python tools/make_payload.py build/main.dist build/payload.zip
"""
import sys
import zipfile
from pathlib import Path

src, dest = Path(sys.argv[1]), Path(sys.argv[2])
files = sorted(p for p in src.rglob("*") if p.is_file())
total = sum(p.stat().st_size for p in files)
with zipfile.ZipFile(dest, "w", zipfile.ZIP_LZMA) as z:
    for p in files:
        z.write(p, p.relative_to(src).as_posix())
print(f"payload: {len(files)} files, {total / 2**20:.0f} MB -> {dest.stat().st_size / 2**20:.0f} MB")
