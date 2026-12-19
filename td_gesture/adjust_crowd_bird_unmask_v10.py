# -*- coding: utf-8 -*-
"""Resize crowd and bird artwork, and bypass the hand reveal in project 10."""

from hashlib import sha256
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

from enlarge_initial_art_v10 import expand, snapshot, verify_audio_and_tracking


ROOT = Path(__file__).resolve().parent.parent
PROJECT = ROOT / "手势交互_手势骨架.10.toe"
BACKUP = ROOT / "Backup" / "手势交互_手势骨架.10_人群鸟尺寸调整及遮罩移除前_20261207.toe"
COLLAPSER = Path(r"D:\工具\TouchDesigner\bin\toecollapse.exe")
SCENE = Path("project1/gesture_app/scene")
POST = Path("project1/gesture_app/post")
SIZES = {
    "geo_bar": (("2.1025", "1.576875"), ("2.523", "1.89225")),
    "geo_triangle": (("1.19462", "1.0005"), ("0.895965", "0.750375")),
}


def check_sizes(directory, version):
    for geo, sizes in SIZES.items():
        data = (directory / SCENE / geo / "image_plane.parm").read_text(
            encoding="utf-8")
        for axis, value in zip(("sizex", "sizey"), sizes[version]):
            if len(re.findall(r"^" + axis + r" 0 " + re.escape(value) + r"$",
                              data, re.MULTILINE)) != 1:
                raise ValueError("Unexpected " + geo + "." + axis)


def check_output(directory, masked):
    data = (directory / POST / "out.n").read_text(encoding="utf-8")
    expected = "0 \thand_reveal" if masked else "0 \tlayer_background"
    if data.count(expected) != 1:
        raise ValueError("Unexpected final output input")


def patch(directory):
    check_sizes(directory, 0)
    check_output(directory, True)
    for geo, (before, after) in SIZES.items():
        path = directory / SCENE / geo / "image_plane.parm"
        data = path.read_text(encoding="utf-8")
        for axis, old, new in zip(("sizex", "sizey"), before, after):
            data, count = re.subn(r"^" + axis + r" 0 " + re.escape(old) + r"$",
                                  axis + " 0 " + new, data, flags=re.MULTILINE)
            if count != 1:
                raise ValueError("Could not change " + geo + "." + axis)
        path.write_bytes(data.encode("utf-8"))

    path = directory / POST / "out.n"
    data = path.read_text(encoding="utf-8")
    data, count = re.subn(r"^0 \thand_reveal$", "0 \tlayer_background",
                          data, flags=re.MULTILINE)
    if count != 1:
        raise ValueError("Could not bypass hand reveal")
    path.write_bytes(data.encode("utf-8"))
    check_sizes(directory, 1)
    check_output(directory, False)


def changed_files(before, after):
    return {path for path in before.keys() | after.keys()
            if before.get(path) != after.get(path)}


def main():
    if not PROJECT.is_file() or not COLLAPSER.is_file():
        raise FileNotFoundError("Project or TouchDesigner CLI tool is missing")
    if BACKUP.exists():
        raise FileExistsError("Backup already exists: " + str(BACKUP))
    BACKUP.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(PROJECT, BACKUP)
    original_hash = sha256(BACKUP.read_bytes()).digest()
    if sha256(PROJECT.read_bytes()).digest() != original_hash:
        raise ValueError("Project changed while creating backup")

    with tempfile.TemporaryDirectory(prefix="td_crowd_bird_unmask_v10_") as scratch:
        scratch = Path(scratch)
        toe = scratch / "project.toe"
        shutil.copy2(BACKUP, toe)
        directory = expand(toe)
        before = snapshot(directory)
        patch(directory)
        expected = {SCENE / geo / "image_plane.parm" for geo in SIZES}
        expected.add(POST / "out.n")
        if changed_files(before, snapshot(directory)) != expected:
            raise ValueError("Unexpected expanded project edits")

        result = subprocess.run([str(COLLAPSER), str(toe)], capture_output=True,
                                text=True, errors="replace")
        if not toe.is_file() or toe.stat().st_size < 1000:
            raise RuntimeError("toecollapse failed: " + result.stdout + result.stderr)

        reopened = scratch / "verify.toe"
        shutil.copy2(toe, reopened)
        verified = expand(reopened)
        check_sizes(verified, 1)
        check_output(verified, False)
        verify_audio_and_tracking(directory, verified)
        if changed_files(before, snapshot(verified)) != expected:
            raise ValueError("Unexpected changes after reopening project")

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
