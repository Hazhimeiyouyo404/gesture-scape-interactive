# -*- coding: utf-8 -*-
"""
用假的 TouchDesigner 环境跑一遍 Callbacks DAT 的代码，
提前抓出 Python 层面的错误（变量名、逻辑、通道数量等）。

运行：
  "D:\\工具\\TouchDesigner\\bin\\python.exe" test_callbacks.py
"""

import os
import sys
import time

import numpy as np
import cv2

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT_DIR = os.path.dirname(HERE)
sys.path.insert(0, HERE)

CORE_FILE = os.path.join(HERE, "tracker_core.py")
TD_FILE = os.path.join(HERE, "tracker_td.py")
TEST_IMG = os.path.join(os.environ.get("TEMP", "C:/Temp"), "test_hand.jpg")

FAIL = []


# ------------------------------------------------------------------ 假 TD 对象
class FakePar(object):
    def __init__(self, value):
        self._v = value

    def eval(self):
        return self._v


class FakePars(object):
    def __init__(self, **kwargs):
        for key, value in kwargs.items():
            object.__setattr__(self, key, FakePar(value))

    def __setattr__(self, key, value):
        # 模拟 TD：给参数赋值后仍然是一个 Parameter，可以 .eval()
        if not isinstance(value, FakePar):
            value = FakePar(value)
        object.__setattr__(self, key, value)


class FakeNode(object):
    def __init__(self, path, **pars):
        self.path = path
        self.par = FakePars(**pars)


class FakeCamera(FakeNode):
    def __init__(self, path, image_rgb):
        FakeNode.__init__(self, path)
        self.image = image_rgb

    def numpyArray(self):
        arr = self.image.astype(np.float32) / 255.0
        rgba = np.concatenate([arr, np.ones(arr.shape[:2] + (1,), np.float32)], axis=2)
        return np.ascontiguousarray(rgba)


class FakeChan(object):
    def __init__(self, name):
        self.name = name
        self._vals = None

    @property
    def vals(self):
        return self._vals

    @vals.setter
    def vals(self, values):
        self._vals = np.asarray(values, dtype=np.float32)


class FakeScriptOp(object):
    def __init__(self):
        self.chans = []
        self.numSamples = 1

    def __getitem__(self, index):
        return self.chans[index]

    def __len__(self):
        return len(self.chans)

    def clear(self):
        self.chans = []

    def appendChan(self, name=""):
        chan = FakeChan(name)
        self.chans.append(chan)
        return chan

    def by_name(self):
        return {c.name: c for c in self.chans}


class FakeProject(object):
    def __init__(self, folder):
        self.folder = folder


def make_namespace(camera_image):
    status = FakeNode("./status")
    nodes = {
        "../src/cam_small": FakeCamera("../src/cam_small", camera_image),
        "../post/hud_gesture": FakeNode("../post/hud_gesture", text=""),
        "../post/hud_info": FakeNode("../post/hud_info", text=""),
        "./status": status,
    }

    def fake_op(path):
        return nodes.get(path)

    ns = {
        "__name__": "td_callbacks",
        "op": fake_op,
        "project": FakeProject(PROJECT_DIR),
    }
    return ns, nodes


def load_code():
    with open(CORE_FILE, encoding="utf-8") as fh:
        core = fh.read()
    with open(TD_FILE, encoding="utf-8") as fh:
        td = fh.read()
    return core + "\n\n" + td


# ------------------------------------------------------------------ 测试
frame = cv2.imread(TEST_IMG)
if frame is None:
    print("找不到测试图片:", TEST_IMG, "—— 先运行 test_tracking.py 生成/下载")
    sys.exit(1)
rgb = cv2.cvtColor(cv2.resize(frame, (640, 480)), cv2.COLOR_BGR2RGB)
print("测试图片:", frame.shape, "→ 送入识别:", rgb.shape)

ns, nodes = make_namespace(rgb)
exec(compile(load_code(), "callbacks_dat", "exec"), ns)
# 假的 numpyArray 给的是从上到下的数组，和真实 TD 相反
ns["SOURCE_BOTTOM_UP"] = False
# 测试环境不启用 OpenCV 摄像头兜底（否则真会去开摄像头）
ns["STATE"]["cv2_failed"] = True


def set_image(img):
    """换摄像头画面，并把新的假节点挂到全局 op() 上。"""
    global nodes
    new_ns, new_nodes = make_namespace(img)
    ns["op"] = new_ns["op"]
    nodes = new_nodes
    return new_nodes

script_op = FakeScriptOp()

print("\n--- 预热（等待后台线程出结果）---")
t0 = time.perf_counter()
ns["onCook"](script_op)                       # 第一次：加载模型、启动线程
print("首次 cook: %.0f ms" % ((time.perf_counter() - t0) * 1000))
cook_times = []
for _ in range(80):
    t0 = time.perf_counter()
    ns["onCook"](script_op)
    cook_times.append((time.perf_counter() - t0) * 1000)
    time.sleep(0.016)
print("预热后 cook 平均: %.2f ms（同步模式下这里会是 40–60ms）" % np.mean(cook_times))

chans = script_op.by_name()
print("通道数:", len(chans))
expected = (set(ns["JOINT_CHANS"]) | set(ns["BONE_CHANS"]) | set(ns["PART_CHANS"])
            | set(ns["INFO_CHANS"]) | set(ns["BOX_CHANS"])
            | set(ns["AUDIO_CHANS"])
            | set(ns["TRAIL_CHANS"]) | set(ns["DOT_CHANS"]))
missing = expected - set(chans)
if missing:
    FAIL.append("缺少通道: %s" % sorted(missing))

lengths = {c.name: len(c.vals) for c in script_op.chans if c.vals is not None}
bad_len = [n for n, ln in lengths.items() if ln != 128]
if bad_len:
    FAIL.append("通道长度不是 128: %s" % bad_len[:5])

active = chans["j_active"].vals
print("关节 active 数量:", int((active > 0).sum()), "(预期 21)")
if int((active > 0).sum()) != 21:
    FAIL.append("关节 active 数量不对")

bones_active = int((chans["b_active"].vals > 0).sum())
print("骨骼 active 数量:", bones_active, "(预期 21)")
if bones_active != 21:
    FAIL.append("骨骼 active 数量不对")

print("hands 通道:", chans["hands"].vals[0])

print("形状通道: sq=(%.2f, %.2f, %.2f)  sel=%r" % (
    float(chans["sq_tx"].vals[0]), float(chans["sq_ty"].vals[0]),
    float(chans["sq_tz"].vals[0]), float(chans["sel"].vals[0])))
if abs(float(chans["sq_tx"].vals[0]) + 1.15) > 1e-3:
    FAIL.append("sq_tx 初始值不是 -1.15")
if abs(float(chans["sq_ty"].vals[0]) - 0.68) > 1e-3:
    FAIL.append("sq_ty 初始值不是 0.68")
if abs(float(chans["sq_tz"].vals[0]) + 0.6) > 1e-3:
    FAIL.append("sq_tz 初始值不是 -0.6")
if abs(float(chans["sq_sx"].vals[0]) - 1.0) > 1e-3:
    FAIL.append("sq_sx 初始值不是 1.0")
dots_active = int((chans["d_active"].vals > 0).sum())
trail_active = int((chans["t_active"].vals > 0).sum())
print("光点 active=%d（预期 %d）  拖尾 active=%d" % (
    dots_active, ns["DOT_COUNT"], trail_active))
if dots_active != ns["DOT_COUNT"]:
    FAIL.append("背景光点数量不对")
if trail_active > 126:
    FAIL.append("拖尾实例数超过 128")

print("音频通道: sq_cutoff=%.0f Hz  sq_gain=%.3f  ci_cutoff=%.0f Hz" % (
    float(chans["sq_cutoff"].vals[0]), float(chans["sq_gain"].vals[0]),
    float(chans["ci_cutoff"].vals[0])))
if abs(float(chans["sq_cutoff"].vals[0]) - 1600.0) > 1.0:
    FAIL.append("sq_cutoff 初始值不是 1600 Hz")
if not (0.03 <= float(chans["sq_gain"].vals[0]) <= 0.30):
    FAIL.append("sq_gain 超出范围")

hud_text = nodes["../post/hud_gesture"].par.text._v
hud_info = nodes["../post/hud_info"].par.text._v
print("HUD 手势:", repr(hud_text))
print("HUD 信息:", repr(hud_info))

# 检查关节位置是否落在合理范围
tz = chans["j_tz"].vals[:21]
print("关节 z 范围: %.3f .. %.3f" % (tz.min(), tz.max()))

# ---------------------------------------------------------------- 连续帧
print("\n--- 连续 40 帧（模拟摄像头抖动）---")
rng = np.random.RandomState(0)
times = []
for i in range(40):
    jitter = rng.normal(0, 0.35, rgb.shape)
    img = np.clip(rgb.astype(np.float32) + jitter, 0, 255).astype(np.uint8)
    set_image(img)
    t0 = time.perf_counter()
    ns["onCook"](script_op)
    times.append((time.perf_counter() - t0) * 1000)
    time.sleep(0.016)

print("主线程每帧耗时: 平均 %.2f ms / 最大 %.2f ms" % (np.mean(times), np.max(times)))
if np.mean(times) > 25:
    FAIL.append("主线程单帧耗时过高（>25ms）")

# ---------------------------------------------------------------- 空画面
print("\n--- 空画面（手应消失并淡出）---")
set_image(np.zeros_like(rgb))
for _ in range(40):
    ns["onCook"](script_op)
    time.sleep(0.01)
chans = script_op.by_name()
print("空画面后 joints active:", int((chans["j_active"].vals > 0).sum()))
print("空画面 HUD:", repr(nodes["../post/hud_gesture"].par.text._v))
if nodes["../post/hud_gesture"].par.text._v != "举起手  SHOW YOUR HAND":
    FAIL.append("空画面 HUD 文案不对")

# ---------------------------------------------------------------- 总结
print("\n" + "=" * 60)
if FAIL:
    print("发现问题：")
    for item in FAIL:
        print("  ✗", item)
    sys.exit(1)
print("✓ 回调代码全部通过")
