"""Replace the 18 tree discs with five reusable transparent leaf drawings."""

from hashlib import sha256
from pathlib import Path
import os
import shutil
import subprocess
import tempfile

import numpy as np
from PIL import Image

import flat_scene_v10 as project
import tune_flat_layout_v10 as toe_tools
from replace_crowd_people_v10 import add_node, add_parm


ROOT = project.ROOT
TOE = project.PROJECT
BACKUP = ROOT / "Backup" / "手势交互_手势骨架.10_叶片替换前_20261211.toe"
SOURCE = ROOT / "素材" / "叶片"
MEDIA = ROOT / "td_gesture" / "media"
APP = project.APP
GEOMETRIES = tuple("geo_leaf_%02d" % i for i in range(1, 19))
LEAF_ASSETS = (1, 3, 5, 2, 4, 1, 4, 2, 5, 3, 2, 5, 1, 4, 3, 5, 2, 1)
LEAF_SIZES = ((620, 1073), (450, 1083), (413, 1072),
              (523, 1083), (472, 1078))


def leaf_image(source):
    with Image.open(source) as image:
        if image.mode != "RGB" or image.size != (1254, 1254):
            raise RuntimeError("Unexpected source leaf dimensions or mode: " + source.name)
        pixels = np.asarray(image, dtype=np.float32)
    # White paper disappears; gray edge pixels become partial alpha. The
    # visible drawing remains black, matching the source linework.
    grayscale = pixels.mean(axis=2)
    alpha = np.clip((250.0 - grayscale) / 180.0, 0.0, 1.0)
    rgba = np.zeros((1254, 1254, 4), dtype=np.uint8)
    rgba[:, :, 3] = np.rint(alpha * 255.0).astype(np.uint8)
    box = Image.fromarray(rgba[:, :, 3], "L").getbbox()
    if box is None:
        raise RuntimeError("No visible linework in " + source.name)
    pad = 12
    x0, y0, x1, y1 = box
    leaf = Image.fromarray(rgba, "RGBA").crop((x0 - pad, y0 - pad,
                                                 x1 + pad, y1 + pad))
    return leaf


def patch(directory, toc):
    callback = directory / APP / "track" / "callbacks.text"
    old_code = toe_tools.payload(callback)
    start = old_code.index('"""Flat circle groups driven by one pointing index finger."""')
    end = old_code.index("\nimport os\nimport shutil\nimport time\n", start)
    new_code = old_code[:start] + project.read(project.HERE / "geometry_groups.py") + old_code[end:]
    if new_code != project.callback_code():
        raise RuntimeError("Saved callback differs outside the group logic")
    compile(new_code, str(callback), "exec")
    project.set_callback(callback, new_code)

    render = directory / APP / "post" / "render.parm"
    old_render = project.read(render)
    old_geo = "/project1/gesture_app/scene/geo_square"
    if old_render.count(old_geo) != 1:
        raise RuntimeError("Unexpected tree geometry in render")
    render_geos = " ".join("/project1/gesture_app/scene/" + name for name in GEOMETRIES)
    project.write(render, old_render.replace(old_geo, render_geos))

    scene = APP / "scene"
    added = []
    for i in range(1, 6):
        image = scene / ("image_leaf_%02d" % i)
        material = scene / ("mat_leaf_%02d" % i)
        add_node(directory, added, image, "TOP:moviefilein", "leaf %02d" % i,
                 "-620 %d 130 90" % (380 - i * 110))
        add_parm(directory, added, image,
                 "?\nfile 17 \"\" \"project.folder + '/td_gesture/media/leaf_%02d.png'\"\n?\n" % i)
        add_node(directory, added, material, "MAT:constant", "black leaf linework %02d" % i,
                 "-390 %d 130 90" % (380 - i * 110))
        add_parm(directory, added, material,
                 "?\ncolorr 0 1\ncolorg 0 1\ncolorb 0 1\nalpha 0 1\n"
                 "colormap 0 /project1/gesture_app/scene/image_leaf_%02d\n"
                 "blending 0 on\nsrcblend 0 one\ndestblend 0 omsa\n"
                 "depthwriting 0 off\ncullface 0 neither\n?\n" % i)

    for slot, asset in enumerate(LEAF_ASSETS):
        geo = scene / GEOMETRIES[slot]
        plane = geo / "image_plane"
        add_node(directory, added, geo, "COMP:geo", "tree leaf %02d" % (slot + 1),
                 "730 %d 150 100" % (-700 - slot * 100))
        add_node(directory, added, plane, "SOP:grid", "transparent leaf plane",
                 "0 0 130 90")
        add_parm(directory, added, plane,
                 "?\norient 0 xy\nsizex 0 1\nsizey 0 1\nrows 0 2\ncols 0 2\n"
                 "texture 0 rowcol\n?\n")
        tracker = "/project1/gesture_app/track/tracker"
        def channel(name, default):
            return "%s 17 %s op('%s')['sq_%s'][%d]\n" % (
                name, default, tracker, name, slot)
        add_parm(directory, added, geo,
                 "?\n" + channel("tx", 0) + channel("ty", 0) +
                 channel("tz", -0.55) + "rx 0 0\nry 0 0\nrz 0 0\n" +
                 channel("sx", 0.2) + channel("sy", 0.34) + "sz 0 1\n" +
                 "material 0 /project1/gesture_app/scene/mat_leaf_%02d\n"
                 "drawpriority 0 2\n?\n" % asset)
        identity = "UT_DMatrix4 1 0 0 0 0 1 0 0 0 0 1 0 0 0 0 1\n"
        project.write(directory / (str(geo) + ".gnode"), "1\n" + identity * 4)
        added.append(str(geo).replace("\\", "/") + ".gnode")

    existing = toc.read_text(encoding="utf-8").splitlines()
    if any(name in existing for name in added):
        raise RuntimeError("One or more leaf nodes already exist")
    project.write(toc, "\n".join(existing + added) + "\n")


def main():
    sources = tuple(SOURCE / ("%d.png" % i) for i in range(1, 6))
    if not TOE.is_file() or not BACKUP.is_file() or not all(p.is_file() for p in sources):
        raise FileNotFoundError("Current TOE, backup, or leaf source is missing")
    original_hash = sha256(BACKUP.read_bytes()).digest()
    if sha256(TOE.read_bytes()).digest() != original_hash:
        raise RuntimeError("TOE changed since backup; refusing overwrite")

    with tempfile.TemporaryDirectory(prefix="td_leaf_replace_", dir=ROOT) as temp_name:
        temp = Path(temp_name)
        prepared = []
        for i, source in enumerate(sources, 1):
            image = leaf_image(source)
            if image.size != LEAF_SIZES[i - 1]:
                raise RuntimeError("Unexpected processed leaf dimensions: %s %s" %
                                   (source.name, image.size))
            filename = "leaf_%02d.png" % i
            staged = temp / filename
            image.save(staged)
            destination = MEDIA / filename
            if destination.exists() and sha256(destination.read_bytes()).digest() != sha256(staged.read_bytes()).digest():
                raise RuntimeError("A leaf media file already exists with different content")
            prepared.append((staged, destination))

        work = temp / "work.toe"
        shutil.copy2(BACKUP, work)
        expanded = toe_tools.expand(work)
        before_audio = toe_tools.audio_hashes(expanded)
        patch(expanded, Path(str(work) + ".toc"))
        result = subprocess.run([str(project.COLLAPSER), work.name], cwd=temp,
                                capture_output=True, text=True, errors="replace")
        if not work.exists() or work.stat().st_size < 1000:
            raise RuntimeError("TOE collapse failed: " + result.stdout + result.stderr)
        verify = temp / "verify.toe"
        shutil.copy2(work, verify)
        checked = toe_tools.expand(verify)
        app = checked / APP
        if toe_tools.payload(app / "track" / "callbacks.text") != project.callback_code():
            raise RuntimeError("Saved callback failed round trip")
        render = project.read(app / "post" / "render.parm")
        if "geo_square" in render or any(name not in render for name in GEOMETRIES):
            raise RuntimeError("Leaf render geometry failed round trip")
        for i in range(1, 6):
            image = project.read(app / "scene" / ("image_leaf_%02d.parm" % i))
            material = project.read(app / "scene" / ("mat_leaf_%02d.parm" % i))
            if "leaf_%02d.png" % i not in image or "blending 0 on" not in material:
                raise RuntimeError("Leaf texture or material failed round trip")
        if toe_tools.audio_hashes(checked) != before_audio:
            raise RuntimeError("Audio network changed unexpectedly")
        if sha256(TOE.read_bytes()).digest() != original_hash:
            raise RuntimeError("TOE changed during build")
        for staged, destination in prepared:
            if not destination.exists():
                shutil.copy2(staged, destination)
            if sha256(staged.read_bytes()).digest() != sha256(destination.read_bytes()).digest():
                raise RuntimeError("Copied leaf media hash mismatch")
        output = ROOT / "leaf_replace_staged.toe"
        try:
            shutil.copy2(work, output)
            os.replace(output, TOE)
        finally:
            output.unlink(missing_ok=True)
    print("Updated", TOE)
    print("Backup", BACKUP)
    print("Leaves", len(GEOMETRIES), "unique images", len(sources))


if __name__ == "__main__":
    main()
