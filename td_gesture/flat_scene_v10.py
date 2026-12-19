"""Convert the backed-up v10 TouchDesigner project to flat circle groups."""

from hashlib import sha256
from pathlib import Path
import os
import re
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parent.parent
HERE = Path(__file__).resolve().parent
PROJECT = ROOT / "手势交互_手势骨架.10.toe"
BACKUP = ROOT / "Backup" / "手势交互_手势骨架.10_几何改版前_20261209.toe"
EXPANDER = Path(r"D:\工具\TouchDesigner\bin\toeexpand.exe")
COLLAPSER = Path(r"D:\工具\TouchDesigner\bin\toecollapse.exe")
APP = Path("project1/gesture_app")


def write(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content.encode("utf-8"))


def read(path):
    return path.read_text(encoding="utf-8-sig")


def replace(path, old, new):
    content = read(path)
    if content.count(old) != 1:
        raise ValueError("Unexpected content in %s: %r" % (path, old))
    write(path, content.replace(old, new))


def callback_code():
    core = read(HERE / "tracker_core.py")
    td = read(HERE / "tracker_td.py")
    groups = read(HERE / "geometry_groups.py")
    sky_birds = read(HERE / "sky_birds.py")
    flat = read(HERE / "flat_tracker_td.py")
    # Retain the established skeleton math, hand smoothing, pointing pose,
    # recognition worker, and ASCII audio cache; omit old visual controllers.
    core = (core[:core.index("# ---------------------------------------------------------------- 粒子")] +
            core[core.index("# ---------------------------------------------------------------- 手指姿态"):core.index("# ---------------------------------------------------------------- 形状控制器")] +
            core[core.index("# ---------------------------------------------------------------- 手势兜底判断"):])
    helpers = td[td.index("# ------------------------------------------------------------------ 工具"):td.index("ALL_CHANS =")]
    helpers = helpers.replace('        st["particles"] = ParticleSystem(capacity=NUM_SAMPLES)\n', '')
    helpers = helpers.replace('        st["shapes"] = ShapeController()\n', '')
    helpers = helpers.replace('        st["trail"] = TrailHistory()\n', '')
    helpers = helpers.replace('        st["dots"] = DotField()\n', '')
    tracking = td[td.index("def _consume_result"):td.index("# ------------------------------------------------------------------ 主回调")]
    tracking = re.sub(r'        if is_pinch and not st\["pinch_prev"\]\[slot\]:\n(?:            .*\n){2}', '', tracking)
    tracking = tracking.replace('r"__MODEL_PATH__"', repr(str(HERE / "models" / "gesture_recognizer.task")))
    return (core + "\n" + groups + "\n" + sky_birds + "\nimport os\nimport shutil\nimport time\n"
            "import threading\nimport numpy as np\n\n" + flat[:flat.index("STATE =")] +
            flat[flat.index("STATE ="):flat.index("def _write_channels")] +
            helpers + "\n" + tracking + "\n" + flat[flat.index("def _write_channels"):])


def set_callback(path, code):
    data = path.read_bytes()
    if len(data) < 27 or data[:2] != b"2\n":
        raise ValueError("Unexpected DAT header")
    payload = code.encode("utf-8")
    path.write_bytes(data[:23] + len(payload).to_bytes(4, "big") + payload)


def node(directory, relative, kind, comment, tile="0 0 130 90"):
    write(directory / (relative + ".n"),
          "%s\ncomment \"%s\"\ntile %s\nflags =  render on display on parlanguage 0\n"
          "color 0.67 0.67 0.67 \nend\n" % (kind, comment, tile))


def patch(directory, toc):
    app = directory / APP
    scene = app / "scene"
    post = app / "post"
    callback = app / "track" / "callbacks.text"
    code = callback_code()
    compile(code, str(callback), "exec")
    set_callback(callback, code)

    # Flat, untextured disc per group, instanced from tracker channels.
    colors = {"sq": (0.24, 0.44, 0.29), "ci": (0.92, 0.94, 0.94),
              "tr": (0.92, 0.42, 0.25), "ba": (0.23, 0.28, 0.34)}
    geos = {"sq": "square", "ci": "circle", "tr": "triangle", "ba": "bar"}
    for key, geo in geos.items():
        g = scene / ("geo_" + geo)
        node(directory, str(APP / "scene" / ("geo_" + geo) / "image_plane"),
             "SOP:circle", "flat disc")
        write(g / "image_plane.parm", "?\ntype 0 poly\norient 0 xy\nradx 0 0.5\n"
              "rady 0 0.5\ndivs 0 48\narc 0 closed\n?\n")
        write(g.with_suffix(".parm"), "?\ntx 0 0\nty 0 0\ntz 0 0\n"
              "rx 0 0\nry 0 0\nrz 0 0\nsx 0 1\nsy 0 1\nsz 0 1\n"
              "instancing 0 on\ninstanceop 0 "
              "/project1/gesture_app/track/tracker\ninstanceactive 0 %s_active\n"
              "instancetx 0 %s_tx\ninstancety 0 %s_ty\ninstancetz 0 %s_tz\n"
              "instancesx 0 %s_sx\ninstancesy 0 %s_sy\nmaterial 0 "
              "/project1/gesture_app/scene/mat_image_%s\ndrawpriority 0 2\n?\n"
              % ((key,) * 7))
        identity = "UT_DMatrix4 1 0 0 0 0 1 0 0 0 0 1 0 0 0 0 1\n"
        write(g.with_suffix(".gnode"), "1\n" + identity * 4)
        r, green, b = colors[key]
        write(scene / ("mat_image_" + key + ".parm"),
              "?\ncolorr 0 %s\ncolorg 0 %s\ncolorb 0 %s\nalpha 0 1\n"
              "blending 0 on\nsrcblend 0 one\ndestblend 0 omsa\n"
              "depthwriting 0 off\ncullface 0 neither\n?\n" % (r, green, b))

    # The paper plane becomes a solid sky, and the existing grass rectangle
    # becomes the lower half of the composition. Both are static geometry.
    node(directory, str(APP / "scene" / "geo_paper" / "image_plane"),
         "SOP:grid", "sky rectangle")
    write(scene / "geo_paper" / "image_plane.parm",
          "?\norient 0 xy\nsizex 0 8.0\nsizey 0 4.6\nrows 0 2\ncols 0 2\n?\n")
    write(scene / "geo_paper.parm", "?\ntz 0 -2.0\nmaterial 0 "
          "/project1/gesture_app/scene/mat_paper\ndrawpriority 0 0\n?\n")
    write(scene / "mat_paper.parm", "?\ncolorr 0 0.72\ncolorg 0 0.85\n"
          "colorb 0 0.91\nalpha 0 1\n?\n")
    write(scene / "geo_grass" / "image_plane.parm",
          "?\norient 0 xy\nsizex 0 7.6\nsizey 0 2.2\nrows 0 2\n"
          "cols 0 2\n?\n")
    write(scene / "geo_grass.parm", "?\nty 0 -1.1\ntz 0 -1.8\n"
          "material 0 /project1/gesture_app/scene/mat_grass\n"
          "drawpriority 0 1\n?\n")
    write(scene / "mat_grass.parm", "?\ncolorr 0 0.53\ncolorg 0 0.69\n"
          "colorb 0 0.43\nalpha 0 1\n?\n")
    # A fixed trunk sits below the moving canopy.
    trunk = str(APP / "scene" / "geo_trunk")
    node(directory, trunk, "COMP:geo", "fixed tree trunk", "530 -620 160 130")
    node(directory, trunk + "/trunk_plane", "SOP:grid", "trunk rectangle")
    write(directory / (trunk + "/trunk_plane.parm"),
          "?\norient 0 xy\nsizex 0 0.27\nsizey 0 1.65\nrows 0 2\ncols 0 2\n?\n")
    write(directory / (trunk + ".parm"), "?\ntx 0 -1.66\nty 0 -0.58\n"
          "tz 0 -1.62\nmaterial 0 /project1/gesture_app/scene/mat_trunk\n"
          "drawpriority 0 2\n?\n")
    identity = "UT_DMatrix4 1 0 0 0 0 1 0 0 0 0 1 0 0 0 0 1\n"
    write(directory / (trunk + ".gnode"), "1\n" + identity * 4)
    node(directory, str(APP / "scene" / "mat_trunk"), "MAT:constant", "trunk color")
    write(scene / "mat_trunk.parm", "?\ncolorr 0 0.39\ncolorg 0 0.31\n"
          "colorb 0 0.25\nalpha 0 1\n?\n")

    render = post / "render.parm"
    content = read(render)
    content = re.sub(r'^geometry 0 .*$', 'geometry 0 "/project1/gesture_app/scene/geo_square '
                     '/project1/gesture_app/scene/geo_circle '
                     '/project1/gesture_app/scene/geo_triangle '
                     '/project1/gesture_app/scene/geo_bar '
                     '/project1/gesture_app/scene/geo_bones '
                     '/project1/gesture_app/scene/geo_joints"', content,
                     count=1, flags=re.MULTILINE)
    write(render, content)
    background = str(APP / "post" / "background_render")
    node(directory, background, "TOP:render", "static background", "30 120 130 90")
    write(directory / (background + ".parm"),
          "?\ncamera 0 /project1/gesture_app/scene/cam3d\ngeometry 0 \""
          "/project1/gesture_app/scene/geo_paper "
          "/project1/gesture_app/scene/geo_grass "
          "/project1/gesture_app/scene/geo_trunk\"\n"
          "bgcolorr 0 0.72\nbgcolorg 0 0.85\nbgcolorb 0 0.91\n"
          "bgcolora 0 1\nresolutionw 0 1280\nresolutionh 0 720\n"
          "transparency 0 sortedblending\n?\n")
    replace(post / "background_select.parm",
            "/project1/gesture_app/scene/paper_fit", "/project1/gesture_app/post/background_render")

    # Remove inactive effects, masks, labels, and old media from the saved network.
    remove_nodes = [
        "post/hud_title", "post/hud_info", "post/hud_gesture",
        "post/hand_reveal", "post/hand_reveal_shader",
        "scene/geo_trail", "scene/geo_fx", "scene/geo_dots",
        "scene/image_sq", "scene/image_ci", "scene/image_tr", "scene/image_ba",
        "scene/image_grass", "scene/image_paper", "scene/paper_fit",
        "scene/mat_ink_geo_trail", "scene/mat_ink_geo_fx",
        "scene/geo_trail", "scene/geo_fx", "scene/geo_dots",
    ]
    for relative in set(remove_nodes):
        prefix = APP / relative
        for path in directory.glob(str(prefix) + ".*"):
            path.unlink()
        child = directory / prefix
        if child.is_dir():
            shutil.rmtree(child)

    lines = toc.read_text(encoding="utf-8").splitlines()
    lines = [line for line in lines if not any(
        line == str(APP / name).replace("\\", "/") or
        line.startswith(str(APP / name).replace("\\", "/") + ".") or
        line.startswith(str(APP / name).replace("\\", "/") + "/")
        for name in set(remove_nodes))]
    additions = [trunk + ".n", trunk + ".parm", trunk + ".gnode",
                 trunk + "/trunk_plane.n", trunk + "/trunk_plane.parm",
                 str(APP / "scene" / "mat_trunk") + ".n",
                 str(APP / "scene" / "mat_trunk") + ".parm",
                 background + ".n", background + ".parm"]
    lines.extend(additions)
    write(toc, "\n".join(line.replace("\\", "/") for line in lines) + "\n")


def main():
    if not BACKUP.is_file():
        raise FileNotFoundError("Backup is required")
    allowed_hashes = {
        sha256(BACKUP.read_bytes()).hexdigest(),
        "a2b59095d7b3811030e8fb2fc70eb5355c5da9069b61b9bcadddc8a2f1583ce9",
        "d891017badd204101b88a64dba06f23b0c676f365473fc8b27ff467ac3e8c019",
        "d80b6ec9f83bafd7001c6256121619c70eeacf665b2c0097eaf195bd47e9946f",
    }
    starting_hash = sha256(PROJECT.read_bytes()).hexdigest()
    if starting_hash not in allowed_hashes:
        raise RuntimeError("Current project changed after backup")
    with tempfile.TemporaryDirectory(prefix="td_flat_scene_", dir=ROOT) as scratch:
        work = Path(scratch) / "scene.toe"
        shutil.copy2(BACKUP, work)
        result = subprocess.run([str(EXPANDER), work.name], cwd=scratch,
                                capture_output=True, text=True, errors="replace")
        directory = Path(str(work) + ".dir")
        toc = Path(str(work) + ".toc")
        if not directory.is_dir() or not toc.is_file() or not (directory / ".build").is_file():
            raise RuntimeError("Expand failed: " + result.stdout + result.stderr)
        patch(directory, toc)
        result = subprocess.run([str(COLLAPSER), work.name], cwd=scratch,
                                capture_output=True, text=True, errors="replace")
        if not work.is_file() or work.stat().st_size < 1000:
            raise RuntimeError("Collapse failed: " + result.stdout + result.stderr)
        verify = Path(scratch) / "verify.toe"
        shutil.copy2(work, verify)
        subprocess.run([str(EXPANDER), verify.name], cwd=scratch,
                       capture_output=True, text=True, errors="replace")
        expanded = Path(str(verify) + ".dir")
        if not (expanded / APP / "post" / "background_render.parm").is_file():
            raise RuntimeError("Background render missing after round trip")
        if not (expanded / APP / "scene" / "geo_trunk.parm").is_file():
            raise RuntimeError("Trunk missing after round trip")
        saved = (expanded / APP / "track" / "callbacks.text").read_bytes()
        if b"class CircleGroups" not in saved or b"AUDIO_MOVE_MULTIPLIER = 1.8" not in saved:
            raise RuntimeError("Callback missing after round trip")
        if sha256(PROJECT.read_bytes()).hexdigest() != starting_hash:
            raise RuntimeError("Project changed during build")
        staged = ROOT / "flat_scene_staged.toe"
        shutil.copy2(work, staged)
        os.replace(staged, PROJECT)
    print("Updated:", PROJECT)
    print("Backup:", BACKUP)


if __name__ == "__main__":
    main()
