# -*- coding: utf-8 -*-
"""Replace tree and bird textures in the backed-up v10 project."""

from hashlib import sha256
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from PIL import Image


ROOT = Path(__file__).resolve().parent.parent
PROJECT = ROOT / "手势交互_手势骨架.10.toe"
BACKUP = ROOT / "Backup" / "手势交互_手势骨架.10_柳树麻雀替换前_20261207.toe"
MEDIA = ROOT / "td_gesture" / "media"
EXPANDER = Path(r"D:\工具\TouchDesigner\bin\toeexpand.exe")
COLLAPSER = Path(r"D:\工具\TouchDesigner\bin\toecollapse.exe")
SCENE = Path("project1/gesture_app/scene")
ARTWORK = {
    "sq": ("tree.png", "willow.png", "geo_square", "1.25", "1.43"),
    "tr": ("bird.png", "sparrow.png", "geo_triangle", "0.82", "0.87"),
}


def replace_once(data, old, new, label):
    if data.count(old) != 1:
        raise ValueError("Unexpected " + label + ": " + str(data.count(old)))
    return data.replace(old, new, 1)


def expand(toe):
    result = subprocess.run([str(EXPANDER), str(toe)], capture_output=True,
                            text=True, errors="replace")
    directory = Path(str(toe) + ".dir")
    if not directory.is_dir() or not Path(str(toe) + ".toc").is_file():
        raise RuntimeError("toeexpand failed: " + result.stdout + result.stderr)
    return directory


def width_for(image_path, height):
    with Image.open(image_path) as image:
        if image.mode != "RGBA":
            raise ValueError("Expected transparent artwork: " + str(image_path))
        if image.getbbox() is None:
            raise ValueError("Artwork is entirely transparent: " + str(image_path))
        return "%.4f" % (float(height) * image.width / image.height)


def patch(directory):
    for key, (previous, new, geo, old_width, height) in ARTWORK.items():
        texture = directory / SCENE / ("image_" + key + ".parm")
        data = texture.read_text(encoding="utf-8")
        data = replace_once(data, "/td_gesture/media/" + previous,
                            "/td_gesture/media/" + new,
                            "texture path " + key)
        texture.write_bytes(data.encode("utf-8"))

        plane = directory / SCENE / geo / "image_plane.parm"
        data = plane.read_text(encoding="utf-8")
        width = width_for(MEDIA / new, height)
        data = replace_once(data, "sizex 0 " + old_width + "\n",
                            "sizex 0 " + width + "\n", "plane width " + key)
        if "sizey 0 " + height + "\n" not in data:
            raise ValueError("Unexpected plane height " + key)
        plane.write_bytes(data.encode("utf-8"))


def verify(directory):
    for key, (previous, new, geo, _, height) in ARTWORK.items():
        texture = (directory / SCENE / ("image_" + key + ".parm")).read_text(encoding="utf-8")
        plane = (directory / SCENE / geo / "image_plane.parm").read_text(encoding="utf-8")
        if ("/td_gesture/media/" + new) not in texture or ("/td_gesture/media/" + previous) in texture:
            raise ValueError("Texture path incorrect: " + key)
        if "sizex 0 " + width_for(MEDIA / new, height) + "\n" not in plane:
            raise ValueError("Artwork aspect ratio incorrect: " + key)


def main():
    if not PROJECT.is_file() or not BACKUP.is_file():
        raise FileNotFoundError("Project and backup are required")
    if sha256(PROJECT.read_bytes()).digest() != sha256(BACKUP.read_bytes()).digest():
        raise ValueError("Project changed after backup")
    for _, new, _, _, _ in ARTWORK.values():
        if not (MEDIA / new).is_file():
            raise FileNotFoundError(MEDIA / new)

    with tempfile.TemporaryDirectory(prefix="td_replace_art_v10_") as scratch:
        toe = Path(scratch) / "project.toe"
        shutil.copy2(PROJECT, toe)
        directory = expand(toe)
        patch(directory)
        verify(directory)
        result = subprocess.run([str(COLLAPSER), str(toe)], capture_output=True,
                                text=True, errors="replace")
        if not toe.is_file() or toe.stat().st_size < 1000:
            raise RuntimeError("toecollapse failed: " + result.stdout + result.stderr)
        check = Path(scratch) / "verify.toe"
        shutil.copy2(toe, check)
        verify(expand(check))

        with tempfile.NamedTemporaryFile(dir=ROOT, suffix=".toe", delete=False) as staged:
            staged_path = Path(staged.name)
        try:
            shutil.copy2(toe, staged_path)
            os.replace(staged_path, PROJECT)
        finally:
            staged_path.unlink(missing_ok=True)
    print("Updated", PROJECT)


if __name__ == "__main__":
    main()
