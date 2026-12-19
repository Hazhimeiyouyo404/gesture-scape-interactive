# -*- coding: utf-8 -*-
"""Correct the background file extension in the saved gesture project."""

from hashlib import sha256
from pathlib import Path
import shutil
import subprocess
import tempfile


ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "手势交互_手势骨架.6.toe"
BACKUP = ROOT / "Backup" / "手势交互_手势骨架.6_背景修复前_20261204.toe"
OUTPUT = ROOT / "手势交互_手势骨架.7.toe"
ORIGINAL_IMAGE = ROOT / "素材" / "背景.jpeg"
MEDIA_IMAGE = ROOT / "td_gesture" / "media" / "paper.png"
EXPANDER = Path(r"D:\工具\TouchDesigner\bin\toeexpand.exe")
COLLAPSER = Path(r"D:\工具\TouchDesigner\bin\toecollapse.exe")


def digest(path):
    return sha256(path.read_bytes()).digest()


def replace_once(data, old, new, label):
    if data.count(old) != 1:
        raise ValueError("Expected exactly one %s reference" % label)
    return data.replace(old, new)


def main():
    if OUTPUT.exists():
        raise FileExistsError(OUTPUT)
    if not SOURCE.is_file() or not BACKUP.is_file():
        raise FileNotFoundError("Source project and verified backup are required")
    if digest(SOURCE) != digest(BACKUP):
        raise ValueError("Source project changed after backup")
    if ORIGINAL_IMAGE.read_bytes()[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("Background image is no longer PNG data")
    if MEDIA_IMAGE.exists():
        if digest(MEDIA_IMAGE) != digest(ORIGINAL_IMAGE):
            raise ValueError("Existing paper.png differs from the source asset")
    else:
        shutil.copyfile(ORIGINAL_IMAGE, MEDIA_IMAGE)
    if digest(MEDIA_IMAGE) != digest(ORIGINAL_IMAGE):
        raise ValueError("Background copy failed integrity check")

    with tempfile.TemporaryDirectory(prefix="td_gesture_background_") as temp:
        toe = Path(temp) / "project.toe"
        shutil.copy2(SOURCE, toe)
        subprocess.run([str(EXPANDER), str(toe)], check=False)
        directory = Path(str(toe) + ".dir")
        toc = Path(str(toe) + ".toc")
        if not directory.is_dir() or not toc.is_file():
            raise RuntimeError("toeexpand failed")

        image_parm = directory / "project1/gesture_app/scene/image_paper.parm"
        old = image_parm.read_bytes()
        new = replace_once(old, b"paper.jpeg", b"paper.png", "paper texture")
        image_parm.write_bytes(new)

        image_node = directory / "project1/gesture_app/scene/image_paper.n"
        image_node.write_bytes(replace_once(
            image_node.read_bytes(), b"paper.jpeg", b"paper.png", "paper node label"))

        diagnostic = directory / "project1/gesture_app/diagnose_layers.text"
        raw = diagnostic.read_bytes()
        if len(raw) < 27 or int.from_bytes(raw[23:27], "big") != len(raw) - 27:
            raise ValueError("Unexpected diagnostic DAT format")
        code = raw[27:].decode("utf-8")
        code = code.replace(
            "=== Gesture image and render diagnostics ===",
            "=== Gesture image and render diagnostics v7 ===",
        )
        marker = "paper = op(BASE + '/scene/geo_paper/image_plane')"
        extra = (
            "source = op(BASE + '/scene/image_paper')\n"
            "decoded = (source.width, source.height) if source else None\n"
            "print('background decoded size', decoded, 'expected', (1329, 1774))\n"
            "print('background decode OK', decoded == (1329, 1774))\n"
        )
        if code.count(marker) != 1:
            raise ValueError("Unexpected diagnostic code")
        code = code.replace(marker, extra + marker)
        compile(code, str(diagnostic), "exec")
        payload = code.encode("utf-8")
        diagnostic.write_bytes(raw[:23] + len(payload).to_bytes(4, "big") + payload)

        variables = directory / "local/set_variables.table"
        variables.write_bytes(replace_once(
            variables.read_bytes(), SOURCE.name.encode("utf-8"),
            OUTPUT.name.encode("utf-8"), "project name"))

        subprocess.run([str(COLLAPSER), str(toe)], check=False)
        if not toe.is_file() or toe.stat().st_size < 1000:
            raise RuntimeError("toecollapse failed")
        shutil.copy2(toe, OUTPUT)
    print("Saved", OUTPUT, OUTPUT.stat().st_size)


if __name__ == "__main__":
    main()
