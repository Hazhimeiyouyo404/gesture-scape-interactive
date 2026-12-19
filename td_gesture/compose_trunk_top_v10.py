"""Composite the trunk artwork as a 2D TOP layer and lift its leaf canopy."""

from hashlib import sha256
from math import radians, tan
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
BACKUP = ROOT / "Backup" / "手势交互_手势骨架.10_树干TOP合成与树叶上移前_20261215.toe"
SOURCE = ROOT / "素材" / "树干.png"
MEDIA = ROOT / "td_gesture" / "media" / "trunk.png"
APP = project.APP
POST = APP / "post"
SCENE = APP / "scene"
RESOLUTION = (1280, 720)
CAMERA = {"x": 0.0, "y": 0.05, "z": 3.5, "fov": 42.0}


def write_top(directory, relative, kind, comment, tile, inputs, parms):
    lines = [kind, 'comment "%s"' % comment, "tile %s" % tile,
             "flags =  render on display on parlanguage 0", "inputs", "{"]
    lines += ["%d \t%s" % (index, name) for index, name in enumerate(inputs)]
    lines += ["}", "color 0.67 0.67 0.67 ", "end", ""]
    project.write(directory / (str(relative) + ".n"), "\n".join(lines))
    project.write(directory / (str(relative) + ".parm"), parms)


def patch(directory, toc, trunk_size):
    app = directory / APP
    scene = app / "scene"
    post = app / "post"

    callback = app / "track" / "callbacks.text"
    old_code = toe_tools.payload(callback)
    group_start = old_code.index('"""Flat circle groups driven by one pointing index finger."""')
    sky_start = old_code.index('"""Automatic clouds, cloud bursts, and a hand-scattered bird flock."""',
                               group_start)
    groups = project.read(project.HERE / "geometry_groups.py")
    code = old_code[:group_start] + groups + "\n" + old_code[sky_start:]
    expected = project.callback_code()
    if code != expected:
        raise RuntimeError("Saved callback has unrelated differences")
    compile(code, str(callback), "exec")
    project.set_callback(callback, code)

    background_render = post / "background_render.parm"
    render_parms = project.read(background_render)
    trunk_path = "/project1/gesture_app/scene/geo_trunk"
    if render_parms.count(trunk_path) != 1:
        raise RuntimeError("Expected geo_trunk once in background_render")
    render_parms = render_parms.replace(" " + trunk_path, "")
    project.write(background_render, render_parms)

    # Fit preserves the transparent source aspect. The transform then maps the
    # existing 3D trunk plane's world size and center through the same camera.
    top_image = scene / "image_trunk"
    if not (directory / (str(top_image) + ".parm")).is_file():
        raise RuntimeError("image_trunk TOP is missing")
    fit = POST / "trunk_fit"
    transform = POST / "trunk_transform"
    composite = POST / "background_with_trunk"
    write_top(directory, fit, "TOP:fit", "fit transparent trunk", "-520 -80 130 90",
              ("/project1/gesture_app/scene/image_trunk",),
              "?\nfit 0 fitbest\nbgcolora 0 0\noutputresolution 0 custom\n"
              "resolutionw 0 1280\nresolutionh 0 720\noutputaspect 0 resolution\n?\n")

    cam_z = CAMERA["z"]
    trunk_z = -1.62
    ppu = RESOLUTION[1] / (2.0 * (cam_z - trunk_z) * tan(radians(CAMERA["fov"] / 2.0)))
    fit_scale = min(RESOLUTION[0] / trunk_size[0], RESOLUTION[1] / trunk_size[1])
    sx = 1.773267 * ppu / (trunk_size[0] * fit_scale)
    sy = 1.64 * ppu / (trunk_size[1] * fit_scale)
    tx = -1.432 * ppu
    ty = (-0.420 - CAMERA["y"]) * ppu
    transform_parms = (
        "?\nxord 0 srt\ntunit 0 pixels\n"
        "tx 0 %.12g\nty 0 %.12g\nrotate 0 0\n"
        "sx 0 %.12g\nsy 0 %.12g\npunit 0 fraction\npx 0 0.5\npy 0 0.5\n"
        "bgcolora 0 0\noutputresolution 0 custom\n"
        "resolutionw 0 1280\nresolutionh 0 720\n?\n"
    ) % (tx, ty, sx, sy)
    write_top(directory, transform, "TOP:transform", "place trunk over background",
              "-300 -80 130 90", ("trunk_fit",), transform_parms)

    write_top(directory, composite, "TOP:over", "trunk over rendered background",
              "-80 120 150 100", ("trunk_transform", "background_render"),
              "?\nsize 0 input2\nprefit 0 fill\noutputresolution 0 custom\n"
              "resolutionw 0 1280\nresolutionh 0 720\n?\n")
    project.write(post / "background_select.parm",
                  "?\ntop 0 /project1/gesture_app/post/background_with_trunk\n?\n")

    toc_lines = project.read(toc).splitlines()
    additions = [str(path).replace("\\", "/") + suffix
                 for path in (fit, transform, composite) for suffix in (".n", ".parm")]
    for item in additions:
        if item not in toc_lines:
            toc_lines.append(item)
    project.write(toc, "\n".join(toc_lines) + "\n")


def main():
    if not TOE.is_file() or not BACKUP.is_file() or not SOURCE.is_file():
        raise FileNotFoundError("Current TOE, backup, and trunk source are required")
    original_hash = sha256(BACKUP.read_bytes()).digest()
    if sha256(TOE.read_bytes()).digest() != original_hash:
        raise RuntimeError("Current TOE changed after backup")
    if not MEDIA.is_file() or sha256(MEDIA.read_bytes()).digest() != sha256(SOURCE.read_bytes()).digest():
        raise RuntimeError("Project trunk media does not match the source PNG")
    with Image.open(SOURCE) as image:
        if image.mode != "RGBA" or image.getchannel("A").getextrema() != (0, 255):
            raise RuntimeError("Trunk source must retain its transparent RGBA channel")
        trunk_size = image.size

    with tempfile.TemporaryDirectory(prefix="td_trunk_composite_", dir=ROOT) as temp_name:
        temp = Path(temp_name)
        work = temp / "work.toe"
        shutil.copy2(BACKUP, work)
        directory = toe_tools.expand(work)
        before_audio = toe_tools.audio_hashes(directory)
        patch(directory, Path(str(work) + ".toc"), trunk_size)
        result = subprocess.run([str(project.COLLAPSER), work.name], cwd=temp,
                                capture_output=True, text=True, errors="replace")
        if not work.is_file() or work.stat().st_size < 1000:
            raise RuntimeError("TOE collapse failed: " + result.stdout + result.stderr)

        verify = temp / "verify.toe"
        shutil.copy2(work, verify)
        checked = toe_tools.expand(verify)
        app = checked / APP
        post = app / "post"
        if toe_tools.payload(app / "track" / "callbacks.text") != project.callback_code():
            raise RuntimeError("Callback failed TOE round trip")
        if toe_tools.audio_hashes(checked) != before_audio:
            raise RuntimeError("Audio nodes changed unexpectedly")
        if "/project1/gesture_app/post/background_with_trunk" not in project.read(
                post / "background_select.parm"):
            raise RuntimeError("Background select is not connected to the trunk composite")
        geometry = project.read(post / "background_render.parm")
        if "/project1/gesture_app/scene/geo_trunk" in geometry:
            raise RuntimeError("Old 3D trunk would render twice")
        composite_node = project.read(post / "background_with_trunk.n")
        if "0 \ttrunk_transform" not in composite_node or "1 \tbackground_render" not in composite_node:
            raise RuntimeError("Trunk composite inputs are not connected")
        transform = project.read(post / "trunk_transform.parm")
        if "tx 0 " not in transform or "ty 0 " not in transform:
            raise RuntimeError("Projected trunk placement missing")
        if sha256(TOE.read_bytes()).digest() != original_hash:
            raise RuntimeError("Current TOE changed during build")

        staged = ROOT / "trunk_composite_staged.toe"
        try:
            shutil.copy2(work, staged)
            os.replace(staged, TOE)
        finally:
            staged.unlink(missing_ok=True)

    print("Updated:", TOE)
    print("Backup:", BACKUP)


if __name__ == "__main__":
    main()
