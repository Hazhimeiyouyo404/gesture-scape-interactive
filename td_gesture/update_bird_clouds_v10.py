"""Install transparent bird/cloud assets and new interactions into v10 TOE."""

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
BACKUP = ROOT / "Backup" / "手势交互_手势骨架.10_鸟云交互改版前_20261214.toe"
MEDIA = ROOT / "td_gesture" / "media"
APP = project.APP
CLOUD_SOURCES = ("横向云1.png", "横向云2.png", "较扁云.png", "较扁云2.png")
BIRD_GEOMETRIES = tuple("geo_bird_%02d" % i for i in range(1, 5))
CLOUD_GEOMETRIES = tuple("geo_cloud_%02d" % i for i in range(1, 21))


def cutout(source):
    with Image.open(source) as image:
        pixels = np.asarray(image.convert("RGB"), dtype=np.float32)
    alpha = np.clip((250.0 - pixels.mean(axis=2)) / 180.0, 0.0, 1.0)
    rgba = np.zeros((*alpha.shape, 4), dtype=np.uint8)
    rgba[:, :, 3] = np.rint(alpha * 255).astype(np.uint8)
    box = Image.fromarray(rgba[:, :, 3], "L").getbbox()
    if not box:
        raise RuntimeError("No drawing found in " + source.name)
    x0, y0, x1, y1 = box
    return Image.fromarray(rgba, "RGBA").crop(
        (max(0, x0 - 12), max(0, y0 - 12),
         min(rgba.shape[1], x1 + 12), min(rgba.shape[0], y1 + 12)))


def cloud_ink(source):
    with Image.open(source) as image:
        rgba = np.asarray(image.convert("RGBA"), dtype=np.uint8)
    rgb = rgba[:, :, :3].astype(np.float32)
    original_alpha = rgba[:, :, 3].astype(np.float32) / 255.0
    # Preserve dark outlines and discard pale interior fills; all four clouds
    # become transparent black line drawings with soft antialiased edges.
    darkness = np.clip((210.0 - rgb.mean(axis=2)) / 145.0, 0.0, 1.0)
    alpha = np.rint(original_alpha * darkness * 255).astype(np.uint8)
    output = np.zeros((*alpha.shape, 4), dtype=np.uint8)
    output[:, :, 3] = alpha
    return Image.fromarray(output, "RGBA")


def patch(directory, toc):
    callback = directory / APP / "track" / "callbacks.text"
    old_code = toe_tools.payload(callback)
    start = old_code.index('"""Flat circle groups driven by one pointing index finger."""')
    end = old_code.index("\nimport os\nimport shutil\nimport time\n", start)
    old_tail = old_code[end:]
    old_flat_start = old_tail.index("NUM_SAMPLES = 128\n")
    old_helpers = old_tail.index("# ------------------------------------------------------------------ 工具", old_flat_start)
    old_write = old_tail.index("def _write_channels(", old_flat_start)
    old_cook = old_tail.index("def _cook(scriptOp):\n", old_write)
    group_source = project.read(project.HERE / "geometry_groups.py")
    sky_source = project.read(project.HERE / "sky_birds.py")
    flat_source = project.read(project.HERE / "flat_tracker_td.py")
    new_tail = (old_tail[:old_flat_start] +
                flat_source[flat_source.index("NUM_SAMPLES = 128\n"):flat_source.index("def _write_channels")]
                + old_tail[old_helpers:old_cook]
                + flat_source[flat_source.index("def _cook(scriptOp):\n"):])
    new_code = old_code[:start] + group_source + "\n" + sky_source + new_tail
    if new_code != project.callback_code():
        expected = project.callback_code()
        mismatch = next((i for i, (a, b) in enumerate(zip(new_code, expected)) if a != b),
                        min(len(new_code), len(expected)))
        raise RuntimeError("Unexpected callback difference at %d: %r vs %r" % (
            mismatch, new_code[mismatch:mismatch + 160], expected[mismatch:mismatch + 160]))
    compile(new_code, str(callback), "exec")
    project.set_callback(callback, new_code)

    render = directory / APP / "post" / "render.parm"
    content = project.read(render)
    for old, names in (("geo_circle", CLOUD_GEOMETRIES),
                       ("geo_triangle", BIRD_GEOMETRIES)):
        old_path = "/project1/gesture_app/scene/" + old
        if content.count(old_path) != 1:
            raise RuntimeError("Expected one " + old + " in render")
        content = content.replace(old_path, " ".join(
            "/project1/gesture_app/scene/" + name for name in names))
    project.write(render, content)

    scene = APP / "scene"
    added = []
    for kind in ("bird", "cloud"):
        for i in range(1, 5):
            image = scene / ("image_%s_%02d" % (kind, i))
            material = scene / ("mat_%s_%02d" % (kind, i))
            add_node(directory, added, image, "TOP:moviefilein", "%s %02d" % (kind, i),
                     "-650 %d 130 90" % (-i * 105 - (550 if kind == "cloud" else 0)))
            add_parm(directory, added, image,
                     "?\nfile 17 \"\" \"project.folder + '/td_gesture/media/%s_%02d.png'\"\n?\n"
                     % (kind, i))
            add_node(directory, added, material, "MAT:constant", "%s ink %02d" % (kind, i),
                     "-400 %d 130 90" % (-i * 105 - (550 if kind == "cloud" else 0)))
            material_text = ("?\ncolorr 0 1\ncolorg 0 1\ncolorb 0 1\nalpha 0 1\n"
                             "colormap 0 /project1/gesture_app/scene/image_%s_%02d\n"
                             "blending 0 on\nsrcblend 0 one\ndestblend 0 omsa\n"
                             "depthwriting 0 off\ncullface 0 neither\n?\n" % (kind, i))
            add_parm(directory, added, material, material_text)

    for kind, geos in (("bird", BIRD_GEOMETRIES), ("cloud", CLOUD_GEOMETRIES)):
        for slot, geo_name in enumerate(geos):
            asset = slot + 1 if kind == "bird" else (slot + 1 if slot < 4 else (slot - 4) // 4 + 1)
            geo = scene / geo_name
            plane = geo / "image_plane"
            add_node(directory, added, geo, "COMP:geo", "%s %02d" % (kind, slot + 1),
                     "940 %d 150 100" % (-800 - slot * 95 - (600 if kind == "cloud" else 0)))
            add_node(directory, added, plane, "SOP:grid", "transparent image plane",
                     "0 0 130 90")
            add_parm(directory, added, plane,
                     "?\norient 0 xy\nsizex 0 1\nsizey 0 1\nrows 0 2\ncols 0 2\n"
                     "texture 0 rowcol\n?\n")
            tracker = "/project1/gesture_app/track/tracker"
            prefix = "tr" if kind == "bird" else "ci"
            def channel(name, default):
                return "%s 17 %s op('%s')['%s_%s'][%d]\n" % (
                    name, default, tracker, prefix, name, slot)
            add_parm(directory, added, geo,
                     "?\n" + channel("tx", 0) + channel("ty", 0) +
                     channel("tz", -0.55) + "rx 0 0\nry 0 0\nrz 0 0\n" +
                     channel("sx", 0) + channel("sy", 0) + "sz 0 1\n" +
                     "material 0 /project1/gesture_app/scene/mat_%s_%02d\n"
                     "drawpriority 0 2\n?\n" % (kind, asset))
            if kind == "cloud":
                # A unique material per plane lets fragment alpha fade independently.
                material = scene / ("mat_cloud_slot_%02d" % (slot + 1))
                add_node(directory, added, material, "MAT:constant",
                         "cloud layer %02d" % (slot + 1),
                         "-180 %d 130 90" % (-900 - slot * 95))
                add_parm(directory, added, material,
                         "?\ncolorr 0 1\ncolorg 0 1\ncolorb 0 1\n"
                         "alpha 17 1 op('/project1/gesture_app/track/tracker')['ci_alpha'][%d]\n"
                         "colormap 0 /project1/gesture_app/scene/image_cloud_%02d\n"
                         "blending 0 on\nsrcblend 0 one\ndestblend 0 omsa\n"
                         "depthwriting 0 off\ncullface 0 neither\n?\n" % (slot, asset))
                geo_parm = directory / (str(geo) + ".parm")
                text = project.read(geo_parm)
                project.write(geo_parm, text.replace(
                    "scene/mat_cloud_%02d" % asset,
                    "scene/mat_cloud_slot_%02d" % (slot + 1)))
            identity = "UT_DMatrix4 1 0 0 0 0 1 0 0 0 0 1 0 0 0 0 1\n"
            project.write(directory / (str(geo) + ".gnode"), "1\n" + identity * 4)
            added.append(str(geo).replace("\\", "/") + ".gnode")

    toc_lines = toc.read_text(encoding="utf-8").splitlines()
    if any(name in toc_lines for name in added):
        raise RuntimeError("An intended node already exists")
    project.write(toc, "\n".join(toc_lines + added) + "\n")


def main():
    if not TOE.is_file() or not BACKUP.is_file():
        raise FileNotFoundError("Current TOE and backup are required")
    original_hash = sha256(BACKUP.read_bytes()).digest()
    current_hash = sha256(TOE.read_bytes()).hexdigest().upper()
    known_intermediates = {
        "742F8259A89E64CFC5A60060CBA373C46F51AD5D9DE73CCAC222FFA11E4205B3",
        "C6687927D4792BD154AFEFF1B030A1DECED29C657BE9B5EE32EC7C70913B8F7E",
    }
    if current_hash not in {original_hash.hex().upper()} | known_intermediates:
        raise RuntimeError("Current TOE changed since backup")
    with tempfile.TemporaryDirectory(prefix="td_bird_clouds_", dir=ROOT) as temp_name:
        temp = Path(temp_name)
        prepared = []
        for i in range(1, 5):
            bird = cutout(ROOT / "素材" / "鸟" / ("%d.png" % i))
            cloud = cloud_ink(ROOT / "素材" / "云" / CLOUD_SOURCES[i - 1])
            for kind, image in (("bird", bird), ("cloud", cloud)):
                staged = temp / ("%s_%02d.png" % (kind, i))
                image.save(staged)
                target = MEDIA / staged.name
                if target.exists() and sha256(target.read_bytes()).digest() != sha256(staged.read_bytes()).digest():
                    raise RuntimeError("Existing media differs: " + target.name)
                prepared.append((staged, target))
        work = temp / "work.toe"
        shutil.copy2(BACKUP, work)
        directory = toe_tools.expand(work)
        patch(directory, Path(str(work) + ".toc"))
        result = subprocess.run([str(project.COLLAPSER), work.name], cwd=temp,
                                capture_output=True, text=True, errors="replace")
        if not work.is_file() or work.stat().st_size < 1000:
            raise RuntimeError("TOE collapse failed: " + result.stdout + result.stderr)
        verify = temp / "verify.toe"
        shutil.copy2(work, verify)
        checked = toe_tools.expand(verify)
        app = checked / APP
        if toe_tools.payload(app / "track" / "callbacks.text") != project.callback_code():
            raise RuntimeError("Embedded callback failed round trip")
        render = project.read(app / "post" / "render.parm")
        if any(name not in render for name in BIRD_GEOMETRIES + CLOUD_GEOMETRIES):
            raise RuntimeError("Bird/cloud geometry missing after round trip")
        if any(("geo_triangle" in render, "geo_circle" in render)):
            raise RuntimeError("Old bird/cloud geometry still rendered")
        for slot in range(20):
            material = app / "scene" / ("mat_cloud_slot_%02d.parm" % (slot + 1))
            if "['ci_alpha'][%d]" % slot not in project.read(material):
                raise RuntimeError("Cloud alpha not bound: " + material.name)
        for staged, target in prepared:
            if not target.exists():
                shutil.copy2(staged, target)
            if sha256(target.read_bytes()).digest() != sha256(staged.read_bytes()).digest():
                raise RuntimeError("Media verification failed: " + target.name)
        if sha256(TOE.read_bytes()).hexdigest().upper() != current_hash:
            raise RuntimeError("TOE changed during build")
        output = ROOT / "bird_clouds_staged.toe"
        try:
            shutil.copy2(work, output)
            os.replace(output, TOE)
        finally:
            output.unlink(missing_ok=True)
    print("Updated:", TOE)
    print("Backup:", BACKUP)


if __name__ == "__main__":
    main()
