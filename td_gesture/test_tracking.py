# -*- coding: utf-8 -*-
"""
离线自检：用 TouchDesigner 自带的 Python 验证
  1) 骨骼欧拉角数学
  2) MediaPipe 模型能否加载、空画面能否正常返回
  3) 摄像头能否取到帧并跑通推理（失败不致命）

运行：
  "D:\\工具\\TouchDesigner\\bin\\python.exe" test_tracking.py
"""

import os
import sys
import math
import random

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import numpy as np
import tracker_core as core

FAIL = []


def section(title):
    print("\n" + "=" * 60)
    print(title)
    print("=" * 60)


# ------------------------------------------------------------------ 1. 数学
section("1. 骨骼欧拉角数学自检")

random.seed(7)
worst = 0.0
for _ in range(500):
    v = [random.uniform(-1, 1) for _ in range(3)]
    n = math.sqrt(sum(c * c for c in v))
    if n < 1e-6:
        continue
    d = [c / n for c in v]
    rx, ry, rz = core.euler_align_y(d)
    R = core.rotation_matrix_xyz(rx, ry, rz)
    # R 的第二列就是局部 +Y 被旋转后的方向
    got = (R[0][1], R[1][1], R[2][1])
    err = math.sqrt(sum((got[i] - d[i]) ** 2 for i in range(3)))
    worst = max(worst, err)
print("500 个随机方向，最大对齐误差: %.3e" % worst)
if worst > 1e-6:
    FAIL.append("骨骼欧拉角误差过大")

# 退化方向
for d in [(0, 1, 0), (0, -1, 0), (1, 0, 0), (0, 0, -1)]:
    rx, ry, rz = core.euler_align_y(d)
    R = core.rotation_matrix_xyz(rx, ry, rz)
    got = (R[0][1], R[1][1], R[2][1])
    err = math.sqrt(sum((got[i] - d[i]) ** 2 for i in range(3)))
    print("  方向 %-12s → 欧拉 (%.1f, %.1f, %.1f) 误差 %.2e"
          % (d, rx, ry, rz, err))
    if err > 1e-6:
        FAIL.append("退化方向 %s 对齐失败" % (d,))

# 捏合检测（用合成关键点）
pts = [[0.5, 0.5, 0.0] for _ in range(21)]
pts[0] = [0.5, 0.8, 0.0]      # 手腕
pts[9] = [0.5, 0.5, 0.0]      # 中指根 → 手掌尺度 0.3
pts[4] = [0.45, 0.35, 0.0]    # 拇指尖
pts[8] = [0.47, 0.36, 0.0]    # 食指尖（很近）
det = core.PinchDetector()
on, ratio = det.update(0, pts)
print("捏合（指尖相距很近）: %s, ratio=%.3f" % (on, ratio))
if not on:
    FAIL.append("捏合检测应触发却没有")
pts[8] = [0.80, 0.20, 0.0]    # 食指尖拉远
off, ratio = det.update(0, pts)
print("松开（指尖拉开）: pinch=%s, ratio=%.3f" % (off, ratio))
if off:
    FAIL.append("捏合松开没有释放")

# ---------------------------------------------------------------- 形状控制器
section("1b. 形状控制器")

SHAPE_POS = {key: tuple(core.SHAPE_DEFS[key]["pos"]) for key in core.SHAPE_KEYS}
EXPECTED_POS = {"sq": (-1.60, -0.70), "ci": (1.55, 0.75),
                "tr": (1.55, -0.78), "ba": (0.0, 0.05)}
if SHAPE_POS != EXPECTED_POS:
    FAIL.append("四张图像的初始排布不符合设计位置")


def make_hand(pinched=False, dx=0.0, dy=0.0):
    """合成一只手：食指尖在 (0.06+dx, 0.46+dy)。"""
    pts = [
        [0.00, 0.00, 0.0],
        [0.02, 0.06, 0.0], [0.05, 0.14, 0.0],
        [0.07, 0.20, 0.0], [0.09, 0.24, 0.0],
    ]
    for mcp, x in ((5, 0.06), (9, 0.09), (13, 0.12), (17, 0.15)):
        pts += [[x, 0.28, 0.0], [x, 0.36, 0.0], [x, 0.42, 0.0], [x, 0.46, 0.0]]
    for mcp in (9, 13, 17):                      # 中指/无名指/小指弯曲
        pts[mcp + 2] = [pts[mcp][0], 0.32, 0.0]
        pts[mcp + 3] = [pts[mcp][0], 0.30, 0.0]
    pts[4] = [0.061, 0.451, 0.0] if pinched else [0.20, 0.20, 0.0]
    return [[p[0] + dx, p[1] + dy, p[2]] for p in pts]


def hand_at(x, y, pinched=False, slot=0):
    world = make_hand(pinched, x - 0.06, y - 0.46)
    return {"slot": slot, "world": world, "pinch": pinched,
            "ratio": core.pinch_ratio(world)}


def hands_at(p1, p2, pinched=False):
    return [hand_at(p1[0], p1[1], pinched, 0),
            hand_at(p2[0], p2[1], pinched, 1)]


ctrl = core.ShapeController()
print("初始位置:", {k: tuple(round(v, 2) for v in ctrl.states[k]["pos"][:2]) for k in core.SHAPE_KEYS})

# --- 就近选中 + 只动一个 ---
h = hand_at(*SHAPE_POS["ci"])
for _ in range(30):
    ctrl.update([h], 1 / 60.0)
print("指向圆形 → 选中:", ctrl.active, " 模式:", ctrl.mode)
if ctrl.mode != "MOVE":
    FAIL.append("单指没有进入 MOVE")
if ctrl.active != "ci":
    FAIL.append("就近选中不是圆形：%r" % ctrl.active)

before = {k: list(ctrl.states[k]["pos"]) for k in core.SHAPE_KEYS}
h2 = hand_at(SHAPE_POS["ci"][0] - 0.20, SHAPE_POS["ci"][1] - 0.20)
for _ in range(80):
    ctrl.update([h2], 1 / 60.0)
ci_pos = ctrl.states["ci"]["pos"]
expect_x = SHAPE_POS["ci"][0] - 0.20 * core.MOVE_GAIN
print("移动后圆形:", tuple(round(v, 3) for v in ci_pos[:2]),
      " 期望 x≈%.2f（1.8 倍增益）" % expect_x)
if abs(ci_pos[0] - expect_x) > 0.06:
    FAIL.append("移动增益不对：%.2f，期望 %.2f" % (ci_pos[0], expect_x))
for k in ("sq", "tr", "ba"):
    if any(abs(a - b) > 1e-9 for a, b in zip(before[k], ctrl.states[k]["pos"])):
        FAIL.append("未被选中的 %s 也动了" % k)
print("其余三个形状未动:", all(
    all(abs(a - b) < 1e-9 for a, b in zip(before[k], ctrl.states[k]["pos"]))
    for k in ("sq", "tr", "ba")))

# --- 够不到时不选中 ---
ctrl.reset()
for _ in range(30):
    ctrl.update([hand_at(3.0, 3.0)], 1 / 60.0)
print("指向场景外 → 选中:", ctrl.active, " 模式:", ctrl.mode)
if ctrl.active is not None:
    FAIL.append("离所有形状都远时不应选中任何形状")
if any(abs(ctrl.states[k]["pos"][0] - SHAPE_POS[k][0]) > 1e-9 for k in core.SHAPE_KEYS):
    FAIL.append("没选中时形状不该移动")

# --- 选中锁存 + 松手解锁 ---
ctrl.reset()
for _ in range(30):
    ctrl.update([hand_at(*SHAPE_POS["sq"])], 1 / 60.0)
if ctrl.active != "sq":
    FAIL.append("锁存测试：没选中方形")
for _ in range(20):
    ctrl.update([hand_at(0.0, 0.0)], 1 / 60.0)      # 手指移到中间，仍然是 MOVE 姿态
if ctrl.active != "sq":
    FAIL.append("手势进行中不应重新选中其它形状")
for _ in range(40):
    ctrl.update([], 1 / 60.0)                        # 双手离开
if ctrl.active is not None:
    FAIL.append("松手后应解除选中")
print("锁存/解锁 OK")

# --- 新的两手缩放 ---
ctrl.reset()
p1, p2 = (SHAPE_POS["ci"][0] - 0.20, SHAPE_POS["ci"][1]), (SHAPE_POS["ci"][0] + 0.20, SHAPE_POS["ci"][1])
two = hands_at(p1, p2)
for _ in range(30):
    ctrl.update(two, 1 / 60.0)
print("两手伸指 → 模式:", ctrl.mode, " 选中:", ctrl.active)
if ctrl.mode != "SCALE":
    FAIL.append("两手伸食指没有进入 SCALE")
if ctrl.active != "ci":
    FAIL.append("缩放没有选中圆形")

far = hands_at((SHAPE_POS["ci"][0] - 0.30, SHAPE_POS["ci"][1]),
               (SHAPE_POS["ci"][0] + 0.30, SHAPE_POS["ci"][1]))   # 距离 0.6 → 1.5 倍
for _ in range(80):
    ctrl.update(far, 1 / 60.0)
print("缩放后 uniform: %.3f（期望 1.5）" % ctrl.states["ci"]["uniform"])
if abs(ctrl.states["ci"]["uniform"] - 1.5) > 0.06:
    FAIL.append("两手距离缩放结果不对：%.2f" % ctrl.states["ci"]["uniform"])

# --- 双手捏合拉伸，图像保持正向 ---
ctrl.reset()
a = hand_at(SHAPE_POS["ci"][0] - 0.2, SHAPE_POS["ci"][1], pinched=True, slot=0)
b = hand_at(SHAPE_POS["ci"][0] + 0.2, SHAPE_POS["ci"][1], pinched=True, slot=1)
for _ in range(30):
    ctrl.update([a, b], 1 / 60.0)
print("双手捏合 → 模式:", ctrl.mode, " 选中:", ctrl.active)
if ctrl.mode != "STRETCH":
    FAIL.append("双手捏合没有进入 STRETCH")
b_up = hand_at(SHAPE_POS["ci"][0] - 0.2, SHAPE_POS["ci"][1] + 0.4, pinched=True, slot=1)
for _ in range(80):
    ctrl.update([a, b_up], 1 / 60.0)
if ctrl.channels()["ci"][3] != 0.0:
    FAIL.append("双手旋转时图像没有保持正向")
b_far = hand_at(SHAPE_POS["ci"][0] + 0.4, SHAPE_POS["ci"][1], pinched=True, slot=1)
for _ in range(80):
    ctrl.update([a, b_far], 1 / 60.0)
if ctrl.states["ci"]["stretch"] <= 1.35 or ctrl.channels()["ci"][3] != 0.0:
    FAIL.append("双手拉伸时尺寸或正向状态不对")

# --- 形状 → 音频 ---
c2, g1 = core.audio_params(2.0, 1.0, False)
c3, g2 = core.audio_params(1.0, 1.0, True)
c4, g3 = core.audio_params(1.0, 0.25, False)
c5, g4 = core.audio_params(10.0, 10.0, True)
print("拉伸2倍→截止=%.0f Hz; 选中增益=%.3f > 普通=%.3f; 小尺寸增益=%.3f" % (
    c2, g2, g1, g3))
if not (c2 > c3):
    FAIL.append("长宽比 → 截止频率的映射顺序不对")
if not (g2 > g1 > g3):
    FAIL.append("音量映射顺序不对")
if c5 > core.AUDIO_CUTOFF_RANGE[1] + 1e-6 or g4 > core.AUDIO_GAIN_MAX + 1e-9:
    FAIL.append("音频参数没有被夹紧")

# --- 握拳 = 无动作 ---
ctrl.reset()


def make_fist(dx=0.0, dy=0.0):
    pts = make_hand(False, dx, dy)
    for mcp in (5, 9, 13, 17):                 # 四指全部弯曲
        pts[mcp + 2] = [pts[mcp][0], 0.32, 0.0]
        pts[mcp + 3] = [pts[mcp][0], 0.30, 0.0]
    pts[4] = [0.061, 0.451, 0.0]               # 拇指贴近，捏合检测可能误报
    return pts


fist = {"slot": 0, "world": make_fist(), "pinch": True, "ratio": 0.03}
for _ in range(45):
    ctrl.update([fist], 1 / 60.0)
print("握拳 → 模式:", ctrl.mode, " 选中:", ctrl.active, " 是拳头:",
      core.is_fist(fist["world"]))
if ctrl.mode != "IDLE":
    FAIL.append("握拳不应进入任何模式")
if ctrl.active is not None:
    FAIL.append("握拳不应选中形状")

fist2 = {"slot": 1, "world": make_fist(0.5, 0.0), "pinch": True, "ratio": 0.03}
for _ in range(45):
    ctrl.update([fist, fist2], 1 / 60.0)
print("两只手握拳 → 模式:", ctrl.mode)
if ctrl.mode != "IDLE":
    FAIL.append("两只手握拳不应触发拉伸")
if any(abs(ctrl.states[k]["pos"][0] - SHAPE_POS[k][0]) > 1e-9 for k in core.SHAPE_KEYS):
    FAIL.append("握拳时形状不该移动")

# --- 复位 ---
ctrl.reset()
ok_reset = all(abs(ctrl.states[k]["pos"][0] - SHAPE_POS[k][0]) < 1e-9
               for k in core.SHAPE_KEYS)
print("复位:", ok_reset, " 选中:", ctrl.active)
if not ok_reset or ctrl.active is not None:
    FAIL.append("reset 没有恢复初始状态")

# --- 背景光点 / 拖尾历史 ---
dots = core.DotField()
rows = dots.rows(0.0)
tw0 = [round(r[3], 4) for r in rows]
tw1 = [round(r[3], 4) for r in dots.rows(1.0)]
print("光点数量:", len(rows), " 尺寸变化（有闪烁）:", tw0 != tw1)
if len(rows) != core.DOT_COUNT:
    FAIL.append("背景光点数量不对")
if tw0 == tw1:
    FAIL.append("背景光点没有闪烁")

th = core.TrailHistory()
w = [[i * 0.01, i * 0.02, 0.0] for i in range(21)]
for k in range(5):
    th.push(0, w)
ok_trail = th.at(0, 3) is not None and th.at(0, 9) is None
print("拖尾历史: 3 帧前有=%s, 9 帧前有=%s" % (th.at(0, 3) is not None, th.at(0, 9) is not None))
if not ok_trail:
    FAIL.append("拖尾历史深度不对")

# 粒子系统
ps = core.ParticleSystem(capacity=128)
ps.emit((0.1, 0.2, 0.3), count=24)
for _ in range(30):
    ps.step(1 / 60.0)
rows = ps.as_rows()
print("粒子池: 发射 24 个，0.5s 后剩 %d 个活跃，输出行数 %d"
      % (sum(1 for r in rows if r[4] > 0), len(rows)))
if len(rows) != 128:
    FAIL.append("粒子输出行数不等于 capacity")

# ------------------------------------------------------------------ 2. 模型
section("2. MediaPipe 模型加载")

try:
    import mediapipe as mp
    from mediapipe.tasks import python as mpp
    from mediapipe.tasks.python import vision
    print("mediapipe 版本:", mp.__version__)
except Exception as exc:  # noqa: BLE001
    print("无法 import mediapipe:", exc)
    FAIL.append("mediapipe 导入失败")
    raise SystemExit(1)

MODEL = os.path.join(HERE, "models", "gesture_recognizer.task")
if not os.path.isfile(MODEL):
    print("找不到模型:", MODEL)
    FAIL.append("缺少 gesture_recognizer.task")
    raise SystemExit(1)
print("模型文件: %s (%.1f MB)" % (MODEL, os.path.getsize(MODEL) / 1e6))

recognizer = None
try:
    # 注意：项目路径含中文，MediaPipe 的 C++ 文件读取打不开中文路径，
    # 因此用 Python 读成 bytes，走 model_asset_buffer。
    with open(MODEL, "rb") as fh:
        model_buffer = fh.read()
    print("模型已读入内存: %.1f MB" % (len(model_buffer) / 1e6))
    options = vision.GestureRecognizerOptions(
        base_options=mpp.BaseOptions(model_asset_buffer=model_buffer),
        running_mode=vision.RunningMode.VIDEO,
        num_hands=2,
        min_hand_detection_confidence=0.5,
        min_hand_presence_confidence=0.5,
        min_tracking_confidence=0.5,
    )
    recognizer = vision.GestureRecognizer.create_from_options(options)
    print("GestureRecognizer 创建成功")
except Exception as exc:  # noqa: BLE001
    print("GestureRecognizer 创建失败:", exc)
    FAIL.append("GestureRecognizer 创建失败")

# 空画面推理（黑色）
if recognizer is not None:
    try:
        blank = np.zeros((480, 640, 3), dtype=np.uint8)
        result = recognizer.recognize_for_video(
            mp.Image(image_format=mp.ImageFormat.SRGB, data=blank), 0)
        print("空画面推理 OK：检测到 %d 只手（预期 0）" % len(result.hand_landmarks))
        attrs = [a for a in dir(result) if not a.startswith("_") and not a.startswith("to_")]
        print("结果字段:", attrs)
    except Exception as exc:  # noqa: BLE001
        print("空画面推理失败:", exc)
        FAIL.append("空画面推理失败")

# ------------------------------------------------------------------ 3. 摄像头
section("3. 摄像头实拍推理（可选）")

frame = None
try:
    import cv2
    cap = cv2.VideoCapture(0, cv2.CAP_DSHOW)
    if not cap.isOpened():
        cap.release()
        cap = cv2.VideoCapture(0)
    if cap.isOpened():
        for _ in range(20):          # 预热，让曝光稳定
            ok, img = cap.read()
            if ok:
                frame = img
        cap.release()
        if frame is not None:
            print("摄像头取帧成功:", frame.shape)
            # 路径含中文，cv2.imwrite 会失败，改用 imencode + 普通文件写入
            ok, encoded = cv2.imencode(".jpg", frame)
            if ok:
                with open(os.path.join(HERE, "test_frame.jpg"), "wb") as fh:
                    fh.write(encoded.tobytes())
                print("已保存 test_frame.jpg，可以直接打开看摄像头画面")
    if frame is None:
        print("摄像头打不开（可能被其它软件占用），跳过实拍推理")
except Exception as exc:  # noqa: BLE001
    print("摄像头测试跳过:", exc)

if frame is not None and recognizer is not None:
    try:
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        rgb = np.ascontiguousarray(rgb)
        result = recognizer.recognize_for_video(
            mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb), 33)
        print("实拍推理 OK：检测到 %d 只手" % len(result.hand_landmarks))
        for i, lms in enumerate(result.hand_landmarks):
            coords = [(lm.x, lm.y, lm.z) for lm in lms]
            ws = [core.landmark_to_world(*c) for c in coords]
            bones = [core.bone_transform(ws[a], ws[b]) for a, b in core.BONES]
            ok_bones = sum(1 for b in bones if b is not None)
            label = "?"
            if result.gestures and i < len(result.gestures) and result.gestures[i]:
                label = result.gestures[i][0].category_name
            print("  手 %d: 21 个关键点, %d 根骨头, 手势=%s" % (i, ok_bones, label))
            if len(lms) != 21:
                FAIL.append("关键点数量不是 21")
    except Exception as exc:  # noqa: BLE001
        print("实拍推理失败:", exc)
        FAIL.append("实拍推理失败")

# ------------------------------------------------------------------ 总结
section("结果")
if FAIL:
    print("发现问题：")
    for item in FAIL:
        print("  ✗", item)
    sys.exit(1)
print("✓ 全部通过")
