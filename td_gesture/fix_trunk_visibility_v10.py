"""Bake the static paper, grass, and trunk into one reliable background TOP."""

from hashlib import sha256
from pathlib import Path
import os
import shutil
import subprocess
import tempfile

from PIL import Image

import flat_scene_v10 as project
import tune_flat_layout_v10 as toe_tools


ROOT = project.ROOT
TOE = project.PROJECT
BACKUP = ROOT / "Backup" / "手势交互_手势骨架.10_树干显示修复前_20261219.toe"
MEDIA = ROOT / "td_gesture" / "media"
APP = project.APP
POST = APP / "post"
OUTPUT_IMAGE = MEDIA / "background_paper_grass_trunk.png"
SIZE = (1280, 720)


def centered_layer(source, size, center):
    layer = Image.new("RGBA", SIZE, (0, 0, 0, 0))
    artwork = source.convert("RGBA").resize(size, Image.Resampling.LANCZOS)
    x = round(center[0] - size[0] / 2)
    y = round(center[1] - size[1] / 2)
    layer.paste(artwork, (x, y))
    return layer


def make_background(path):
    with Image.open(MEDIA / "paper_background.png") as paper:
        if paper.size != (2304, 1296):
            raise RuntimeError("Unexpected sketch-paper size")
        result = paper.convert("RGBA").resize(SIZE, Image.Resampling.LANCZOS)
    with Image.open(MEDIA / "grass_landscape.png") as grass:
        if grass.mode != "RGBA" or grass.size != (1672, 250):
            raise RuntimeError("Unexpected grass asset")
        result.alpha_composite(centered_layer(grass, (1152, 172), (640, 500)))
    with Image.open(MEDIA / "trunk.png") as trunk:
        if trunk.mode != "RGBA" or trunk.size != (1304, 1206):
            raise RuntimeError("Unexpected trunk asset")
        result.alpha_composite(centered_layer(trunk, (326, 302), (378, 446)))
    rgb = result.convert("RGB")
    # Check a known dark trunk pixel against its paper-only counterpart.
    if min(rgb.getpixel((378, 500))) >= 100:
        raise RuntimeError("The baked trunk is not visible at its center")
    rgb.save(path, format="PNG")


def patch(directory, toc):
    post = directory / POST
    background = POST / "background_flat"
    if (post / "background_flat.n").exists():
        raise RuntimeError("Flat background node already exists")
    project.node(directory, str(background), "TOP:moviefilein",
                 "paper grass and trunk", "-50 420 150 100")
    project.write(directory / (str(background) + ".parm"),
                  "?\nfile 17 \"\" \"project.folder + '/td_gesture/media/"
                  "background_paper_grass_trunk.png'\"\n?\n")
    selector = post / "background_select.parm"
    saved = project.read(selector)
    if saved.count("/project1/gesture_app/post/background_with_trunk") != 1:
        raise RuntimeError("Unexpected current background selector")
    project.write(selector, saved.replace("/project1/gesture_app/post/background_with_trunk",
                                          "/project1/gesture_app/post/background_flat"))
    lines = project.read(toc).splitlines()
    for suffix in (".n", ".parm"):
        entry = str(background).replace("\\", "/") + suffix
        if entry in lines:
            raise RuntimeError("Duplicate background entry")
        lines.append(entry)
    project.write(toc, "\n".join(lines) + "\n")


def main():
    if not TOE.is_file() or not BACKUP.is_file():
        raise FileNotFoundError("Current TOE and backup are required")
    original_hash = sha256(BACKUP.read_bytes()).digest()
    if sha256(TOE.read_bytes()).digest() != original_hash:
        raise RuntimeError("Current TOE changed after backup")
    with tempfile.TemporaryDirectory(prefix="td_trunk_fix_", dir=ROOT) as scratch_name:
        scratch = Path(scratch_name)
        image = scratch / OUTPUT_IMAGE.name
        make_background(image)
        if OUTPUT_IMAGE.exists() and sha256(OUTPUT_IMAGE.read_bytes()).digest() != sha256(image.read_bytes()).digest():
            raise RuntimeError("Existing baked background differs")
        work = scratch / "work.toe"
        shutil.copy2(BACKUP, work)
        directory = toe_tools.expand(work)
        audio_before = toe_tools.audio_hashes(directory)
        callback_before = toe_tools.payload(directory / APP / "track" / "callbacks.text")
        patch(directory, Path(str(work) + ".toc"))
        result = subprocess.run([str(project.COLLAPSER), work.name], cwd=scratch,
                                capture_output=True, text=True, errors="replace")
        if not work.is_file() or work.stat().st_size < 1000:
            raise RuntimeError("TOE collapse failed: " + result.stdout + result.stderr)
        verify = scratch / "verify.toe"
        shutil.copy2(work, verify)
        checked = toe_tools.expand(verify)
        post = checked / POST
        if "background_paper_grass_trunk.png" not in project.read(post / "background_flat.parm"):
            raise RuntimeError("Flat background file missing after round trip")
        if "/project1/gesture_app/post/background_flat" not in project.read(
                post / "background_select.parm"):
            raise RuntimeError("Flat background not selected after round trip")
        if toe_tools.audio_hashes(checked) != audio_before:
            raise RuntimeError("Audio network changed unexpectedly")
        if toe_tools.payload(checked / APP / "track" / "callbacks.text") != callback_before:
            raise RuntimeError("Interaction callback changed unexpectedly")
        if not OUTPUT_IMAGE.exists():
            shutil.copy2(image, OUTPUT_IMAGE)
        if sha256(OUTPUT_IMAGE.read_bytes()).digest() != sha256(image.read_bytes()).digest():
            raise RuntimeError("Baked background copy failed")
        if sha256(TOE.read_bytes()).digest() != original_hash:
            raise RuntimeError("TOE changed during build")
        staged = ROOT / "trunk_fix_staged.toe"
        try:
            shutil.copy2(work, staged)
            os.replace(staged, TOE)
        finally:
            staged.unlink(missing_ok=True)
    print("Updated:", TOE)
    print("Backup:", BACKUP)


if __name__ == "__main__":
    main()
