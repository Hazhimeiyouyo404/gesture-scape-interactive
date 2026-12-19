"""Replace the v10 crowd discs with ten independently textured figures."""

from collections import Counter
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
BACKUP = ROOT / "Backup" / "手势交互_手势骨架.10_人群人物替换前_20261211.toe"
SOURCE = ROOT / "素材" / "人群速写_9个独立人物"
MEDIA = ROOT / "td_gesture" / "media"
APP = project.APP
GEOMETRIES = tuple("geo_crowd_%02d" % i for i in range(1, 11))
SOURCE_SIZES = ((215, 469), (235, 555), (206, 504),
                (136, 255), (239, 558), (251, 367),
                (153, 313), (215, 312), (211, 319))
FIGURE_ASSETS = (1, 3, 5, 7, 2, 4, 6, 8, 9, 2)


def images():
    originals = sorted(SOURCE.glob("*.png"))
    if len(originals) != 9 or len(FIGURE_ASSETS) != 10:
        raise RuntimeError("Expected exactly nine source PNGs and ten figures")
    if sorted(Counter(FIGURE_ASSETS).values()) != [1] * 8 + [2]:
        raise RuntimeError("Unexpected figure reuse pattern")
    found = []
    for i, source in enumerate(originals, 1):
        if not source.name.startswith("%02d_" % i):
            raise RuntimeError("Source image numbering changed")
        with Image.open(source) as image:
            if image.mode != "RGBA" or image.size != SOURCE_SIZES[i - 1]:
                raise RuntimeError("Source image dimensions or alpha changed: " + source.name)
            if image.getchannel("A").getextrema() != (0, 255):
                raise RuntimeError("Source image has no useful transparency: " + source.name)
        destination = MEDIA / ("crowd_person_%02d.png" % i)
        if destination.exists() and sha256(destination.read_bytes()).digest() != sha256(source.read_bytes()).digest():
            raise RuntimeError("An existing media file would be overwritten: " + str(destination))
        found.append((source, destination))
    return found


def add_node(directory, added, relative, kind, description, tile):
    project.node(directory, str(relative), kind, description, tile)
    added.append(str(relative).replace("\\", "/") + ".n")


def add_parm(directory, added, relative, data):
    project.write(directory / (str(relative) + ".parm"), data)
    added.append(str(relative).replace("\\", "/") + ".parm")


def patch(directory, toc):
    scene = APP / "scene"
    callback = directory / APP / "track" / "callbacks.text"
    old_code = toe_tools.payload(callback)
    start = old_code.index('"""Flat circle groups driven by one pointing index finger."""')
    end = old_code.index("\nimport os\nimport shutil\nimport time\n", start)
    new_code = old_code[:start] + project.read(project.HERE / "geometry_groups.py") + old_code[end:]
    if new_code != project.callback_code():
        raise RuntimeError("Changes found outside group logic in saved callback")
    compile(new_code, str(callback), "exec")
    project.set_callback(callback, new_code)

    render = directory / APP / "post" / "render.parm"
    old_render = project.read(render)
    old_geo = "/project1/gesture_app/scene/geo_bar"
    if old_render.count(old_geo) != 1:
        raise RuntimeError("Unexpected crowd geometry in render")
    render_geos = " ".join("/project1/gesture_app/scene/" + name for name in GEOMETRIES)
    project.write(render, old_render.replace(old_geo, render_geos))

    added = []
    for i in range(1, 10):
        image = scene / ("image_crowd_%02d" % i)
        material = scene / ("mat_crowd_%02d" % i)
        add_node(directory, added, image, "TOP:moviefilein", "crowd person %02d" % i,
                 "-640 %d 130 90" % (350 - 105 * i))
        add_parm(directory, added, image,
                 "?\nfile 17 \"\" \"project.folder + '/td_gesture/media/crowd_person_%02d.png'\"\n?\n"
                 % i)
        add_node(directory, added, material, "MAT:constant", "transparent crowd person %02d" % i,
                 "-400 %d 130 90" % (350 - 105 * i))
        add_parm(directory, added, material,
                 "?\ncolorr 0 1\ncolorg 0 1\ncolorb 0 1\nalpha 0 1\n"
                 "colormap 0 /project1/gesture_app/scene/image_crowd_%02d\n"
                 "blending 0 on\nsrcblend 0 one\ndestblend 0 omsa\n"
                 "depthwriting 0 off\ncullface 0 neither\n?\n" % i)

    for slot, asset in enumerate(FIGURE_ASSETS):
        geo = scene / GEOMETRIES[slot]
        plane = geo / "image_plane"
        add_node(directory, added, geo, "COMP:geo", "crowd figure %02d" % (slot + 1),
                 "530 %d 150 100" % (-860 - slot * 100))
        add_node(directory, added, plane, "SOP:grid", "transparent figure plane", "0 0 130 90")
        add_parm(directory, added, plane,
                 "?\norient 0 xy\nsizex 0 1\nsizey 0 1\nrows 0 2\ncols 0 2\n"
                 "texture 0 rowcol\n?\n")
        tracker = "/project1/gesture_app/track/tracker"
        def channel(name, default):
            return "%s 17 %s op('%s')['ba_%s'][%d]\n" % (
                name, default, tracker, name, slot)
        add_parm(directory, added, geo,
                 "?\n" + channel("tx", 0) + channel("ty", 0) + channel("tz", -0.55) +
                 "rx 0 0\nry 0 0\nrz 0 0\n" + channel("sx", 0.3) +
                 channel("sy", 0.6) + "sz 0 1\n" +
                 "material 0 /project1/gesture_app/scene/mat_crowd_%02d\n"
                 "drawpriority 0 2\n?\n" % asset)
        identity = "UT_DMatrix4 1 0 0 0 0 1 0 0 0 0 1 0 0 0 0 1\n"
        project.write(directory / (str(geo) + ".gnode"), "1\n" + identity * 4)
        added.append(str(geo).replace("\\", "/") + ".gnode")

    existing = toc.read_text(encoding="utf-8").splitlines()
    if any(entry in existing for entry in added):
        raise RuntimeError("A crowd node already exists in the project")
    project.write(toc, "\n".join(existing + added) + "\n")


def main():
    files = images()
    if not TOE.exists() or not BACKUP.exists():
        raise FileNotFoundError("Current project and backup are required")
    starting_hash = sha256(BACKUP.read_bytes()).digest()
    if sha256(TOE.read_bytes()).digest() != starting_hash:
        raise RuntimeError("Project changed after backup; refusing to overwrite")

    with tempfile.TemporaryDirectory(prefix="td_crowd_people_", dir=ROOT) as temp:
        temp = Path(temp)
        work = temp / "work.toe"
        shutil.copy2(BACKUP, work)
        expanded = toe_tools.expand(work)
        before_audio = toe_tools.audio_hashes(expanded)
        patch(expanded, Path(str(work) + ".toc"))
        result = subprocess.run([str(project.COLLAPSER), work.name], cwd=temp,
                                capture_output=True, text=True, errors="replace")
        if not work.exists() or work.stat().st_size < 1000:
            raise RuntimeError("Collapse failed: " + result.stdout + result.stderr)
        verify = temp / "verify.toe"
        shutil.copy2(work, verify)
        checked = toe_tools.expand(verify)
        app = checked / APP
        if toe_tools.payload(app / "track" / "callbacks.text") != project.callback_code():
            raise RuntimeError("Callback changed during TOE round trip")
        render = project.read(app / "post" / "render.parm")
        if "geo_bar" in render or any(name not in render for name in GEOMETRIES):
            raise RuntimeError("Crowd geometry list failed round trip")
        for i in range(1, 10):
            if not (app / "scene" / ("image_crowd_%02d.parm" % i)).exists():
                raise RuntimeError("Missing image TOP after round trip")
        for geo in GEOMETRIES:
            if not (app / "scene" / (geo + ".parm")).exists():
                raise RuntimeError("Missing figure geometry after round trip")
        if toe_tools.audio_hashes(checked) != before_audio:
            raise RuntimeError("Audio network changed unexpectedly")
        if sha256(TOE.read_bytes()).digest() != starting_hash:
            raise RuntimeError("Project changed during build")

        for source, target in files:
            if not target.exists():
                shutil.copy2(source, target)
            if sha256(source.read_bytes()).digest() != sha256(target.read_bytes()).digest():
                raise RuntimeError("Copied image hash mismatch: " + target.name)
        staged = ROOT / "crowd_people_staged.toe"
        try:
            shutil.copy2(work, staged)
            os.replace(staged, TOE)
        finally:
            staged.unlink(missing_ok=True)
    print("Updated", TOE)
    print("Backup", BACKUP)
    print("Figures", len(GEOMETRIES), "images", len(files))


if __name__ == "__main__":
    main()
