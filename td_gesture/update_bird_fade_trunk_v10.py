"""Patch the current v10 TOE with an in-place bird fade and textured trunk."""

from hashlib import sha256
from pathlib import Path
import os
import re
import shutil
import subprocess
import tempfile

from PIL import Image

import flat_scene_v10 as project
import tune_flat_layout_v10 as toe_tools
from replace_crowd_people_v10 import add_node, add_parm


ROOT = project.ROOT
TOE = project.PROJECT
BACKUP = ROOT / "Backup" / "手势交互_手势骨架.10_树干叶片排布修复前_20261215.toe"
SOURCE = ROOT / "素材" / "树干.png"
MEDIA = ROOT / "td_gesture" / "media" / "trunk.png"
APP = project.APP


def patch(directory, toc, image_size):
    app = directory / APP
    scene = app / "scene"
    callback = app / "track" / "callbacks.text"
    old_code = toe_tools.payload(callback)
    group_start = old_code.index('"""Flat circle groups driven by one pointing index finger."""')
    sky_start = old_code.index('"""Automatic clouds, cloud bursts, and a hand-scattered bird flock."""',
                               group_start)
    groups = project.read(project.HERE / "geometry_groups.py")
    updated = old_code[:group_start] + groups + "\n" + old_code[sky_start:]
    if updated != project.callback_code():
        raise RuntimeError("The saved callback differs outside the expected bird/TD sections")
    compile(updated, str(callback), "exec")
    project.set_callback(callback, updated)

    for index in range(1, 5):
        material = scene / ("mat_bird_%02d.parm" % index)
        old = project.read(material)
        expression = ("alpha 17 1 op('/project1/gesture_app/track/tracker')"
                      "['tr_alpha'][%d]\n" % (index - 1))
        if expression not in old:
            if old.count("alpha 0 1\n") != 1:
                raise RuntimeError("Unexpected bird material: " + material.name)
            project.write(material, old.replace("alpha 0 1\n", expression))

    plane = scene / "geo_trunk" / "trunk_plane.parm"
    old_plane = project.read(plane)
    if not re.search(r"^sizex 0 [-+0-9.eE]+$", old_plane, re.MULTILINE) or not re.search(
            r"^sizey 0 [-+0-9.eE]+$", old_plane, re.MULTILINE):
        raise RuntimeError("Unexpected saved trunk dimensions")
    height = 1.64
    width = height * image_size[0] / image_size[1]
    old_plane = re.sub(r"^sizex 0 [-+0-9.eE]+$", "sizex 0 %.6f" % width,
                       old_plane, count=1, flags=re.MULTILINE)
    old_plane = re.sub(r"^sizey 0 [-+0-9.eE]+$", "sizey 0 %.6f" % height,
                       old_plane, count=1, flags=re.MULTILINE)
    old_plane = re.sub(r"^texture 0 rowcol\n", "", old_plane, flags=re.MULTILINE)
    old_plane = old_plane.replace("cols 0 2\n", "cols 0 2\ntexture 0 rowcol\n", 1)
    project.write(plane, old_plane)
    trunk_geo = scene / "geo_trunk.parm"
    old_geo = project.read(trunk_geo)
    if "tx 0 -1.432\n" not in old_geo or not any(
            marker in old_geo for marker in ("ty 0 -0.500\n", "ty 0 -0.420\n")):
        raise RuntimeError("Unexpected saved trunk position")
    old_geo = old_geo.replace("ty 0 -0.500\n", "ty 0 -0.420\n")
    project.write(trunk_geo, old_geo)
    identity = "UT_DMatrix4 1 0 0 0 0 1 0 0 0 0 1 0 0 0 0 1\n"
    trunk_matrix = scene / "geo_trunk.gnode"
    project.write(trunk_matrix, "1\n" + identity * 4)
    project.write(scene / "mat_trunk.parm",
                  "?\ncolorr 0 1\ncolorg 0 1\ncolorb 0 1\nalpha 0 1\n"
                  "colormap 0 /project1/gesture_app/scene/image_trunk\n"
                  "blending 0 on\nsrcblend 0 one\ndestblend 0 omsa\n"
                  "depthwriting 0 off\ncullface 0 neither\n?\n")
    image = APP / "scene" / "image_trunk"
    added = []
    if not (directory / (str(image) + ".n")).is_file():
        add_node(directory, added, image, "TOP:moviefilein", "transparent trunk image",
                 "-640 -540 130 90")
    add_parm(directory, added, image,
             "?\nfile 17 \"\" \"project.folder + '/td_gesture/media/trunk.png'\"\n?\n")
    lines = project.read(toc).splitlines()
    additions = added + [str((APP / "scene" / "geo_trunk.gnode")).replace("\\", "/")]
    for name in additions:
        if name not in lines:
            lines.append(name)
    project.write(toc, "\n".join(lines) + "\n")


def main():
    if not TOE.is_file() or not BACKUP.is_file() or not SOURCE.is_file():
        raise FileNotFoundError("Current TOE, backup, and trunk source are required")
    initial = sha256(BACKUP.read_bytes()).digest()
    if sha256(TOE.read_bytes()).digest() != initial:
        raise RuntimeError("The current TOE changed after backup")
    with Image.open(SOURCE) as image:
        if image.mode != "RGBA" or image.getchannel("A").getextrema() != (0, 255):
            raise RuntimeError("Trunk source must be a transparent RGBA image")
        image_size = image.size
    media_hash = sha256(SOURCE.read_bytes()).digest()
    if MEDIA.exists() and sha256(MEDIA.read_bytes()).digest() != media_hash:
        raise RuntimeError("An existing trunk media file differs from the source")

    with tempfile.TemporaryDirectory(prefix="td_bird_fade_trunk_", dir=ROOT) as temp_name:
        temp = Path(temp_name)
        work = temp / "work.toe"
        shutil.copy2(BACKUP, work)
        directory = toe_tools.expand(work)
        before_audio = toe_tools.audio_hashes(directory)
        patch(directory, Path(str(work) + ".toc"), image_size)
        result = subprocess.run([str(project.COLLAPSER), work.name], cwd=temp,
                                capture_output=True, text=True, errors="replace")
        if not work.is_file() or work.stat().st_size < 1000:
            raise RuntimeError("TOE collapse failed: " + result.stdout + result.stderr)
        verify = temp / "verify.toe"
        shutil.copy2(work, verify)
        checked = toe_tools.expand(verify)
        scene = checked / APP / "scene"
        if toe_tools.payload(checked / APP / "track" / "callbacks.text") != project.callback_code():
            raise RuntimeError("Callback failed TOE round trip")
        if toe_tools.audio_hashes(checked) != before_audio:
            raise RuntimeError("Audio nodes changed unexpectedly")
        for index in range(1, 5):
            text = project.read(scene / ("mat_bird_%02d.parm" % index))
            if "['tr_alpha'][%d]" % (index - 1) not in text:
                raise RuntimeError("Bird fade material failed round trip")
        if "image_trunk" not in project.read(scene / "mat_trunk.parm"):
            raise RuntimeError("Trunk material failed round trip")
        if project.read(scene / "geo_trunk" / "trunk_plane.parm").count("texture 0 rowcol") != 1:
            raise RuntimeError("Trunk texture coordinates failed round trip")
        if not (scene / "image_trunk.parm").is_file():
            raise RuntimeError("Trunk image node failed round trip")
        matrix = scene / "geo_trunk.gnode"
        if not matrix.is_file() or len(matrix.read_text(encoding="utf-8").splitlines()) != 5:
            raise RuntimeError("Trunk geometry matrix failed round trip")
        canopy = project.read(scene / "geo_trunk" / "trunk_plane.parm")
        if "texture 0 rowcol" not in canopy:
            raise RuntimeError("Trunk texture coordinates failed round trip")
        if not MEDIA.exists():
            shutil.copy2(SOURCE, MEDIA)
        if sha256(MEDIA.read_bytes()).digest() != media_hash:
            raise RuntimeError("Trunk media copy failed verification")
        if sha256(TOE.read_bytes()).digest() != initial:
            raise RuntimeError("Current TOE changed while building")
        staged = ROOT / "bird_fade_trunk_staged.toe"
        try:
            shutil.copy2(work, staged)
            os.replace(staged, TOE)
        finally:
            staged.unlink(missing_ok=True)
    print("Updated:", TOE)
    print("Backup:", BACKUP)


if __name__ == "__main__":
    main()
