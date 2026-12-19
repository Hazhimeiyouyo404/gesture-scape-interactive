# -*- coding: utf-8 -*-
"""Restore camera-aligned 3D artwork from the saved layered TOE."""

from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "手势交互_手势骨架.5.toe"
OUTPUT = ROOT / "手势交互_手势骨架.6.toe"
EXPANDER = Path(r"D:\工具\TouchDesigner\bin\toeexpand.exe")
COLLAPSER = Path(r"D:\工具\TouchDesigner\bin\toecollapse.exe")
APP = "project1/gesture_app"
SCENE = APP + "/scene"
POST = APP + "/post"
TRACKER = "/" + APP + "/track/tracker"

ART = {
    "sq": ("geo_square", -1.10, -0.08),
    "ci": ("geo_circle", 0.95, 0.50),
    "tr": ("geo_triangle", -0.15, 0.65),
    "ba": ("geo_bar", 0.65, -0.60),
}

DIAGNOSTIC = '''# Run in the Textport with:
# op('/project1/gesture_app/diagnose_layers').run()

import os

BASE = '/project1/gesture_app'

def value(node, name):
    try:
        return getattr(node.par, name).eval()
    except Exception as exc:
        return '<%s: %s>' % (type(exc).__name__, exc)

def show_top(path):
    node = op(BASE + path)
    if node is None:
        print(path, 'MISSING')
        return
    print(path, 'size', node.width, node.height, 'errors', node.errors())
    if hasattr(node.par, 'file'):
        filename = value(node, 'file')
        print('  file', repr(filename), 'exists', os.path.isfile(filename))
    try:
        image = node.numpyArray()
        sample = image[::32, ::32]
        rgb = sample[:, :, :3]
        alpha = sample[:, :, 3] if sample.ndim == 3 and sample.shape[2] >= 4 else None
        print('  RGB min/mean/max', *(round(float(v), 4) for v in
              (rgb.min(), rgb.mean(), rgb.max())))
        if alpha is not None:
            print('  alpha min/mean/max', round(float(alpha.min()), 3),
                  round(float(alpha.mean()), 3), round(float(alpha.max()), 3))
        print('  center RGBA', tuple(round(float(v), 3) for v in
              image[image.shape[0] // 2, image.shape[1] // 2, :4]))
        print('  corners RGB', [tuple(round(float(v), 3) for v in image[y, x, :3])
                              for y, x in ((0, 0), (0, -1), (-1, 0), (-1, -1))])
    except Exception as exc:
        print('  sample error', type(exc).__name__, str(exc))

print('=== Gesture image and render diagnostics ===')
print('project', project.name, project.folder)
camera = op(BASE + '/scene/cam3d')
print('camera', tuple(value(camera, p) for p in ('tx', 'ty', 'tz', 'fov')))
for path in ('/scene/image_paper', '/scene/paper_fit', '/scene/image_grass',
             '/scene/image_sq', '/scene/image_ci', '/scene/image_tr',
             '/scene/image_ba', '/post/render', '/post/out'):
    show_top(path)
paper = op(BASE + '/scene/geo_paper/image_plane')
print('paper plane', 'MISSING' if paper is None else
      (paper.type, value(paper, 'orient'), value(paper, 'camera'),
       value(paper, 'camz'), value(paper, 'sizex'),
       value(paper, 'sizey'), paper.errors()))
render = op(BASE + '/post/render')
print('render geometry', value(render, 'geometry'))
tracker = op(BASE + '/track/tracker')
for key, geo_name in (('sq', 'geo_square'), ('ci', 'geo_circle'),
                      ('tr', 'geo_triangle'), ('ba', 'geo_bar')):
    geo = op(BASE + '/scene/' + geo_name)
    if geo is None:
        print(key, 'geo MISSING')
        continue
    values = tuple(value(geo, p) for p in ('tx', 'ty', 'tz', 'rz', 'sx', 'sy'))
    try:
        channels = tuple(round(float(tracker[key + '_' + p][0]), 3)
                         for p in ('tx', 'ty', 'sx', 'sy'))
    except Exception as exc:
        channels = '<%s: %s>' % (type(exc).__name__, exc)
    print(key, 'geo', values, 'tracker', channels,
          'material', value(geo, 'material'), 'errors', geo.errors())
try:
    print('all errors', op(BASE).errors(recurse=True))
except Exception as exc:
    print('all errors unavailable', type(exc).__name__, str(exc))
'''


def main(replace=False):
    if OUTPUT.exists() and not replace:
        raise FileExistsError(OUTPUT)
    if not SOURCE.is_file():
        raise FileNotFoundError(SOURCE)

    with tempfile.TemporaryDirectory(prefix="td_gesture_geometry_") as temp:
        toe = Path(temp) / "project.toe"
        shutil.copy2(SOURCE, toe)
        subprocess.run([str(EXPANDER), str(toe)], check=False)
        directory = Path(str(toe) + ".dir")
        toc = Path(str(toe) + ".toc")
        if not directory.is_dir() or not toc.is_file():
            raise RuntimeError("toeexpand failed")
        entries = toc.read_text(encoding="utf-8").splitlines()

        def file(rel):
            return directory / rel

        def add(rel, content):
            target = file(rel)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8", newline="\n")
            if rel not in entries:
                entries.insert(entries.index(".application"), rel)

        def set_parms(rel, updates):
            target = file(rel + ".parm")
            rows = target.read_text(encoding="utf-8").splitlines() if target.exists() else ["?", "?"]
            if rows[0] != "?" or rows[-1] != "?":
                raise ValueError("Unexpected parameter format: " + rel)
            for name, raw in updates.items():
                line = name + " " + raw
                for index, old in enumerate(rows):
                    if old.startswith(name + " "):
                        rows[index] = line
                        break
                else:
                    rows.insert(-1, line)
            add(rel + ".parm", "\n".join(rows) + "\n")

        # The TOP composite obscured its own background and detached the images
        # from the 3D positions used by ShapeController.
        layered = ("background_file", "background_cover")
        layered += tuple("art_%s_%s" % (part, key)
                         for key in ("grass", "sq", "ci", "tr", "ba")
                         for part in ("file", "fit", "transform"))
        layered += tuple("layer_" + key for key in
                         ("grass", "sq", "ci", "tr", "ba", "skeleton"))
        for name in layered:
            prefix = POST + "/" + name + "."
            for rel in list(entries):
                if rel.startswith(prefix):
                    entries.remove(rel)
                    target = file(rel)
                    if target.is_file():
                        target.unlink()

        # Fill Camera View ties the paper plane to the actual camera frustum.
        paper = SCENE + "/geo_paper/image_plane"
        add(paper + ".n", "SOP:rectangle\ncomment \"camera-filling paper\"\n"
            "tile 0 0 130 90\nflags =  render on display on parlanguage 0\n"
            "color 0.67 0.67 0.67 \nend\n")
        add(paper + ".parm", "?\norient 0 cam\n"
            "camera 0 /" + SCENE + "/cam3d\n"
            "camz 0 7.5\ncameraaspectx 0 16\ncameraaspecty 0 9\n"
            "sizex 0 1.02\nsizey 0 1.02\ntexture 0 face\n?\n")
        set_parms(SCENE + "/geo_paper", {"tz": "0 0", "drawpriority": "0 10"})
        set_parms(SCENE + "/geo_grass", {"drawpriority": "0 5"})

        for key, (geo_name, x, y) in ART.items():
            rel = SCENE + "/" + geo_name
            defaults = {"tx": x, "ty": y, "tz": -0.6, "rz": 0,
                        "sx": 1, "sy": 1, "sz": 1}
            updates = {
                parm: "17 %s op(%r)[%r][0]" % (value, TRACKER, key + "_" + parm)
                for parm, value in defaults.items()
            }
            updates["drawpriority"] = "0 2"
            set_parms(rel, updates)

        geos = ("geo_paper", "geo_grass", "geo_square", "geo_circle",
                "geo_triangle", "geo_bar", "geo_trail", "geo_fx",
                "geo_bones", "geo_joints")
        set_parms(POST + "/render", {
            "geometry": "0 \"%s\"" % " ".join("/" + SCENE + "/" + g for g in geos),
            "bgcolora": "0 1",
            "transparency": "0 sortedblending",
        })
        set_parms(SCENE + "/cam3d", {"bgcolora": "0 1"})
        title = POST + "/hud_title.n"
        original = file(title).read_text(encoding="utf-8")
        if "0 \tlayer_skeleton" not in original:
            raise ValueError("Unexpected title input")
        add(title, original.replace("0 \tlayer_skeleton", "0 \trender"))

        diag = APP + "/diagnose_layers"
        add(diag + ".n", "DAT:text\ncomment \"image and render diagnostics\"\n"
            "tile 780 220 160 100\nflags =  parlanguage 0\n"
            "color 0.67 0.67 0.67 \nend\n")
        add(diag + ".parm", "?\nlanguage 0 text\n?\n")
        compile(DIAGNOSTIC, diag, "exec")
        header = file(APP + "/keys_code.text").read_bytes()[:23]
        payload = DIAGNOSTIC.encode("utf-8")
        file(diag + ".text").write_bytes(header + len(payload).to_bytes(4, "big") + payload)
        entries.insert(entries.index(".application"), diag + ".text")

        variables = file("local/set_variables.table")
        data = variables.read_bytes()
        old_name = "手势交互_手势骨架.1.toe".encode("utf-8")
        new_name = OUTPUT.name.encode("utf-8")
        if len(old_name) != len(new_name) or data.count(old_name) != 1:
            raise ValueError("Unexpected TOENAME table data")
        variables.write_bytes(data.replace(old_name, new_name))

        toc.write_text("\n".join(entries) + "\n", encoding="utf-8", newline="\n")
        subprocess.run([str(COLLAPSER), str(toe)], check=False)
        if toe.stat().st_size < 1000:
            raise RuntimeError("toecollapse failed")
        if OUTPUT.exists() and not replace:
            raise FileExistsError(OUTPUT)
        shutil.copy2(toe, OUTPUT)
        print("Saved", OUTPUT, OUTPUT.stat().st_size)


if __name__ == "__main__":
    main(replace="--replace" in sys.argv[1:])
