"""Create the single-directory ZIP that Decky's manual installer expects."""
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile


root = Path(__file__).resolve().parents[1]
version = json.loads((root / "package.json").read_text(encoding="utf-8"))["version"]
destination = root / "release" / f"NeriPlayer-Decky-{version}.zip"
folder = "NeriPlayer-Decky"
required = [
    "plugin.json", "package.json", "main.py", "dist/index.js",
    "desktop/install.py", "desktop/player.py", "desktop/immersive.py", "desktop/requirements.txt",
    "src/assets/neriplayer-logo.svg", "src/assets/platform-icons.json", "desktop/platform_icons.py", "desktop/controls.py",
]
for path in required:
    if not (root / path).is_file():
        raise SystemExit(f"Missing {path}. Run npm run build first.")
destination.parent.mkdir(exist_ok=True)
with ZipFile(destination, "w", compression=ZIP_DEFLATED, compresslevel=9) as archive:
    for path in required:
        archive.write(root / path, f"{folder}/{path}")
    archive.write(root / "README.md", f"{folder}/README.md")
print(destination)
