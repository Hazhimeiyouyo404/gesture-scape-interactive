"""Flat circle groups driven by one pointing index finger."""

import math
import random

GROUP_KEYS = ("sq", "ci", "tr", "ba")
GROUP_NAMES = {"sq": "tree", "ci": "cloud", "tr": "birds", "ba": "crowd"}
# Nine transparent sketches; the backpacked man appears twice. The fixed
# source dimensions preserve each drawing's proportions on a unit grid.
CROWD_ASSETS = (1, 3, 5, 7, 2, 4, 6, 8, 9, 2)
CROWD_IMAGE_SIZES = ((215, 469), (235, 555), (206, 504),
                     (136, 255), (239, 558), (251, 367),
                     (153, 313), (215, 312), (211, 319))
LEAF_ASSETS = (1, 3, 5, 2, 4, 1, 4, 2, 5, 3, 2, 5, 1, 4, 3, 5, 2, 1)
# Pixel dimensions after removing the white margins and adding 12 px padding.
LEAF_IMAGE_SIZES = ((620, 1073), (450, 1083), (413, 1072),
                    (523, 1083), (472, 1078))
LEAF_HEIGHT_FACTORS = (0.80, 1.10, 0.95, 1.25, 0.85, 1.05,
                       1.20, 0.75, 1.15, 0.90, 1.30, 0.80,
                       1.00, 1.20, 0.85, 1.10, 0.75, 1.25)
GROUPS = {
    "sq": {"home": (-1.48, 0.36), "radius": 0.79, "circles": (
        (-0.51, -0.16, 0.29), (-0.33, 0.23, 0.27), (-0.11, 0.38, 0.30),
        (0.17, 0.42, 0.31), (0.43, 0.25, 0.28), (0.56, 0.04, 0.27),
        (0.43, -0.23, 0.31), (0.17, -0.36, 0.30), (-0.14, -0.35, 0.29),
        (-0.40, -0.29, 0.26), (-0.57, 0.12, 0.23), (-0.45, 0.38, 0.22),
        (-0.04, 0.09, 0.34), (0.25, 0.06, 0.32), (-0.27, -0.02, 0.31),
        (0.02, -0.18, 0.35), (0.59, -0.17, 0.20), (0.28, 0.34, 0.24))},
    "ci": {"home": (0.0, 1.07), "radius": 0.73, "circles": (
        (-1.80, 0.17, 0.23), (-1.39, 0.05, 0.28), (-0.94, -0.08, 0.24),
        (-0.53, 0.13, 0.30), (-0.06, -0.12, 0.26), (0.37, 0.08, 0.31),
        (0.91, -0.09, 0.22), (1.41, 0.15, 0.29), (1.88, -0.03, 0.24))},
    "tr": {"home": (1.37, -1.02), "radius": 0.66, "circles": (
        (-0.38, 0.07, 0.30), (-0.08, -0.14, 0.35), (0.23, 0.11, 0.32),
        (0.48, -0.13, 0.26))},
    # Crowd entries are (local x, local y, image height). Five figures in
    # each staggered row keep the group in its former middle-ground area.
    "ba": {"home": (0.03, -0.42), "radius": 0.90, "circles": (
        (-0.73, 0.13, 0.72), (-0.27, 0.30, 0.70), (0.11, 0.20, 0.74),
        (0.31, 0.11, 0.66), (0.68, 0.24, 0.72),
        (-0.62, -0.22, 0.64), (-0.43, -0.12, 0.71), (-0.02, -0.29, 0.66),
        (0.43, -0.19, 0.67), (0.65, -0.10, 0.71))},
}
# Fit interactive artwork inside the camera's reliable hand-tracking area.
# Static sky/ground remain full-frame; horizontal compression also nudges the
# groups toward the centre without changing their vertical order.
for _spec in GROUPS.values():
    _home_x, _home_y = _spec["home"]
    _spec["home"] = (_home_x * 0.85 * 0.90, _home_y * 0.85)
    _crowd = _spec is GROUPS["ba"]
    _spec["circles"] = tuple((x * 0.85 * (1.15 * 1.44 if _crowd else 1.0),
                              y * 0.85 * (1.20 if _crowd else 1.0),
                              diameter * 0.85 * (0.67 if _crowd else 1.0))
                             for x, y, diameter in _spec["circles"])
# Keep all 18 canopy positions while varying the rendered leaf heights.
GROUPS["sq"]["circles"] = tuple(
    (x, y, 0.34 * LEAF_HEIGHT_FACTORS[i])
    for i, (x, y, _) in enumerate(GROUPS["sq"]["circles"]))
# Center the idle canopy over the upper branch area of the trunk sketch.
GROUPS["sq"]["home"] = (GROUPS["sq"]["home"][0],
                         GROUPS["sq"]["home"][1] - 0.25 + 0.647770559122264)
LEAF_IDLE_SPREAD = 1.25
GROUP_DEPTH = -0.55
SELECT_MARGIN = 0.17
MOVE_LIMIT = (2.18, 1.20)
TREE_MOVE_LIMIT_Y = 1.42
CROWD_BOUNDS = (GROUPS["ba"]["home"][0] - 1.60,
                GROUPS["ba"]["home"][0] + 1.60,
                GROUPS["ba"]["home"][1] - 0.50,
                GROUPS["ba"]["home"][1] + 0.50)
DRAG_GAIN = 1.025
DRAG_TAU = 0.068
CROWD_DRAG_TAU = 0.45
CROWD_MEMBER_TAU_NEAR = 0.28
CROWD_WANDER_RANGE = 0.15
CROWD_WANDER_TAU = 0.90
CROWD_WALK_MIN = 2.0
CROWD_WALK_MAX = 4.0
CROWD_PAUSE_MIN = 1.0
CROWD_PAUSE_MAX = 3.0
CROWD_GATHER_TAU = 0.42
CROWD_GATHER_COMPRESSION = 0.90
RETURN_TAU = 0.30
TAIL_TAU = 0.38
TAIL_LIMIT = 0.75
AUDIO_BASE_GAIN = 0.28
AUDIO_MOVE_MULTIPLIER = 2.5
AUDIO_SPEED_IDLE = 0.08
AUDIO_SPEED_MAX = 0.40
BIRD_IMAGE_SIZES = ((400, 396), (1239, 598), (1213, 1254), (768, 626))
BIRD_WIDTHS = (0.25, 0.35, 0.29, 0.27)
CLOUD_IMAGE_SIZES = ((2172, 724), (2172, 724), (1774, 887), (2172, 724))


def _member_half_size(key, index, height):
    if key == "sq":
        width_px, height_px = LEAF_IMAGE_SIZES[LEAF_ASSETS[index] - 1]
        return height * width_px / height_px * 0.5, height * 0.5
    if key == "ba":
        width_px, height_px = CROWD_IMAGE_SIZES[CROWD_ASSETS[index] - 1]
        return height * width_px / height_px * 0.5, height * 0.5
    return height * 0.5, height * 0.5


def _crowd_member_follow_tau(index, tip, positions):
    distances = [math.hypot(tip[0] - px, tip[1] - py) for px, py in positions]
    proximity = ((distances[index] - min(distances)) /
                 max(1e-6, max(distances) - min(distances)))
    return CROWD_MEMBER_TAU_NEAR * (1.0 + proximity)


class CircleGroups:
    def __init__(self):
        self.reset()

    def reset(self):
        self.states = {}
        for key, spec in GROUPS.items():
            x, y = spec["home"]
            self.states[key] = {"pos": [x, y], "target": [x, y],
                                "velocity": [0.0, 0.0], "gain": AUDIO_BASE_GAIN,
                                "leaf_spread": LEAF_IDLE_SPREAD if key == "sq" else 1.0,
                                "motion": 0.0, "audio_motion": 0.0,
                                "gather": 0.0,
                                "wander": [{
                                    "offset": 0.0, "target": 0.0,
                                    "remaining": random.uniform(0.2, 1.2),
                                    "walking": False,
                                } for _ in spec["circles"]],
                                "circle_pos": [[x + cx * (LEAF_IDLE_SPREAD if key == "sq" else 1.0),
                                                y + cy * (LEAF_IDLE_SPREAD if key == "sq" else 1.0)]
                                               for cx, cy, _ in spec["circles"]]}
        self.active = None
        self.owner = None
        self.last_tip = None
        self.anchor = None

    def _select(self, tip):
        best_key, best_dist = None, float("inf")
        for key, spec in GROUPS.items():
            if key in ("ci", "tr"):
                continue
            for index, ((px, py), (_, _, size)) in enumerate(zip(
                    self.states[key]["circle_pos"], spec["circles"])):
                half_x, half_y = _member_half_size(key, index, size)
                dx, dy = abs(tip[0] - px), abs(tip[1] - py)
                if key in ("sq", "ba"):
                    hit = dx <= half_x + SELECT_MARGIN and dy <= half_y + SELECT_MARGIN
                    d = math.hypot(dx / (half_x + SELECT_MARGIN),
                                   dy / (half_y + SELECT_MARGIN))
                else:
                    d = math.hypot(dx, dy)
                    hit = d <= half_x + SELECT_MARGIN
                if hit and d < best_dist:
                    best_key, best_dist = key, d
        return best_key

    def update(self, hands, dt):
        dt = _clamp(dt, 1.0 / 240.0, 0.1)
        pointing = [h for h in hands if index_only_pose(h["world"])]
        hand = next((h for h in pointing if h["slot"] == self.owner), None)
        if hand is None:
            self.active = self.owner = self.last_tip = self.anchor = None
            for candidate in pointing:
                tip = candidate["world"][INDEX_TIP]
                key = self._select(tip)
                if key is not None:
                    self.active = key
                    self.owner = candidate["slot"]
                    self.last_tip = (tip[0], tip[1])
                    self.anchor = (self.last_tip, tuple(self.states[key]["pos"]))
                    hand = candidate
                    break

        moving_key = None
        if hand is not None and self.active is not None:
            tip = hand["world"][INDEX_TIP]
            xy = (tip[0], tip[1])
            origin_tip, origin_pos = self.anchor
            state = self.states[self.active]
            extents = [(cx, cy, *_member_half_size(self.active, i, size))
                       for i, (cx, cy, size) in enumerate(GROUPS[self.active]["circles"])]
            if self.active == "ba":
                # The pointing fingertip attracts the crowd, while the
                # formation stays wide enough for every figure to read.
                left, right, bottom, top = CROWD_BOUNDS
                min_x = min(cx * CROWD_GATHER_COMPRESSION - half_x
                            for cx, _, half_x, _ in extents)
                max_x = max(cx * CROWD_GATHER_COMPRESSION + half_x
                            for cx, _, half_x, _ in extents)
                min_y = min(cy * CROWD_GATHER_COMPRESSION - half_y
                            for _, cy, _, half_y in extents)
                max_y = max(cy * CROWD_GATHER_COMPRESSION + half_y
                            for _, cy, _, half_y in extents)
                state["target"][0] = _clamp(xy[0],
                                            left - min_x, right - max_x)
                state["target"][1] = _clamp(xy[1],
                                            bottom - min_y, top - max_y)
            else:
                min_x = min(cx - half_x for cx, _, half_x, _ in extents)
                max_x = max(cx + half_x for cx, _, half_x, _ in extents)
                min_y = min(cy - half_y for _, cy, _, half_y in extents)
                max_y = max(cy + half_y for _, cy, _, half_y in extents)
                vertical_limit = TREE_MOVE_LIMIT_Y if self.active == "sq" else MOVE_LIMIT[1]
                state["target"][0] = _clamp(
                    origin_pos[0] + (xy[0] - origin_tip[0]) * DRAG_GAIN,
                    -MOVE_LIMIT[0] - min_x, MOVE_LIMIT[0] - max_x)
                state["target"][1] = _clamp(
                    origin_pos[1] + (xy[1] - origin_tip[1]) * DRAG_GAIN,
                    -vertical_limit - min_y, vertical_limit - max_y)
            tip_speed = math.hypot(xy[0] - self.last_tip[0],
                                   xy[1] - self.last_tip[1]) / dt
            state["motion"] = _clamp((tip_speed - 0.08) / 0.65, 0.0, 1.0)
            linear_audio = _clamp(
                (tip_speed - AUDIO_SPEED_IDLE) / (AUDIO_SPEED_MAX - AUDIO_SPEED_IDLE),
                0.0, 1.0)
            state["audio_motion"] = math.sqrt(linear_audio)
            moving_key = self.active
            self.last_tip = xy

        for key, state in self.states.items():
            if key != self.active:
                state["target"][:] = GROUPS[key]["home"]
            if key == "sq":
                spread_target = 1.0 if key == self.active else LEAF_IDLE_SPREAD
                spread_alpha = 1.0 - math.exp(-dt / CROWD_GATHER_TAU)
                state["leaf_spread"] += (spread_target - state["leaf_spread"]) * spread_alpha
            if key == "ba" and key != self.active:
                for wander in state["wander"]:
                    wander["remaining"] -= dt
                    if wander["remaining"] <= 0.0:
                        if wander["walking"]:
                            wander["walking"] = False
                            wander["target"] = wander["offset"]
                            wander["remaining"] = random.uniform(
                                CROWD_PAUSE_MIN, CROWD_PAUSE_MAX)
                        else:
                            wander["walking"] = True
                            direction = random.choice((-1.0, 1.0))
                            distance = random.uniform(0.06, CROWD_WANDER_RANGE)
                            target = _clamp(
                                wander["offset"] + direction * distance,
                                -CROWD_WANDER_RANGE, CROWD_WANDER_RANGE)
                            if abs(target - wander["offset"]) < 0.01:
                                target = _clamp(
                                    wander["offset"] - direction * distance,
                                    -CROWD_WANDER_RANGE, CROWD_WANDER_RANGE)
                            wander["target"] = target
                            wander["remaining"] = random.uniform(
                                CROWD_WALK_MIN, CROWD_WALK_MAX)
                    wander_alpha = 1.0 - math.exp(-dt / CROWD_WANDER_TAU)
                    wander["offset"] += (wander["target"] - wander["offset"]) * wander_alpha
            gather_target = 1.0 if key == "ba" and key == self.active else 0.0
            gather_alpha = 1.0 - math.exp(-dt / CROWD_GATHER_TAU)
            state["gather"] += (gather_target - state["gather"]) * gather_alpha
            old = tuple(state["pos"])
            tau = (CROWD_DRAG_TAU if key == "ba" else DRAG_TAU) if key == self.active else RETURN_TAU
            alpha = 1.0 - math.exp(-dt / tau)
            for axis in (0, 1):
                state["pos"][axis] += (state["target"][axis] - state["pos"][axis]) * alpha
                state["velocity"][axis] = (state["pos"][axis] - old[axis]) / dt
            for index, (cx, cy, diameter) in enumerate(GROUPS[key]["circles"]):
                crowd_scale = (1.0 - (1.0 - CROWD_GATHER_COMPRESSION) * state["gather"]
                               if key == "ba" else 1.0)
                leaf_scale = state["leaf_spread"] if key == "sq" else 1.0
                if key == self.active:
                    base_x = state["pos"][0] + cx * crowd_scale * leaf_scale
                    base_y = state["pos"][1] + cy * crowd_scale * leaf_scale
                else:
                    home_x, home_y = GROUPS[key]["home"]
                    base_x = home_x + cx * crowd_scale * leaf_scale
                    base_y = home_y + cy * crowd_scale * leaf_scale
                if key == "ba" and key != self.active:
                    base_x += state["wander"][index]["offset"]
                # Different response times let the circles stretch as a group
                # and settle gradually when the finger stops or releases.
                lag = (0.060 + (index % 5) * 0.035) if key == moving_key else 0.0
                target_x = base_x - state["velocity"][0] * lag * state["motion"]
                target_y = base_y - state["velocity"][1] * lag * state["motion"]
                if key == "ba" and key == moving_key:
                    follow_tau = _crowd_member_follow_tau(
                        index, tip, state["circle_pos"])
                elif key == moving_key and state["motion"] > 0.02:
                    follow_tau = 0.10 + (index % 5) * 0.045
                else:
                    follow_tau = TAIL_TAU
                follow = 1.0 - math.exp(-dt / follow_tau)
                circle = state["circle_pos"][index]
                circle[0] += (target_x - circle[0]) * follow
                circle[1] += (target_y - circle[1]) * follow
                dx, dy = circle[0] - base_x, circle[1] - base_y
                offset = math.hypot(dx, dy)
                if key == moving_key and state["motion"] > 0.02 and offset > TAIL_LIMIT:
                    circle[0] = base_x + dx * TAIL_LIMIT / offset
                    circle[1] = base_y + dy * TAIL_LIMIT / offset
                half_x, half_y = _member_half_size(key, index, diameter)
                if key == "ba":
                    left, right, bottom, top = CROWD_BOUNDS
                else:
                    vertical_limit = TREE_MOVE_LIMIT_Y if key == "sq" else MOVE_LIMIT[1]
                    left, right, bottom, top = -MOVE_LIMIT[0], MOVE_LIMIT[0], -vertical_limit, vertical_limit
                circle[0] = _clamp(circle[0], left + half_x, right - half_x)
                circle[1] = _clamp(circle[1], bottom + half_y, top - half_y)
            target_gain = AUDIO_BASE_GAIN
            if key == moving_key:
                target_gain *= 1.0 + (AUDIO_MOVE_MULTIPLIER - 1.0) * state["audio_motion"]
            gain_tau = 0.08 if target_gain > state["gain"] else 0.23
            state["gain"] += (target_gain - state["gain"]) * (1.0 - math.exp(-dt / gain_tau))

    def circles(self, key):
        state = self.states[key]
        rows = []
        for index, ((px, py), (_, _, diameter)) in enumerate(zip(
                state["circle_pos"], GROUPS[key]["circles"])):
            half_x, half_y = _member_half_size(key, index, diameter)
            depth = GROUP_DEPTH - 0.03 if key == "ba" and index < 5 else GROUP_DEPTH
            rows.append((px, py, depth, half_x * 2, half_y * 2, 1.0))
        return rows
