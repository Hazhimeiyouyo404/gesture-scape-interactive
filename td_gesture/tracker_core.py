# -*- coding: utf-8 -*-
"""
手势骨架 · 纯 Python 数学核心
================================
这里不含 TouchDesigner、也不含 MediaPipe，可以被离线测试脚本直接 import。
构建脚本会把这个文件的内容原样拼进 TD 的 Callbacks DAT。
"""

import math
import random

# ---------------------------------------------------------------- 常量

NUM_HANDS = 2
NUM_LMS = 21

# MediaPipe 手部关键点索引
WRIST = 0
THUMB_TIP = 4
INDEX_TIP = 8
MIDDLE_TIP = 12
RING_TIP = 16
PINKY_TIP = 20

# MediaPipe 官方 HAND_CONNECTIONS（21 根骨头）
BONES = [
    (0, 1), (1, 2), (2, 3), (3, 4),        # 拇指
    (0, 5), (5, 6), (6, 7), (7, 8),        # 食指
    (5, 9), (9, 10), (10, 11), (11, 12),   # 中指
    (9, 13), (13, 14), (14, 15), (15, 16), # 无名指
    (13, 17), (17, 18), (18, 19), (19, 20),# 小指
    (0, 17),                               # 手掌外缘
]
NUM_BONES = len(BONES)

# 关节球的基础大小（世界单位），指尖略大，掌根略小
JOINT_SCALE = [
    1.15, 1.05, 0.95, 0.90, 1.35,   # 0–4 手腕 + 拇指
    1.05, 0.95, 0.92, 1.30,         # 5–8 食指
    1.05, 0.95, 0.92, 1.32,         # 9–12 中指
    1.05, 0.95, 0.92, 1.28,         # 13–16 无名指
    1.05, 0.95, 0.92, 1.25,         # 17–20 小指
]

# MediaPipe 识别的手势 → (中文, 英文)
GESTURE_LABELS = {
    "Closed_Fist":  ("握拳", "FIST"),
    "Open_Palm":    ("张开", "OPEN PALM"),
    "Pointing_Up":  ("指向", "POINT"),
    "Thumb_Down":   ("拇指向下", "THUMB DOWN"),
    "Thumb_Up":     ("拇指向上", "THUMB UP"),
    "Victory":      ("剪刀手", "VICTORY"),
    "ILoveYou":     ("爱你", "I LOVE YOU"),
    "None":         ("", ""),
}
PINCH_LABEL = ("捏合", "PINCH")


# ---------------------------------------------------------------- 向量 / 旋转

def _clamp(v, lo, hi):
    return lo if v < lo else (hi if v > hi else v)


def _length(v):
    return math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2])


def _sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def distance(a, b):
    return _length(_sub(a, b))


def rotation_matrix_xyz(rx_deg, ry_deg, rz_deg):
    """TD 的 instrord='xyz' 对应 R = Rz * Ry * Rx（弧度内部计算）。"""
    a, b, g = map(math.radians, (rx_deg, ry_deg, rz_deg))
    ca, sa = math.cos(a), math.sin(a)
    cb, sb = math.cos(b), math.sin(b)
    cg, sg = math.cos(g), math.sin(g)
    return [
        [cg * cb, cg * sb * sa - sg * ca, cg * sb * ca + sg * sa],
        [sg * cb, sg * sb * sa + cg * ca, sg * sb * ca - cg * sa],
        [-sb, cb * sa, cb * ca],
    ]


def euler_from_matrix_xyz(R):
    """R = Rz*Ry*Rx → 欧拉角（度），与 TD instrord='xyz' 匹配。"""
    sb = _clamp(-R[2][0], -1.0, 1.0)
    beta = math.asin(sb)
    if abs(abs(sb) - 1.0) < 1e-6:          # 万向锁：令 alpha = 0
        alpha = 0.0
        gamma = math.atan2(-R[0][1], R[1][1])
    else:
        alpha = math.atan2(R[2][1], R[2][2])
        gamma = math.atan2(R[1][0], R[0][0])
    return (math.degrees(alpha), math.degrees(beta), math.degrees(gamma))


def euler_align_y(direction):
    """求一组欧拉角，使局部 +Y 轴对准 direction（最短弧旋转）。"""
    dx, dy, dz = direction
    n = math.sqrt(dx * dx + dy * dy + dz * dz)
    if n < 1e-9:
        return (0.0, 0.0, 0.0)
    dx, dy, dz = dx / n, dy / n, dz / n
    dot = _clamp(dy, -1.0, 1.0)
    angle = math.acos(dot)

    if angle < 1e-6:
        return (0.0, 0.0, 0.0)
    if math.pi - angle < 1e-6:             # 正好反向：绕 X 转 180°
        return (180.0, 0.0, 0.0)

    # axis = cross((0,1,0), d) = (dz, 0, -dx)
    ax, az = dz, -dx
    an = math.hypot(ax, az)
    ax, az = ax / an, az / an

    c, s = math.cos(angle), math.sin(angle)
    t = 1.0 - c
    R = [
        [t * ax * ax + c,     t * ax * 0.0 - s * az, t * ax * az + s * 0.0],
        [t * ax * 0.0 + s * az, t * 0.0 + c,        t * 0.0 * az - s * ax],
        [t * ax * az - s * 0.0, t * 0.0 * az + s * ax, t * az * az + c],
    ]
    return euler_from_matrix_xyz(R)


def bone_transform(a, b):
    """返回 (中点, 长度, (rx, ry, rz))；退化情况返回 None。"""
    d = _sub(b, a)
    length = _length(d)
    if length < 1e-7:
        return None
    mid = ((a[0] + b[0]) * 0.5, (a[1] + b[1]) * 0.5, (a[2] + b[2]) * 0.5)
    return mid, length, euler_align_y(d)


# ---------------------------------------------------------------- 坐标映射

# 手部在舞台上的整体大小（想大一点就调大这三个数）
STAGE_SCALE_X = 4.65
STAGE_SCALE_Y = 2.63
STAGE_SCALE_Z = 1.70


def landmark_to_world(x, y, z, sx=None, sy=None, sz=None):
    """MediaPipe 归一化坐标 → 世界坐标（镜像：手向右动，画面向右）。"""
    sx = STAGE_SCALE_X if sx is None else sx
    sy = STAGE_SCALE_Y if sy is None else sy
    sz = STAGE_SCALE_Z if sz is None else sz
    return ((0.5 - x) * sx, (0.5 - y) * sy, -z * sz)


class HandSmoother(object):
    """按时间常数做指数平滑，压制关键点抖动。"""

    def __init__(self, num_hands=NUM_HANDS, tau=0.045):
        self.tau = tau
        self.prev = [None] * num_hands

    def reset(self, index=None):
        if index is None:
            self.prev = [None] * len(self.prev)
        else:
            self.prev[index] = None

    def update(self, index, points, dt):
        if dt <= 0:
            alpha = 1.0
        else:
            alpha = 1.0 - math.exp(-dt / max(1e-4, self.tau))
        alpha = _clamp(alpha, 0.08, 1.0)
        prev = self.prev[index]
        if prev is None or len(prev) != len(points):
            self.prev[index] = [list(p) for p in points]
            return [list(p) for p in points]
        out = []
        for cur, old in zip(points, prev):
            out.append([cur[k] * alpha + old[k] * (1.0 - alpha) for k in range(3)])
        self.prev[index] = out
        return out


class GestureStabilizer(object):
    """连续 N 帧一致才切换手势名，避免闪烁。"""

    def __init__(self, hold=4, num_hands=NUM_HANDS):
        self.hold = hold
        self.current = [None] * num_hands
        self.candidate = [None] * num_hands
        self.count = [0] * num_hands

    def update(self, index, label):
        if label == self.candidate[index]:
            self.count[index] += 1
        else:
            self.candidate[index] = label
            self.count[index] = 1
        if self.count[index] >= self.hold:
            self.current[index] = label
        return self.current[index]


# ---------------------------------------------------------------- 捏合
def hand_scale(points):
    """以「手腕 → 中指根」作为手掌尺度，让各种手型/远近都使用同一阈值。"""
    s = distance(points[0], points[9])
    return s if s > 1e-6 else 0.15


class PinchDetector(object):
    """拇指尖与食指尖的归一化距离，按手掌尺度缩放后再判阈值。"""

    def __init__(self, on_ratio=0.45, off_ratio=0.72):
        self.on_ratio = on_ratio
        self.off_ratio = off_ratio
        self.state = [False] * NUM_HANDS

    def update(self, index, points):
        ratio = distance(points[THUMB_TIP], points[INDEX_TIP]) / hand_scale(points)
        if self.state[index]:
            if ratio > self.off_ratio:
                self.state[index] = False
        else:
            if ratio < self.on_ratio:
                self.state[index] = True
        return self.state[index], ratio


# ---------------------------------------------------------------- 粒子
class ParticleSystem(object):
    """指尖迸发的粒子池：位置、速度、寿命、大小。"""

    def __init__(self, capacity=128, gravity=-1.2, drag=1.6):
        self.capacity = capacity
        self.gravity = gravity
        self.drag = drag
        self.particles = []

    def emit(self, pos, count=24, speed=0.9, size=0.020, life=0.85):
        room = self.capacity - len(self.particles)
        count = max(0, min(count, room))
        for _ in range(count):
            # 球面随机方向
            theta = random.uniform(0.0, math.tau)
            phi = math.acos(random.uniform(-1.0, 1.0))
            sp = speed * random.uniform(0.35, 1.0)
            vx = math.sin(phi) * math.cos(theta) * sp
            vy = math.sin(phi) * math.sin(theta) * sp + speed * 0.35
            vz = math.cos(phi) * sp
            lf = life * random.uniform(0.6, 1.15)
            self.particles.append({
                "p": [pos[0], pos[1], pos[2]],
                "v": [vx, vy, vz],
                "life": lf,
                "max": lf,
                "size": size * random.uniform(0.6, 1.4),
            })

    def step(self, dt):
        if dt <= 0:
            return
        keep = []
        damping = math.exp(-self.drag * dt)
        for part in self.particles:
            part["v"][1] += self.gravity * dt
            for k in range(3):
                part["v"][k] *= damping
                part["p"][k] += part["v"][k] * dt
            part["life"] -= dt
            if part["life"] > 0.0:
                keep.append(part)
        self.particles = keep

    def as_rows(self):
        """输出 [(x, y, z, size, active), ...]，长度恰好等于 capacity。"""
        rows = []
        for part in self.particles:
            t = _clamp(part["life"] / part["max"], 0.0, 1.0)
            rows.append((part["p"][0], part["p"][1], part["p"][2],
                         part["size"] * (0.35 + 0.65 * t), t))
        while len(rows) < self.capacity:
            rows.append((0.0, 0.0, 0.0, 0.0, 0.0))
        return rows


# ---------------------------------------------------------------- 手指姿态
# (MCP, PIP, TIP)：用 PIP 处的夹角判断手指伸/弯，比单纯距离更稳
FINGER_JOINTS = ((5, 6, 8), (9, 10, 12), (13, 14, 16), (17, 18, 20))


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def joint_angle(a, b, c):
    """b 点处的夹角（度）。"""
    v1 = (a[0] - b[0], a[1] - b[1], a[2] - b[2])
    v2 = (c[0] - b[0], c[1] - b[1], c[2] - b[2])
    n1 = _length(v1)
    n2 = _length(v2)
    if n1 < 1e-9 or n2 < 1e-9:
        return 180.0
    return math.degrees(math.acos(_clamp(_dot(v1, v2) / (n1 * n2), -1.0, 1.0)))


def finger_angles(points):
    """[食指, 中指, 无名指, 小指] 在 PIP 处的夹角（伸展≈180°，弯曲≈60°）。"""
    return [joint_angle(points[m], points[p], points[t])
            for (m, p, t) in FINGER_JOINTS]


def fingers_extended(points, straight=150.0):
    return [a > straight for a in finger_angles(points)]


def index_only_pose(points, straight=150.0, curled=105.0):
    """只伸出食指：食指接近伸直，其余三指明显弯曲。"""
    angles = finger_angles(points)
    return angles[0] > straight and all(a < curled for a in angles[1:])


def pinch_ratio(points):
    """拇指尖到食指尖的距离 / 手掌尺度。"""
    return distance(points[THUMB_TIP], points[INDEX_TIP]) / hand_scale(points)


# ---------------------------------------------------------------- 形状控制器
# 四个形状，一次只操作一个：手势开始时就近选中
SHAPE_KEYS = ("sq", "ci", "tr", "ba")
SHAPE_NAMES = {"sq": "树", "ci": "风筝", "tr": "鸟", "ba": "人群"}
# 手部坐标覆盖画面四边，图像使用原始尺寸和排布。
SHAPE_DEFS = {
    "sq": {"pos": (-1.60, -0.70), "half": (0.63, 0.72)},
    "ci": {"pos": (1.55, 0.75), "half": (0.56, 0.68)},
    "tr": {"pos": (1.55, -0.78), "half": (0.41, 0.44)},
    "ba": {"pos": (0.0, 0.05), "half": (0.73, 0.60)},
}
SHAPE_Z = -0.6
SELECT_RADIUS = 0.90          # 与原尺寸图像匹配
SELECT_RELEASE = 0.40         # 连续 IDLE 多久后解除选中
MOVE_GAIN = 0.72              # 抵消手部坐标映射的放大
POS_TAU = 0.035               # 位置平滑
SIZE_TAU = 0.09               # 尺寸平滑
SCALE_RANGE = (0.60, 1.80)
STRETCH_RANGE = (0.70, 1.50)
MOVE_LIMIT = (2.0, 1.15)      # 允许移动到接近画面四边
MODE_ENTER = 0.15             # 进入新模式要稳定这么久
MODE_HOLD = 0.22              # 离开模式/掉到 IDLE 的宽限
HIGHLIGHT_SCALE = 1.08
HIGHLIGHT_Z = 0.08


def is_fist(points, curled=100.0):
    """握拳：四指全部弯曲。用来把「无动作」变成一个明确的防误触手势。"""
    return all(a < curled for a in finger_angles(points))


def index_pointing(points, straight=150.0):
    """食指是否伸出（比 index_only_pose 宽松，不要求其它手指弯曲）。"""
    return finger_angles(points)[0] > straight


class ShapeController(object):
    """四个形状的操作状态机。

    hands: [{"slot":0/1, "world":[21 个世界坐标], "pinch":bool, "ratio":float}, ...]
    """

    def __init__(self):
        self.reset()

    def reset(self):
        self.states = {}
        for key in SHAPE_KEYS:
            x, y = SHAPE_DEFS[key]["pos"]
            self.states[key] = {
                "pos": [x, y, SHAPE_Z],
                "pos_target": [x, y, SHAPE_Z],
                "uniform": 1.0, "uniform_target": 1.0,
                "stretch": 1.0, "stretch_target": 1.0,
            }
        self.mode = "IDLE"
        self.active = None
        self._base = None
        self._pending = None
        self._pending_t = 0.0
        self._idle_time = 0.0

    # ---------------------------------------------------------- 手势判定
    @staticmethod
    def _two_points(mode, hands):
        pts = []
        for hand in hands[:2]:
            w = hand["world"]
            if mode == "STRETCH":
                pts.append([(w[THUMB_TIP][k] + w[INDEX_TIP][k]) * 0.5 for k in range(3)])
            else:
                pts.append(list(w[INDEX_TIP]))
        return pts[0], pts[1]

    def _detect(self, hands):
        """返回模式名；返回 None 表示「模糊帧，保持当前模式」。"""
        pinching = [h for h in hands if h.get("pinch")]
        if len(hands) >= 2 and len(pinching) >= 2:
            return "STRETCH"
        if len(hands) >= 2:
            if not pinching and all(index_pointing(h["world"]) for h in hands[:2]):
                return "SCALE"
            return None
        if len(hands) == 1 and not pinching and index_only_pose(hands[0]["world"]):
            return "MOVE"
        return "IDLE"

    # ---------------------------------------------------------- 选中
    def _anchor(self, mode, hands):
        if mode == "MOVE" and hands:
            tip = hands[0]["world"][INDEX_TIP]
            return (tip[0], tip[1])
        if mode in ("SCALE", "STRETCH") and len(hands) >= 2:
            a, b = self._two_points(mode, hands)
            return ((a[0] + b[0]) * 0.5, (a[1] + b[1]) * 0.5)
        return None

    def _select(self, anchor):
        """按形状当前 XY 位置就近选中；超出半径则本次不操作任何形状。"""
        best = None
        best_d = SELECT_RADIUS
        for key in SHAPE_KEYS:
            pos = self.states[key]["pos"]
            d = math.hypot(pos[0] - anchor[0], pos[1] - anchor[1])
            if d < best_d:
                best, best_d = key, d
        self.active = best

    @staticmethod
    def _clamp_for(x, y):
        # 只限制形状中心：保证拖到任何位置手指都能够到，
        # 放大后允许超出画面边缘（比「卡死够不到」更合理）
        return (_clamp(x, -MOVE_LIMIT[0], MOVE_LIMIT[0]),
                _clamp(y, -MOVE_LIMIT[1], MOVE_LIMIT[1]))

    def _make_base(self, mode, hands):
        if self.active is None:
            return None
        st = self.states[self.active]
        if mode == "MOVE" and hands:
            tip = hands[0]["world"][INDEX_TIP]
            return {"tip": (tip[0], tip[1]), "pos": (st["pos"][0], st["pos"][1])}
        if mode == "SCALE" and len(hands) >= 2:
            a, b = self._two_points(mode, hands)
            d = math.hypot(b[0] - a[0], b[1] - a[1])
            if d < 1e-3:
                return None
            return {"dist": d, "uniform": st["uniform"]}
        if mode == "STRETCH" and len(hands) >= 2:
            a, b = self._two_points(mode, hands)
            d = math.hypot(b[0] - a[0], b[1] - a[1])
            if d < 1e-3:
                return None
            return {"dist": d, "stretch": st["stretch"]}
        return None

    def _switch(self, mode, hands):
        self.mode = mode
        self._pending = None
        self._pending_t = 0.0
        if mode != "IDLE" and self.active is None:
            anchor = self._anchor(mode, hands)
            if anchor is not None:
                self._select(anchor)
        self._base = self._make_base(mode, hands)

    # ---------------------------------------------------------- 主循环
    def update(self, hands, dt):
        dt = max(min(dt, 0.1), 1e-4)

        # 握拳的手完全不参与判定（防止收手时误触）
        usable = [h for h in hands if not is_fist(h["world"])]
        desired = self._detect(usable)
        if desired is None:
            desired = self.mode
            self._pending = None
            self._pending_t = 0.0

        if desired == self.mode:
            self._pending = None
            self._pending_t = 0.0
        else:
            if desired == self._pending:
                self._pending_t += dt
            else:
                self._pending = desired
                self._pending_t = 0.0
            need = MODE_HOLD if desired == "IDLE" else MODE_ENTER
            if self._pending_t >= need:
                self._switch(desired, usable)

        # 选中锁存：连续 IDLE 一段时间后才解除
        if self.mode == "IDLE":
            self._idle_time += dt
            if self._idle_time > SELECT_RELEASE:
                self.active = None
                self._base = None
        else:
            self._idle_time = 0.0

        # 只更新被选中的那个形状
        if self.active is not None and self._base is not None:
            st = self.states[self.active]
            if self.mode == "MOVE" and usable:
                tip = usable[0]["world"][INDEX_TIP]
                tx = self._base["pos"][0] + (tip[0] - self._base["tip"][0]) * MOVE_GAIN
                ty = self._base["pos"][1] + (tip[1] - self._base["tip"][1]) * MOVE_GAIN
                st["pos_target"][0], st["pos_target"][1] = self._clamp_for(tx, ty)
            elif self.mode == "SCALE" and len(usable) >= 2:
                a, b = self._two_points(self.mode, usable)
                d = math.hypot(b[0] - a[0], b[1] - a[1])
                factor = _clamp(d / self._base["dist"], SCALE_RANGE[0], SCALE_RANGE[1])
                st["uniform_target"] = _clamp(self._base["uniform"] * factor,
                                              SCALE_RANGE[0], SCALE_RANGE[1])
            elif self.mode == "STRETCH" and len(usable) >= 2:
                a, b = self._two_points(self.mode, usable)
                dist = math.hypot(b[0] - a[0], b[1] - a[1])
                if dist > 0.02:
                    st["stretch_target"] = _clamp(
                        self._base["stretch"] * (dist / self._base["dist"]),
                        STRETCH_RANGE[0], STRETCH_RANGE[1])

        # 平滑靠近目标（所有形状都推进，避免残留的半程动画卡住）
        a_pos = 1.0 - math.exp(-dt / POS_TAU)
        a_size = 1.0 - math.exp(-dt / SIZE_TAU)
        for key in SHAPE_KEYS:
            st = self.states[key]
            for i in (0, 1):
                st["pos"][i] += (st["pos_target"][i] - st["pos"][i]) * a_pos
            st["pos"][2] = SHAPE_Z
            st["uniform"] += (st["uniform_target"] - st["uniform"]) * a_size
            st["stretch"] += (st["stretch_target"] - st["stretch"]) * a_size
        return self

    # ---------------------------------------------------------- 输出
    def channels(self):
        """{key: (tx, ty, tz, rz, sx, sy, sz)}，高亮只在这里叠加。"""
        out = {}
        for key in SHAPE_KEYS:
            st = self.states[key]
            sx = st["uniform"] * st["stretch"]
            sy = st["uniform"]
            sz = st["uniform"]
            z = SHAPE_Z
            if key == self.active:
                sx *= HIGHLIGHT_SCALE
                sy *= HIGHLIGHT_SCALE
                sz *= HIGHLIGHT_SCALE
                z += HIGHLIGHT_Z
            out[key] = (st["pos"][0], st["pos"][1], z, 0.0, sx, sy, sz)
        return out

    def active_index(self):
        return SHAPE_KEYS.index(self.active) if self.active is not None else -1

    def active_name(self):
        return SHAPE_NAMES.get(self.active, "") if self.active else ""


# ---------------------------------------------------------------- 形状 → 音频
AUDIO_CUTOFF_BASE = 1800.0           # 长宽比 1 时的截止频率
AUDIO_CUTOFF_POW = 3.0               # 拉长/压扁时音色的变化幅度
AUDIO_CUTOFF_RANGE = (617.4, 6075.0)
AUDIO_GAIN_MIN = 0.0                 # 最小图像尺寸时静音
AUDIO_GAIN_MAX = 0.8125              # 选中时的单路上限（提高 25%）
AUDIO_GAIN_IDLE_MAX = 0.775          # 1.8 倍图像大小对应的音量（提高 25%）
AUDIO_GAIN_LINEAR = 0.87
AUDIO_GAIN_QUADRATIC = -0.095
AUDIO_ACTIVE_BOOST = 1.15            # 正在操作的形状略微增强
AUDIO_LOW_STRETCH_GAIN = 0.50         # 压扁导致低通衰减时的最大音量补偿
AUDIO_HIGH_STRETCH_ATTENUATION = 0.20  # 拉长时的最大音量衰减


def audio_params(stretch, uniform, is_active=False):
    """把形状的长宽比倍数和大小换算成 (低通截止频率 Hz, 音量)。"""
    cutoff = AUDIO_CUTOFF_BASE * (max(stretch, 0.01) ** AUDIO_CUTOFF_POW)
    cutoff = _clamp(cutoff, AUDIO_CUTOFF_RANGE[0], AUDIO_CUTOFF_RANGE[1])
    size = _clamp((uniform - SCALE_RANGE[0]) /
                  (SCALE_RANGE[1] - SCALE_RANGE[0]), 0.0, 1.0)
    gain = _clamp(AUDIO_GAIN_MIN + AUDIO_GAIN_LINEAR * size +
                  AUDIO_GAIN_QUADRATIC * size * size,
                  AUDIO_GAIN_MIN, AUDIO_GAIN_IDLE_MAX)
    if is_active:
        gain = min(gain * AUDIO_ACTIVE_BOOST, AUDIO_GAIN_MAX)
    compression = _clamp((1.0 - stretch) / (1.0 - STRETCH_RANGE[0]), 0.0, 1.0)
    elongation = _clamp((stretch - 1.0) / (STRETCH_RANGE[1] - 1.0), 0.0, 1.0)
    compression = compression * compression * (3.0 - 2.0 * compression)
    elongation = elongation * elongation * (3.0 - 2.0 * elongation)
    gain *= 1.0 + AUDIO_LOW_STRETCH_GAIN * compression - \
            AUDIO_HIGH_STRETCH_ATTENUATION * elongation
    return cutoff, gain


# ---------------------------------------------------------------- 背景光点
DOT_COUNT = 64          # 光点数量（不要太多）
DOT_Z = -3.0            # 放在最远处，手和形状都在它前面
DOT_SPREAD_X = 4.2
DOT_SPREAD_Y = 2.3


class DotField(object):
    """固定位置的小光点，只有轻微闪烁（Twinkle）。"""

    def __init__(self, count=DOT_COUNT, seed=13):
        rng = random.Random(seed)
        self.dots = []
        for _ in range(count):
            self.dots.append({
                "x": rng.uniform(-DOT_SPREAD_X, DOT_SPREAD_X),
                "y": rng.uniform(-DOT_SPREAD_Y, DOT_SPREAD_Y),
                "z": DOT_Z + rng.uniform(-0.6, 0.6),
                "phase": rng.uniform(0.0, math.tau),
                "speed": rng.uniform(0.6, 1.6),
                "size": rng.uniform(0.55, 1.0),
            })

    def rows(self, t):
        """返回 [(x, y, z, 相对大小, active), ...]。"""
        out = []
        for dot in self.dots:
            twinkle = 0.62 + 0.38 * (0.5 + 0.5 * math.sin(t * dot["speed"] + dot["phase"]))
            out.append((dot["x"], dot["y"], dot["z"], dot["size"] * twinkle, 1.0))
        return out


# ---------------------------------------------------------------- 手部拖尾
TRAIL_DELAYS = (3, 6, 10)          # 重影分别落后几帧（60fps 下约 50/100/165 ms）
TRAIL_SCALES = (0.62, 0.40, 0.24)  # 重影逐层变小
TRAIL_DEPTH = 12                   # 最多保存多少帧历史


class TrailHistory(object):
    """每个手槽位保存最近若干帧的世界坐标，供淡化重影使用。"""

    def __init__(self, depth=TRAIL_DEPTH):
        self.depth = depth
        self.hist = {}

    def reset(self):
        self.hist = {}

    def push(self, slot, world):
        buf = self.hist.setdefault(slot, [])
        buf.append([list(p) for p in world])
        if len(buf) > self.depth:
            del buf[0]

    def at(self, slot, steps):
        buf = self.hist.get(slot)
        if not buf or len(buf) < steps:
            return None
        return buf[-steps]


# ---------------------------------------------------------------- 手势兜底判断
# 仅当 GestureRecognizer 不可用时使用：按“指尖离掌心多远”判断张开/握拳。
PALM_CENTER_IDS = (0, 5, 9, 13, 17)


def heuristic_gesture(points):
    palm = [0.0, 0.0, 0.0]
    for i in PALM_CENTER_IDS:
        for k in range(3):
            palm[k] += points[i][k] / len(PALM_CENTER_IDS)
    scale = hand_scale(points)
    tips = [THUMB_TIP, INDEX_TIP, MIDDLE_TIP, RING_TIP, PINKY_TIP]
    far = 0
    for i in tips:
        if distance(points[i], palm) > 1.0 * scale:
            far += 1
    if far >= 4:
        return "Open_Palm"
    if far == 0:
        return "Closed_Fist"
    if far == 1 and distance(points[INDEX_TIP], palm) > 1.0 * scale:
        return "Pointing_Up"
    if far == 2 and distance(points[INDEX_TIP], palm) > 1.0 * scale and \
            distance(points[MIDDLE_TIP], palm) > 1.0 * scale:
        return "Victory"
    return "None"
