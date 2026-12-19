"""Install sketch paper and transparent grass in the v10 background TOP chain."""

from hashlib import sha256
from pathlib import Path
import os
import shutil
import subprocess
import tempfile

from PIL import Image

import flat_scene_v10 as project
import tune_flat_layout_v10 as toe_tools
from compose_trunk_top_v10 import write_top


ROOT = project.ROOT
TOE = project.PROJECT
BACKUP = ROOT / "Backup" / "手势交互_手势骨架.10_速写纸草地替换前_20261217.toe"
APP = project.APP
POST = APP / "post"
MEDIA = ROOT / "td_gesture" / "media"
PAPER = ROOT / "素材" / "速写纸.png"
GRASS = ROOT / "素材" / "草地.png"


def assets(temp):
    with Image.open(PAPER) as image:
        if image.mode != "RGB" or image.size != (2304, 1728):
            raise RuntimeError("Unexpected sketch paper image")
        paper = image.crop((0, 216, 2304, 1512))
        paper_path = temp / "paper_background.png"
        paper.save(paper_path)
    with Image.open(GRASS) as image:
        if image.mode != "RGBA" or image.size != (1672, 941):
            raise RuntimeError("Unexpected transparent grass image")
        # Crop transparent top/bottom margins without cutting the line work.
        grass = image.crop((0, 605, 1672, 855))
        grass_path = temp / "grass_landscape.png"
        grass.save(grass_path)
    return ((paper_path, MEDIA / paper_path.name),
            (grass_path, MEDIA / grass_path.name))


def movie(directory, name, media_name, description, tile):
    relative = POST / name
    project.node(directory, str(relative), "TOP:moviefilein", description, tile)
    project.write(directory / (str(relative) + ".parm"),
                  "?\nfile 17 \"\" \"project.folder + '/td_gesture/media/%s'\"\n?\n"
                  % media_name)
    return relative


def patch(directory, toc):
    post = directory / POST
    paper_file = movie(directory, "paper_file", "paper_background.png",
                       "sketch paper texture", "-850 450 130 90")
    paper_fit = POST / "paper_cover"
    write_top(directory, paper_fit, "TOP:fit", "paper fills full frame",
              "-620 450 130 90", ("paper_file",),
              "?\nfit 0 fitoutside\nbgcolora 0 1\noutputresolution 0 custom\n"
              "resolutionw 0 1280\nresolutionh 0 720\noutputaspect 0 resolution\n?\n")

    grass_file = movie(directory, "grass_file", "grass_landscape.png",
                       "transparent grass line drawing", "-850 230 130 90")
    grass_fit = POST / "grass_fit"
    write_top(directory, grass_fit, "TOP:fit", "fit transparent grass",
              "-620 230 130 90", ("grass_file",),
              "?\nfit 0 fitbest\nbgcolora 0 0\noutputresolution 0 custom\n"
              "resolutionw 0 1280\nresolutionh 0 720\noutputaspect 0 resolution\n?\n")
    grass_transform = POST / "grass_transform"
    write_top(directory, grass_transform, "TOP:transform", "grass in lower middle",
              "-400 230 130 90", ("grass_fit",),
              "?\nxord 0 srt\ntunit 0 pixels\ntx 0 0\nty 0 -140\nrotate 0 0\n"
              "sx 0 0.9\nsy 0 0.9\npunit 0 fraction\npx 0 0.5\npy 0 0.5\n"
              "bgcolora 0 0\noutputresolution 0 custom\n"
              "resolutionw 0 1280\nresolutionh 0 720\n?\n")
    grass_over_paper = POST / "grass_over_paper"
    write_top(directory, grass_over_paper, "TOP:over", "grass over paper",
              "-180 330 140 90", ("grass_transform", "paper_cover"),
              "?\nsize 0 input2\nprefit 0 fill\noutputresolution 0 custom\n"
              "resolutionw 0 1280\nresolutionh 0 720\n?\n")

    trunk_composite = post / "background_with_trunk.n"
    node = project.read(trunk_composite)
    if node.count("1 \tbackground_render") != 1:
        raise RuntimeError("Unexpected trunk background input")
    project.write(trunk_composite,
                  node.replace("1 \tbackground_render", "1 \tgrass_over_paper"))
    toc_lines = project.read(toc).splitlines()
    for relative in (paper_file, paper_fit, grass_file, grass_fit,
                     grass_transform, grass_over_paper):
        for suffix in (".n", ".parm"):
            name = str(relative).replace("\\", "/") + suffix
            if name in toc_lines:
                raise RuntimeError("Background node already exists: " + name)
            toc_lines.append(name)
    project.write(toc, "\n".join(toc_lines) + "\n")


def main():
    if not TOE.is_file() or not BACKUP.is_file() or not PAPER.is_file() or not GRASS.is_file():
        raise FileNotFoundError("Project, backup, paper, and grass sources are required")
    original_hash = sha256(BACKUP.read_bytes()).digest()
    if sha256(TOE.read_bytes()).digest() != original_hash:
        raise RuntimeError("Current TOE changed after backup")
    with tempfile.TemporaryDirectory(prefix="td_paper_grass_", dir=ROOT) as temp_name:
        temp = Path(temp_name)
        prepared = assets(temp)
        for staged, target in prepared:
            if target.exists() and sha256(staged.read_bytes()).digest() != sha256(target.read_bytes()).digest():
                raise RuntimeError("Existing media file differs: " + target.name)
        work = temp / "work.toe"
        shutil.copy2(BACKUP, work)
        directory = toe_tools.expand(work)
        before_audio = toe_tools.audio_hashes(directory)
        patch(directory, Path(str(work) + ".toc"))
        result = subprocess.run([str(project.COLLAPSER), work.name], cwd=temp,
                                capture_output=True, text=True, errors="replace")
        if not work.is_file() or work.stat().st_size < 1000:
            raise RuntimeError("TOE collapse failed: " + result.stdout + result.stderr)
        verify = temp / "verify.toe"
        shutil.copy2(work, verify)
        checked = toe_tools.expand(verify)
        post = checked / POST
        if toe_tools.audio_hashes(checked) != before_audio:
            raise RuntimeError("Audio nodes changed unexpectedly")
        if toe_tools.payload(checked / APP / "track" / "callbacks.text") != project.callback_code():
            raise RuntimeError("Tracker callback changed unexpectedly")
        for name in ("paper_file", "paper_cover", "grass_file", "grass_fit",
                     "grass_transform", "grass_over_paper"):
            if not (post / (name + ".n")).is_file():
                raise RuntimeError("Background node failed round trip: " + name)
        if "1 \tgrass_over_paper" not in project.read(post / "background_with_trunk.n"):
            raise RuntimeError("Trunk background input failed round trip")
        if "1 \tpaper_cover" not in project.read(post / "grass_over_paper.n"):
            raise RuntimeError("Grass background input failed round trip")
        if "/post/background_with_trunk" not in project.read(post / "background_select.parm"):
            raise RuntimeError("Final background selector changed")
        for staged, target in prepared:
            if not target.exists():
                shutil.copy2(staged, target)
            if sha256(staged.read_bytes()).digest() != sha256(target.read_bytes()).digest():
                raise RuntimeError("Media copy failed: " + target.name)
        if sha256(TOE.read_bytes()).digest() != original_hash:
            raise RuntimeError("TOE changed during build")
        staged_toe = ROOT / "paper_grass_staged.toe"
        try:
            shutil.copy2(work, staged_toe)
            os.replace(staged_toe, TOE)
        finally:
            staged_toe.unlink(missing_ok=True)
    print("Updated:", TOE)
    print("Backup:", BACKUP)


if __name__ == "__main__":
    main()
