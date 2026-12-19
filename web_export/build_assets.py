"""Copy the current TouchDesigner artwork and numeric layout into the web export."""
from pathlib import Path
import json
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "td_gesture"
DEST = Path(__file__).resolve().parent
sys.path.insert(0, str(SOURCE))
import geometry_groups as groups  # noqa: E402

assets = DEST / "assets"
assets.mkdir(exist_ok=True)
names = ["background_paper_grass_trunk_raised.png", "leaves.mp3", "wind.mp3",
         "birds.mp3", "crowd.mp3"]
for prefix, count in (("leaf", 5), ("crowd_person", 9), ("bird", 4), ("cloud", 4)):
    names.extend(f"{prefix}_{i:02d}.png" for i in range(1, count + 1))
for name in names:
    shutil.copy2(SOURCE / "media" / name, assets / name)
shutil.copy2(SOURCE / "models" / "gesture_recognizer.task", assets / "gesture_recognizer.task")
config = {
    "groups": groups.GROUPS,
    "leafAssets": groups.LEAF_ASSETS,
    "crowdAssets": groups.CROWD_ASSETS,
    "leafImageSizes": groups.LEAF_IMAGE_SIZES,
    "crowdImageSizes": groups.CROWD_IMAGE_SIZES,
    "birdWidths": groups.BIRD_WIDTHS,
    "birdImageSizes": groups.BIRD_IMAGE_SIZES,
    "cloudImageSizes": groups.CLOUD_IMAGE_SIZES,
    "crowdBounds": groups.CROWD_BOUNDS,
}
(DEST / "config.json").write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")
print(f"Copied {len(names) + 1} assets to {assets}")
