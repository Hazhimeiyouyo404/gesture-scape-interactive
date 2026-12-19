# -*- coding: utf-8 -*-
"""Set minimum-size track gain to zero in project version 10."""

from hashlib import sha256
from pathlib import Path
import shutil
import subprocess
import tempfile


ROOT = Path(__file__).resolve().parent.parent
PROJECT = ROOT / "手势交互_手势骨架.10.toe"
BACKUP = ROOT / "Backup" / "手势交互_手势骨架.10_音量下限设零前_20261204.toe"
EXPANDER = Path(r"D:\工具\TouchDesigner\bin\toeexpand.exe")
COLLAPSER = Path(r"D:\工具\TouchDesigner\bin\toecollapse.exe")
CALLBACK = Path("project1/gesture_app/track/callbacks.text")


def replace_once(data, old, new, label):
    if data.count(old) != 1:
        raise ValueError("Expected one %s occurrence, found %d" %
                         (label, data.count(old)))
    return data.replace(old, new)


def main():
    if not PROJECT.is_file() or not BACKUP.is_file():
        raise FileNotFoundError("Project 10 and its backup are required")
    if sha256(PROJECT.read_bytes()).digest() != sha256(BACKUP.read_bytes()).digest():
        raise ValueError("Project 10 changed after the backup was made")

    with tempfile.TemporaryDirectory(prefix="td_gesture_audio_floor_") as temp:
        toe = Path(temp) / "project.toe"
        shutil.copy2(PROJECT, toe)
        subprocess.run([str(EXPANDER), str(toe)], check=False)
        directory = Path(str(toe) + ".dir")
        toc = Path(str(toe) + ".toc")
        if not directory.is_dir() or not toc.is_file():
            raise RuntimeError("toeexpand failed")

        path = directory / CALLBACK
        raw = path.read_bytes()
        if len(raw) < 27 or raw[:3] != b"2\n*":
            raise ValueError("Unexpected callbacks DAT header")
        if int.from_bytes(raw[23:27], "big") != len(raw) - 27:
            raise ValueError("Callbacks DAT length mismatch")
        code = raw[27:].decode("utf-8")
        for old, new in (
            ("AUDIO_GAIN_MIN = 0.06", "AUDIO_GAIN_MIN = 0.0"),
            ("AUDIO_GAIN_LINEAR = 0.58", "AUDIO_GAIN_LINEAR = 0.87"),
            ("AUDIO_GAIN_QUADRATIC = 0.235", "AUDIO_GAIN_QUADRATIC = -0.095"),
        ):
            code = replace_once(code, old, new, "embedded gain curve")
        compile(code, str(path), "exec")
        payload = code.encode("utf-8")
        path.write_bytes(raw[:23] + len(payload).to_bytes(4, "big") + payload)

        subprocess.run([str(COLLAPSER), str(toe)], check=False)
        if not toe.is_file() or toe.stat().st_size < 1000:
            raise RuntimeError("toecollapse failed")
        shutil.copy2(toe, PROJECT)
    print("Updated", PROJECT, PROJECT.stat().st_size)


if __name__ == "__main__":
    main()
