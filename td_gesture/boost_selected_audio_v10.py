# -*- coding: utf-8 -*-
"""Increase bird, tree/leaves, and wind audio in-place in version 10."""

from hashlib import sha256
from pathlib import Path
import shutil
import subprocess
import tempfile


ROOT = Path(__file__).resolve().parent.parent
PROJECT = ROOT / "手势交互_手势骨架.10.toe"
BACKUP = ROOT / "Backup" / "手势交互_手势骨架.10_鸟树风增益调整前_20261204.toe"
EXPANDER = Path(r"D:\工具\TouchDesigner\bin\toeexpand.exe")
COLLAPSER = Path(r"D:\工具\TouchDesigner\bin\toecollapse.exe")
APP = "project1/gesture_app"
BOOSTED = ("sq", "ci", "tr")


def replace_once(data, old, new, label):
    if data.count(old) != 1:
        raise ValueError("Expected one %s occurrence, found %d" %
                         (label, data.count(old)))
    return data.replace(old, new)


def main():
    if not PROJECT.is_file() or not BACKUP.is_file():
        raise FileNotFoundError("Version 10 and verified backup are required")
    if sha256(PROJECT.read_bytes()).digest() != sha256(BACKUP.read_bytes()).digest():
        raise ValueError("Version 10 changed after the backup was made")

    with tempfile.TemporaryDirectory(prefix="td_gesture_selected_audio_") as temp:
        toe = Path(temp) / "project.toe"
        shutil.copy2(PROJECT, toe)
        subprocess.run([str(EXPANDER), str(toe)], check=False)
        directory = Path(str(toe) + ".dir")
        toc = Path(str(toe) + ".toc")
        if not directory.is_dir() or not toc.is_file():
            raise RuntimeError("toeexpand failed")

        for key in BOOSTED:
            parm = directory / APP / "audio" / ("audio_" + key + ".parm")
            raw = parm.read_bytes()
            old = ("volume 17 1 op('/project1/gesture_app/track/tracker')['"
                   + key + "_gain'][0]").encode("ascii")
            new = ("volume 17 1 min(0.85, op('/project1/gesture_app/track/tracker')['"
                   + key + "_gain'][0] * 1.5)").encode("ascii")
            parm.write_bytes(replace_once(raw, old, new, key + " audio gain"))

        subprocess.run([str(COLLAPSER), str(toe)], check=False)
        if not toe.is_file() or toe.stat().st_size < 1000:
            raise RuntimeError("toecollapse failed")
        shutil.copy2(toe, PROJECT)
    print("Updated", PROJECT, PROJECT.stat().st_size)


if __name__ == "__main__":
    main()
