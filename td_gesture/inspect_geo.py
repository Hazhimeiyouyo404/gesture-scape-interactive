# -*- coding: utf-8 -*-
"""
手势骨架 · 几何/实例化设置检查
在 TouchDesigner 的 Textport 里运行：

    exec(open(r"E:\学校\作业\新媒体交互设计\td_gesture\inspect_geo.py", encoding="utf-8").read())

会把关节球/骨骼/粒子三组几何的尺寸、实例化设置、通道值全部打印出来。
"""

BASE = "/project1/gesture_app"


def log(msg):
    print("[检查] " + str(msg))


def p(path):
    try:
        return op(path)
    except Exception:
        return None


def par(node, name):
    if node is None:
        return "节点不存在"
    try:
        return repr(getattr(node.par, name).eval())
    except Exception as exc:  # noqa: BLE001
        return "✗(%s)" % exc


def bounds_of(node, label):
    if node is None:
        log("%s: 节点不存在" % label)
        return
    try:
        b = node.bounds()
        for attr in ("size", "center", "min", "max"):
            try:
                v = getattr(b, attr)
                log("%-26s %-6s = %r" % (label, attr, tuple(round(x, 4) for x in v)))
            except Exception:
                pass
        if not hasattr(b, "size"):
            log("%-26s bounds = %r" % (label, b))
    except Exception as exc:  # noqa: BLE001
        log("%s bounds 失败: %s" % (label, exc))


print("\n" + "=" * 60)
print("  几何 / 实例化 设置检查")
print("=" * 60 + "\n")

# ---------------------------------------------------------------- 关节球
log("--- 1. 关节球 geo_joints / sphere1 ---")
sph = p(BASE + "/scene/geo_joints/sphere1")
if sph is not None:
    for name in ("type", "rows", "cols", "rad", "radx", "rady", "radz",
                 "tx", "ty", "tz", "rx", "ry", "rz", "sx", "sy", "sz"):
        log("  sphere1.%-6s = %s" % (name, par(sph, name)))
    bounds_of(sph, "  sphere1")

geo = p(BASE + "/scene/geo_joints")
if geo is not None:
    for name in ("instancing", "instancecountmode", "numinstances", "instanceop",
                 "instxord", "instrord", "instancetx", "instancety", "instancetz",
                 "instancesx", "instancesy", "instancesz",
                 "instancerx", "instancery", "instancerz", "instanceactive",
                 "instancerottox", "instancerottoy", "instancerottoz",
                 "instancerottoorder", "instancerottoforward",
                 "material", "sx", "sy", "sz", "tx", "ty", "tz"):
        log("  geo_joints.%-18s = %s" % (name, par(geo, name)))
    bounds_of(geo, "  geo_joints")
    try:
        log("  geo_joints 子节点: %r" % [c.name for c in geo.children])
    except Exception:
        pass

# ---------------------------------------------------------------- 骨骼
log("")
log("--- 2. 骨骼 geo_bones / tube1 ---")
tube = p(BASE + "/scene/geo_bones/tube1")
if tube is not None:
    for name in ("type", "orient", "height", "rad1", "rad2", "cols", "rows", "cap"):
        log("  tube1.%-6s = %s" % (name, par(tube, name)))
    bounds_of(tube, "  tube1")
gb = p(BASE + "/scene/geo_bones")
if gb is not None:
    for name in ("instancing", "instanceop", "instancesx", "instancesy", "instancesz",
                 "instancerx", "instancerz", "instanceactive"):
        log("  geo_bones.%-18s = %s" % (name, par(gb, name)))

# ---------------------------------------------------------------- 粒子
log("")
log("--- 3. 粒子 geo_fx / sphere_fx ---")
fx = p(BASE + "/scene/geo_fx/sphere_fx")
if fx is not None:
    for name in ("type", "rows", "cols", "rad", "radx", "rady", "radz"):
        log("  sphere_fx.%-6s = %s" % (name, par(fx, name)))
    bounds_of(fx, "  sphere_fx")

# ---------------------------------------------------------------- 通道
log("")
log("--- 4. 实例化通道的当前值 ---")
ch = p(BASE + "/track/tracker")
if ch is not None:
    for name in ("j_sx", "j_sy", "j_sz", "j_tx", "j_ty", "j_tz", "j_active",
                 "b_sy", "p_s"):
        try:
            c = ch[name]
            vals = list(c.vals)
            active = [v for v in vals if abs(v) > 1e-6]
            log("  %-9s 前三=%s  最大=%.4f  非零=%d" % (
                name, [round(v, 4) for v in vals[:3]], max(vals), len(active)))
        except Exception as exc:  # noqa: BLE001
            log("  %-9s 读取失败: %s" % (name, exc))
else:
    log("  tracker 不存在")

# ---------------------------------------------------------------- 相机
log("")
log("--- 5. 相机 / 渲染 ---")
cam = p(BASE + "/scene/cam3d")
if cam is not None:
    for name in ("tx", "ty", "tz", "rx", "ry", "rz", "sx", "sy", "sz",
                 "projection", "viewanglemethod", "fov", "near", "far"):
        log("  cam3d.%-16s = %s" % (name, par(cam, name)))
rnd = p(BASE + "/post/render")
if rnd is not None:
    for name in ("camera", "geometry", "lights", "resolutionw", "resolutionh"):
        log("  render.%-16s = %s" % (name, par(rnd, name)))

print("\n" + "=" * 60)
print("  检查结束，把上面内容发回来。")
print("=" * 60 + "\n")
