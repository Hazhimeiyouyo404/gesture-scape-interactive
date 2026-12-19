# -*- coding: utf-8 -*-
"""Prepare sketch artwork and install it in the current v10 TouchDesigner project."""

from hashlib import sha256
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

import numpy as np
from PIL import Image


ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "素材"
MEDIA = ROOT / "td_gesture" / "media"
PROJECT = ROOT / "手势交互_手势骨架.10.toe"
BACKUP = ROOT / "Backup" / "手势交互_手势骨架.10_速写素材替换前_20261207.toe"
EXPANDER = Path(r"D:\工具\TouchDesigner\bin\toeexpand.exe")
COLLAPSER = Path(r"D:\工具\TouchDesigner\bin\toecollapse.exe")
SCENE = Path("project1/gesture_app/scene")
POST = Path("project1/gesture_app/post")
FILES = {
    "image_sq": ("willow.png", "willow_transparent.png"),
    "image_ci": ("kite.png", "kites_sketch.png"),
    "image_ba": ("crowd.png", "crowd_sketch.png"),
    "image_paper": ("paper.png", "paper_sketch.png"),
}
OUTPUTS = tuple(MEDIA / new for _, new in FILES.values())


def replace_once(value, old, new, label):
    if value.count(old) != 1:
        raise ValueError("Unexpected %s: %d matches" % (label, value.count(old)))
    return value.replace(old, new, 1)


def prepare_willow():
    image = Image.open(SOURCE / "柳树.png").convert("RGBA")
    rgba = np.array(image)
    if rgba.shape[:2] != (1881, 1254):
        raise ValueError("Unexpected willow dimensions")
    alpha = rgba[:, :, 3]
    if np.count_nonzero(alpha[1770:1800]) != 0:
        raise ValueError("Willow artwork reaches watermark separator")
    rgba[1800:, :, 3] = 0
    rgba[rgba[:, :, 3] == 0, :3] = 0
    Image.fromarray(rgba, "RGBA").save(MEDIA / "willow_transparent.png", optimize=True)


def sketch_alpha(filename, output):
    rgb = np.asarray(Image.open(SOURCE / filename).convert("RGB"), dtype=np.uint8)
    if rgb.shape[:2] != (1728, 2304):
        raise ValueError("Unexpected sketch dimensions: " + filename)
    luminance = np.dot(rgb.astype(np.float32), [0.299, 0.587, 0.114])
    alpha = np.clip((250.0 - luminance) * 1.25, 0.0, 255.0).astype(np.uint8)
    alpha[alpha < 4] = 0
    # The faint generator watermark occupies the lower right, while the
    # descending kite strings in the same area are substantially darker.
    corner = alpha[1500:, 1700:]
    corner[corner < 35] = 0
    rgba = np.zeros((*alpha.shape, 4), dtype=np.uint8)
    rgba[:, :, 3] = alpha
    Image.fromarray(rgba, "RGBA").save(MEDIA / output, optimize=True)


def prepare_paper():
    image = Image.open(SOURCE / "速写纸.png").convert("RGB")
    if image.size != (2304, 1728):
        raise ValueError("Unexpected paper dimensions")
    # A slightly raised 16:9 crop excludes the watermark at the bottom right.
    image.crop((0, 160, 2304, 1456)).save(MEDIA / "paper_sketch.png", optimize=True)


def prepare_assets():
    existing = [path for path in OUTPUTS if path.exists()]
    if existing:
        raise FileExistsError("Output already exists: " + str(existing[0]))
    try:
        prepare_willow()
        sketch_alpha("风筝四个.png", "kites_sketch.png")
        sketch_alpha("人群速写.png", "crowd_sketch.png")
        prepare_paper()
        verify_assets()
    except Exception:
        for path in OUTPUTS:
            path.unlink(missing_ok=True)
        raise


def verify_assets():
    for name in ("willow_transparent.png", "kites_sketch.png", "crowd_sketch.png"):
        with Image.open(MEDIA / name) as image:
            if image.mode != "RGBA":
                raise ValueError(name + " lacks alpha")
            alpha = np.asarray(image.getchannel("A"))
            if alpha.max() != 255 or alpha.min() != 0:
                raise ValueError(name + " has an unexpected alpha range")
            if (alpha > 16).mean() > 0.50:
                raise ValueError(name + " still has an opaque background")
    with Image.open(MEDIA / "paper_sketch.png") as image:
        if image.size != (2304, 1296):
            raise ValueError("Paper does not cover 16:9")


def expand(toe):
    result = subprocess.run([str(EXPANDER), str(toe)], capture_output=True,
                            text=True, errors="replace")
    directory = Path(str(toe) + ".dir")
    if not directory.is_dir() or not Path(str(toe) + ".toc").is_file():
        raise RuntimeError("toeexpand failed: " + result.stdout + result.stderr)
    return directory


def patch_project(directory):
    for node, (old, new) in FILES.items():
        path = directory / SCENE / (node + ".parm")
        data = path.read_text(encoding="utf-8")
        data = replace_once(data, "/td_gesture/media/" + old,
                            "/td_gesture/media/" + new, node + " file")
        path.write_bytes(data.encode("utf-8"))

    planes = (("geo_circle", "sizey 0 1.36", "sizey 0 0.84"),
              ("geo_bar", "sizey 0 1.19", "sizey 0 1.0875"))
    for geo, old, new in planes:
        path = directory / SCENE / geo / "image_plane.parm"
        data = path.read_text(encoding="utf-8")
        path.write_bytes(replace_once(data, old, new, geo + " height").encode("utf-8"))

    render = directory / POST / "render.parm"
    data = render.read_text(encoding="utf-8")
    data = replace_once(data, "/project1/gesture_app/scene/geo_grass ", "", "render grass")
    render.write_bytes(data.encode("utf-8"))


def verify_project(directory):
    for node, (old, new) in FILES.items():
        data = (directory / SCENE / (node + ".parm")).read_text(encoding="utf-8")
        if "/td_gesture/media/" + new not in data or "/td_gesture/media/" + old in data:
            raise ValueError("Incorrect texture path: " + node)
    for geo, expected in (("geo_circle", "sizey 0 0.84"),
                          ("geo_bar", "sizey 0 1.0875")):
        data = (directory / SCENE / geo / "image_plane.parm").read_text(encoding="utf-8")
        if not re.search(r"^" + expected + r"$", data, re.MULTILINE):
            raise ValueError("Incorrect artwork aspect: " + geo)
    render = (directory / POST / "render.parm").read_text(encoding="utf-8")
    if "geo_grass" in render or "geo_square" not in render or "geo_bar" not in render:
        raise ValueError("Incorrect render geometry")


def main():
    if not PROJECT.is_file() or not BACKUP.is_file():
        raise FileNotFoundError("Project and its backup are required")
    if sha256(PROJECT.read_bytes()).digest() != sha256(BACKUP.read_bytes()).digest():
        raise ValueError("Project changed since the backup")
    prepare_assets()
    with tempfile.TemporaryDirectory(prefix="td_sketch_v10_") as scratch:
        toe = Path(scratch) / "project.toe"
        shutil.copy2(PROJECT, toe)
        directory = expand(toe)
        patch_project(directory)
        verify_project(directory)
        result = subprocess.run([str(COLLAPSER), str(toe)], capture_output=True,
                                text=True, errors="replace")
        if not toe.is_file() or toe.stat().st_size < 1000:
            raise RuntimeError("toecollapse failed: " + result.stdout + result.stderr)
        reopened = Path(scratch) / "verify.toe"
        shutil.copy2(toe, reopened)
        verify_project(expand(reopened))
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
