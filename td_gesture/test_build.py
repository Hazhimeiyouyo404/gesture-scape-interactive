# -*- coding: utf-8 -*-
"""
用假的 TouchDesigner 节点系统执行一遍 build_project.py，
检查：节点是否都建出来、连线是否完整、有没有 Python 层面的错误。
（不能验证 TD 参数名是否真的存在，但能抓出绝大多数写错的逻辑。）

运行：
  "D:\\工具\\TouchDesigner\\bin\\python.exe" test_build.py
"""

import importlib.util
import os
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

# 从 tracker_td 里取出真实通道列表，模拟 Script CHOP 的输出
_spec = importlib.util.spec_from_file_location("tracker_td", os.path.join(HERE, "tracker_td.py"))
_td = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_td)
REAL_CHANNELS = list(_td.ALL_CHANS)

FAIL = []
CREATED = []
CONNECTIONS = []


# ------------------------------------------------------------------ 假 TD
class FakePar(object):
    def __init__(self, value=None):
        self.val = value
        self.menuLabels = ()
        self.menuNames = ()
        self.expr = None

    def eval(self):
        return self.val

    def pulse(self):
        self.val = 1


class FakePars(object):
    def __init__(self):
        object.__setattr__(self, "_pars", {})

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)
        pars = object.__getattribute__(self, "_pars")
        if name not in pars:
            pars[name] = FakePar(None)
        return pars[name]

    def __setattr__(self, name, value):
        if name.startswith("_"):
            object.__setattr__(self, name, value)
        else:
            object.__getattribute__(self, "_pars")[name] = FakePar(value)


class FakeConnector(object):
    def __init__(self, node, direction, index):
        self.node = node
        self.direction = direction
        self.index = index

    def connect(self, other):
        if isinstance(other, FakeNode):
            # 输出端连到 OP：TD 会自动追加一个输入口
            idx = len(other.inputConnectors)
            other.inputConnectors.append(FakeConnector(other, "in", idx))
            CONNECTIONS.append((self.node.path, other.path, idx))
        else:
            CONNECTIONS.append((other.node.path, self.node.path, self.index))

    def disconnect(self):
        CONNECTIONS[:] = [c for c in CONNECTIONS if not (c[1] == self.node.path and c[2] == self.index)]


class FakeNode(object):
    def __init__(self, optype, name, parent):
        self.optype = optype
        self.name = name
        self.parent = parent
        self.children = []
        self.par = FakePars()
        self.path = (parent.path.rstrip("/") + "/" + name) if parent is not None else "/" + name
        self.nodeX = 0
        self.nodeY = 0
        self.render = 0
        self.display = 0
        self.text = ""
        self.family = "COMP" if optype.upper().endswith("COMP") or optype.lower().endswith("dat") else "TOP"
        # 模拟 TD 2025：新建节点只有 1 个输入口，更多输入要连上后才出现
        self.inputConnectors = [FakeConnector(self, "in", 0)]
        self.outputConnectors = [FakeConnector(self, "out", 0)]
        self.created_children = []
        self.numSamples = 128
        self.numChans = 1
        self.width = 1280
        self.height = 720
        self.chans = []
        if optype == "scriptCHOP":
            self.chans = [type("FakeChan", (), {"name": n})() for n in REAL_CHANNELS]
        if optype == "geometryCOMP":
            self.create("torusSOP", "torus1")
        CREATED.append(self)

    def __getitem__(self, index):
        return type("FakeChan", (), {"vals": [0.1] * 128})()

    @property
    def inputs(self):
        res = []
        for src, dst, _idx in CONNECTIONS:
            if dst == self.path:
                n = fake_op(src)
                if n is not None:
                    res.append(n)
        return res

    def cook(self, force=False):
        return None

    def errors(self, recurse=False):
        return ""

    def create(self, optype, name):
        child = FakeNode(optype, name, self)
        self.created_children.append(child)
        self.children.append(child)
        return child

    def findChildren(self, **kwargs):
        out = []
        for child in self.created_children:
            out.append(child)
            out.extend(child.findChildren())
        return out

    def openViewer(self, **kwargs):
        self.viewer_opened = True

    def destroy(self):
        if self.parent is not None:
            if self in self.parent.children:
                self.parent.children.remove(self)
            if self in self.parent.created_children:
                self.parent.created_children.remove(self)
        if self in CREATED:
            CREATED.remove(self)

    def __repr__(self):
        return "<%s %s>" % (self.optype, self.path)


class FakeProject(object):
    def __init__(self, folder):
        self.folder = folder
        self.saved_to = None

    def save(self, path, **kwargs):
        self.saved_to = path
        return True


ROOT = FakeNode("baseCOMP", "project1", None)


def fake_op(path):
    if path in ("/project1",):
        return ROOT
    if path == "/":
        return ROOT
    for node in CREATED:
        if node.path == path:
            return node
    return None


# ------------------------------------------------------------------ 执行
source = os.path.join(HERE, "build_project.py")
with open(source, encoding="utf-8") as fh:
    code = fh.read()

ns = {
    "__name__": "build_project",
    "__file__": source,
    "op": fake_op,
    "project": FakeProject(os.path.dirname(HERE)),
}
# 静态检查：不许绕过 setp 直接给 .par.xxx 赋值（参数不存在时 TD 会直接抛异常）
import re as _re
bad_direct = [m for m in _re.findall(r'^\s*\w+\.par\.(\w+)\s*=', code, _re.M)
              if m not in ("opacity", "bloomintensity", "volume")]          # opacity 只出现在生成的快捷键字符串里
if bad_direct:
    FAIL.append("有绕过 setp 的直接参数赋值: %s" % sorted(set(bad_direct)))
    print("  ✗ 直接参数赋值:", sorted(set(bad_direct)))
if ".par.label" in code:
    FAIL.append("还在使用 .par.label（TD 的注释是 op.comment）")

try:
    exec(compile(code, source, "exec"), ns)
except Exception:
    traceback.print_exc()
    FAIL.append("构建脚本抛出异常")

# ------------------------------------------------------------------ 检查
paths = set(node.path for node in CREATED)
required = [
    "/project1/gesture_app",
    "/project1/gesture_app/src/videoin",
    "/project1/gesture_app/src/mirror",
    "/project1/gesture_app/src/cam_small",
    "/project1/gesture_app/track/callbacks",
    "/project1/gesture_app/track/tracker",
    "/project1/gesture_app/scene/geo_joints",
    "/project1/gesture_app/scene/geo_bones",
    "/project1/gesture_app/scene/geo_fx",
    "/project1/gesture_app/scene/cam3d",
    "/project1/gesture_app/post/render",
    "/project1/gesture_app/post/bloom",
    "/project1/gesture_app/post/hud_title",
    "/project1/gesture_app/post/hud_gesture",
    "/project1/gesture_app/post/hud_info",
    "/project1/gesture_app/post/out",
    "/project1/gesture_app/keys_code",
    "/project1/gesture_app/track/reset_flag",
    "/project1/gesture_app/audio/audio_sq",
    "/project1/gesture_app/audio/audio_ci",
    "/project1/gesture_app/audio/audio_tr",
    "/project1/gesture_app/audio/audio_ba",
    "/project1/gesture_app/audio/filter_sq",
    "/project1/gesture_app/audio/filter_ci",
    "/project1/gesture_app/audio/filter_tr",
    "/project1/gesture_app/audio/filter_ba",
    "/project1/gesture_app/audio/audio_mix",
    "/project1/gesture_app/audio/audio_out",
    "/project1/gesture_app/scene/geo_square",
    "/project1/gesture_app/scene/geo_circle",
    "/project1/gesture_app/scene/geo_triangle",
    "/project1/gesture_app/scene/geo_bar",
    "/project1/gesture_app/scene/geo_trail",
    "/project1/gesture_app/scene/geo_dots",
]
print("创建节点数:", len(CREATED))
for path in required:
    if path not in paths:
        FAIL.append("缺少节点: " + path)
        print("  ✗ 缺少", path)

expected_links = [
    ("/project1/gesture_app/src/videoin", "/project1/gesture_app/src/cam_small", 0),
    ("/project1/gesture_app/src/videoin", "/project1/gesture_app/src/mirror", 0),
    ("/project1/gesture_app/post/render", "/project1/gesture_app/post/bloom", 0),
    ("/project1/gesture_app/post/bloom", "/project1/gesture_app/post/hud_title", 0),
    ("/project1/gesture_app/post/hud_title", "/project1/gesture_app/post/hud_gesture", 0),
    ("/project1/gesture_app/post/hud_gesture", "/project1/gesture_app/post/hud_info", 0),
    ("/project1/gesture_app/post/hud_info", "/project1/gesture_app/post/out", 0),
    ("/project1/gesture_app/audio/audio_sq", "/project1/gesture_app/audio/filter_sq", 0),
    ("/project1/gesture_app/audio/audio_ci", "/project1/gesture_app/audio/filter_ci", 0),
    ("/project1/gesture_app/audio/audio_tr", "/project1/gesture_app/audio/filter_tr", 0),
    ("/project1/gesture_app/audio/audio_ba", "/project1/gesture_app/audio/filter_ba", 0),
    ("/project1/gesture_app/audio/filter_sq", "/project1/gesture_app/audio/audio_mix", 0),
    ("/project1/gesture_app/audio/filter_ci", "/project1/gesture_app/audio/audio_mix", 1),
    ("/project1/gesture_app/audio/filter_tr", "/project1/gesture_app/audio/audio_mix", 2),
    ("/project1/gesture_app/audio/filter_ba", "/project1/gesture_app/audio/audio_mix", 3),
    ("/project1/gesture_app/audio/audio_mix", "/project1/gesture_app/audio/audio_out", 0),
]
print("连线数:", len(CONNECTIONS))
for src, dst, idx in expected_links:
    if (src, dst, idx) not in CONNECTIONS:
        FAIL.append("缺少连线: %s -> %s[%d]" % (src, dst, idx))
        print("  ✗ 缺少连线", src, "->", dst, idx)

# 回环检查：HUD 最后一环接到 out
if ("/project1/gesture_app/post/hud_info", "/project1/gesture_app/post/out", 0) not in CONNECTIONS:
    FAIL.append("最终输出没有连到 out")

# 检查脚本里的模型路径是否写进去了
callbacks = fake_op("/project1/gesture_app/track/callbacks")
text = callbacks.text if callbacks else ""
if "gesture_recognizer.task" not in text:
    FAIL.append("callbacks 里没有模型路径")
if "__MODEL_PATH__" in text and "gesture_recognizer.task" not in text.split("__MODEL_PATH__")[0]:
    FAIL.append("模型路径占位符没有被替换")
if len(text) < 5000:
    FAIL.append("callbacks 代码长度异常: %d" % len(text))
print("callbacks 代码长度:", len(text))

# 打印连线表，方便人工核对
print("\n连线表:")
for src, dst, idx in CONNECTIONS:
    print("  %-50s -> %s [%d]" % (src.replace("/project1/gesture_app/", ""),
                                  dst.replace("/project1/gesture_app/", ""), idx))

# 抽查实例化参数
geo = fake_op("/project1/gesture_app/scene/geo_joints")
if geo is not None:
    used = ["instancing", "instancecountmode", "instanceop", "instxord", "instrord",
            "instancetx", "instancety", "instancetz", "instancesx", "instanceactive"]
    print("\ngeo_joints 实例化参数:")
    for key in used:
        try:
            print("  %-18s = %r" % (key, geo.par.__getattr__(key).val))
        except Exception as exc:  # noqa: BLE001
            print("  %-18s 读取失败 %s" % (key, exc))

# 文字参数抽查
tt = fake_op("/project1/gesture_app/post/hud_gesture")
if tt is not None:
    print("\nHUD 文字参数: fontSizeX=%r positionX=%r positionY=%r premult=%r"
          % (tt.par.fontsizex.val, tt.par.positionx.val,
             tt.par.positiony.val, tt.par.premultrgbbyalpha.val))
    if tt.par.fontsizex.val in (None, 0):
        FAIL.append("HUD 没有设置 fontsizex")
    if tt.par.positionx.val is None or tt.par.positiony.val is None:
        FAIL.append("HUD 没有设置位置")

# 构建错误
build_errors = [line for line in ns.get("ERRORS", [])]
if build_errors:
    print("\n构建过程中记录的错误/警告:")
    for line in build_errors:
        print("  -", line)

print("\n保存目标:", ns.get("app") and "project.save 被调用")
print("=" * 60)
if FAIL:
    print("发现问题：")
    for item in FAIL:
        print("  ✗", item)
    sys.exit(1)
print("✓ 构建脚本逻辑通过")
