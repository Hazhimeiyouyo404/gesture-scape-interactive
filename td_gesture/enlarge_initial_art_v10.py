# -*- coding: utf-8 -*-
"""Enlarge the four initial artworks in the current v10 TouchDesigner project."""

from hashlib import sha256
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile


ROOT = Path(__file__).resolve().parent.parent
PROJECT = ROOT / "手势交互_手势骨架.10.toe"
BACKUP = ROOT / "Backup" / "手势交互_手势骨架.10_初始图像放大前_20261207.toe"
EXPANDER = Path(r"D:\工具\TouchDesigner\bin\toeexpand.exe")
COLLAPSER = Path(r"D:\工具\TouchDesigner\bin\toecollapse.exe")
SCENE = Path("project1/gesture_app/scene")
AUDIO = Path("project1/gesture_app/audio")
CALLBACK = Path("project1/gesture_app/track/callbacks.text")

# Width and height are multiplied by the same factor; gesture scale stays at 1.0.
SIZES = {
    "geo_square": (("0.9533", "1.43"), ("1.286955", "1.9305")),
    "geo_bar": (("1.45", "1.0875"), ("2.1025", "1.576875")),
    "geo_circle": (("1.12", "0.84"), ("1.4", "1.05")),
    "geo_triangle": (("1.0388", "0.87"), ("1.19462", "1.0005")),
}


def expand(toe):
    result = subprocess.run([str(EXPANDER), str(toe)], capture_output=True,
                            text=True, errors="replace")
    directory = Path(str(toe) + ".dir")
    if not directory.is_dir() or not Path(str(toe) + ".toc").is_file():
        raise RuntimeError("toeexpand failed: " + result.stdout + result.stderr)
    return directory


def snapshot(directory):
    return {path.relative_to(directory): sha256(path.read_bytes()).digest()
            for path in directory.rglob("*") if path.is_file()}


def check_sizes(directory, expected_index):
    for geo, sizes in SIZES.items():
        data = (directory / SCENE / geo / "image_plane.parm").read_text(
            encoding="utf-8")
        for axis, value in zip(("sizex", "sizey"), sizes[expected_index]):
            if len(re.findall(r"^" + axis + r" 0 " + re.escape(value) + r"$",
                              data, re.MULTILINE)) != 1:
                raise ValueError("Unexpected " + geo + "." + axis)


def patch(directory):
    check_sizes(directory, 0)
    for geo, (before, after) in SIZES.items():
        path = directory / SCENE / geo / "image_plane.parm"
        data = path.read_text(encoding="utf-8")
        for axis, old, new in zip(("sizex", "sizey"), before, after):
            data, count = re.subn(r"^" + axis + r" 0 " + re.escape(old) + r"$",
                                  axis + " 0 " + new, data, flags=re.MULTILINE)
            if count != 1:
                raise ValueError("Could not change " + geo + "." + axis)
        path.write_bytes(data.encode("utf-8"))
    check_sizes(directory, 1)


def verify_audio_and_tracking(original, modified):
    for path in (CALLBACK,):
        if (original / path).read_bytes() != (modified / path).read_bytes():
            raise ValueError("Tracking callback changed: " + str(path))
    original_audio = snapshot(original / AUDIO)
    modified_audio = snapshot(modified / AUDIO)
    if original_audio != modified_audio:
        raise ValueError("Audio network changed")


def main():
    if not PROJECT.is_file() or not EXPANDER.is_file() or not COLLAPSER.is_file():
        raise FileNotFoundError("Project or TouchDesigner CLI tool is missing")
    if BACKUP.exists():
        raise FileExistsError("Backup already exists: " + str(BACKUP))
    BACKUP.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(PROJECT, BACKUP)
    original_hash = sha256(BACKUP.read_bytes()).digest()
    if sha256(PROJECT.read_bytes()).digest() != original_hash:
        raise ValueError("Project changed while creating backup")

    with tempfile.TemporaryDirectory(prefix="td_initial_art_v10_") as scratch:
        scratch = Path(scratch)
        toe = scratch / "project.toe"
        shutil.copy2(BACKUP, toe)
        directory = expand(toe)
        before = snapshot(directory)
        patch(directory)
        after = snapshot(directory)
        expected = {SCENE / geo / "image_plane.parm" for geo in SIZES}
        changed = {path for path in before.keys() | after.keys()
                   if before.get(path) != after.get(path)}
        if changed != expected:
            raise ValueError("Unexpected expanded project edits: " + str(changed))

        result = subprocess.run([str(COLLAPSER), str(toe)], capture_output=True,
                                text=True, errors="replace")
        if not toe.is_file() or toe.stat().st_size < 1000:
            raise RuntimeError("toecollapse failed: " + result.stdout + result.stderr)

        reopened = scratch / "verify.toe"
        shutil.copy2(toe, reopened)
        verified = expand(reopened)
        check_sizes(verified, 1)
        verify_audio_and_tracking(directory, verified)

        if sha256(PROJECT.read_bytes()).digest() != original_hash:
            raise ValueError("Project changed before installation")
        with tempfile.NamedTemporaryFile(dir=ROOT, suffix=".toe", delete=False) as staged:
            staged_path = Path(staged.name)
        try:
            shutil.copy2(toe, staged_path)
            os.replace(staged_path, PROJECT)
        finally:
            staged_path.unlink(missing_ok=True)
    print("Backup:", BACKUP)
    print("Updated:", PROJECT)


if __name__ == "__main__":
    main()
