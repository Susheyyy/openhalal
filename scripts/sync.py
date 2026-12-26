"""Copy the single source of truth (data/rules.json, README.md) into each package before a build.

    python scripts/sync.py
"""
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for dest in (
    "python/openhalal/rules.json",
    "js/rules.json",
    "web/rules.json",
    "dart/rules.json",
    "swift/Sources/OpenHalal/Resources/rules.json",
    "extension/rules.json",
    "rust/rules.json",
):
    Path(ROOT / dest).parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(ROOT / "data/rules.json", ROOT / dest)
shutil.copyfile(ROOT / "js/engine.js", ROOT / "web/engine.js")
shutil.copyfile(ROOT / "js/engine.js", ROOT / "extension/engine.js")
shutil.copyfile(ROOT / "README.md", ROOT / "python/README.md")
shutil.copyfile(ROOT / "README.md", ROOT / "js/README.md")
print("synced")
