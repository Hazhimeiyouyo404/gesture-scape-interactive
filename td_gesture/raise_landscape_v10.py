"""Raise the baked grass and trunk together with the interactive leaves."""

from hashlib import sha256
from pathlib import Path
import os
import shutil
import subprocess
import tempfile

from PIL import Image

import flat_scene_v10 as project
import tune_flat_layout_v10 as toe_tools
from fix_trunk_visibility_v10 import centered_layer


ROOT = project.ROOT
TOE = project.PROJECT
BACKUP = ROOT / "Backup" / "手势交互_手势骨架.10_草地树木上移前_20261219.toe"
MEDIA = ROOT / "td_gesture" / "media"
OUTPUT_IMAGE = MEDIA / "background_paper_grass_trunk_raised.png"
OLD_IMAGE_NAME = "background_paper_grass_trunk.png"
APP = project.APP
RAISE_PX = 150


def make_background(output):
    with Image.open(MEDIA / "paper_background.png") as paper:
        result = paper.convert("RGBA").resize((1280, 720), Image.Resampling.LANCZOS)
    with Image.open(MEDIA / "grass_landscape.png") as grass:
        result.alpha_composite(centered_layer(grass, (1152, 172),
                                              (640, 500 - RAISE_PX)))
    with Image.open(MEDIA / "trunk.png") as trunk:
        result.alpha_composite(centered_layer(trunk, (326, 302),
                                              (378, 446 - RAISE_PX)))
    result.convert("RGB").save(output)


def patch(directory):
    callback = directory / APP / "track" / "callbacks.text"
    old_code = toe_tools.payload(callback)
    start = old_code.index('"""Flat circle groups driven by one pointing index finger."""')
    end = old_code.index('"""Automatic clouds, cloud bursts, and a hand-scattered bird flock."""', start)
    groups = project.read(project.HERE / "geometry_groups.py")
    code = old_code[:start] + groups + "\n" + old_code[end:]
    if code != project.callback_code():
        raise RuntimeError("Saved callback differs beyond the group controller")
    compile(code, str(callback), "exec")
    project.set_callback(callback, code)

    file_parm = directory / APP / "post" / "background_flat.parm"
    content = project.read(file_parm)
    if content.count(OLD_IMAGE_NAME) != 1:
        raise RuntimeError("Unexpected saved background image path")
    project.write(file_parm, content.replace(OLD_IMAGE_NAME, OUTPUT_IMAGE.name))


def main():
    if not TOE.is_file() or not BACKUP.is_file():
        raise FileNotFoundError("Current TOE and backup are required")
    original = sha256(BACKUP.read_bytes()).digest()
    if sha256(TOE.read_bytes()).digest() != original:
        raise RuntimeError("Current TOE changed since backup")
    with tempfile.TemporaryDirectory(prefix="td_raise_landscape_", dir=ROOT) as scratch_name:
        scratch = Path(scratch_name)
        artwork = scratch / OUTPUT_IMAGE.name
        make_background(artwork)
        with Image.open(artwork) as image:
            if image.size != (1280, 720):
                raise RuntimeError("Background dimensions changed")
            if min(image.getpixel((378, 350))) >= 100:
                raise RuntimeError("Raised trunk is not visible in the new background")
        if OUTPUT_IMAGE.exists() and sha256(OUTPUT_IMAGE.read_bytes()).digest() != sha256(artwork.read_bytes()).digest():
            raise RuntimeError("Existing raised background differs")
        work = scratch / "work.toe"
        shutil.copy2(BACKUP, work)
        directory = toe_tools.expand(work)
        audio_before = toe_tools.audio_hashes(directory)
        patch(directory)
        result = subprocess.run([str(project.COLLAPSER), work.name], cwd=scratch,
                                capture_output=True, text=True, errors="replace")
        if not work.is_file() or work.stat().st_size < 1000:
            raise RuntimeError("TOE collapse failed: " + result.stdout + result.stderr)
        verify = scratch / "verify.toe"
        shutil.copy2(work, verify)
        checked = toe_tools.expand(verify)
        if toe_tools.payload(checked / APP / "track" / "callbacks.text") != project.callback_code():
            raise RuntimeError("Callback failed TOE round trip")
        if OUTPUT_IMAGE.name not in project.read(checked / APP / "post" / "background_flat.parm"):
            raise RuntimeError("Raised background path failed TOE round trip")
        if toe_tools.audio_hashes(checked) != audio_before:
            raise RuntimeError("Audio nodes changed unexpectedly")
        if not OUTPUT_IMAGE.exists():
            shutil.copy2(artwork, OUTPUT_IMAGE)
        if sha256(OUTPUT_IMAGE.read_bytes()).digest() != sha256(artwork.read_bytes()).digest():
            raise RuntimeError("Raised background copy failed")
        if sha256(TOE.read_bytes()).digest() != original:
            raise RuntimeError("Current TOE changed during build")
        staged = ROOT / "raised_landscape_staged.toe"
        try:
            shutil.copy2(work, staged)
            os.replace(staged, TOE)
        finally:
            staged.unlink(missing_ok=True)
    print("Updated:", TOE)
    print("Backup:", BACKUP)


if __name__ == "__main__":
    main()
