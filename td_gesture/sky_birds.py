"""Automatic clouds, cloud bursts, and a hand-scattered bird flock."""

import math
import random


CLOUD_COUNT = 4
CLOUD_FRAGMENT_COUNT = 16
CLOUD_ASSETS = (1, 2, 3, 4)
BIRD_ASSETS = (1, 2, 3, 4)
CLOUD_FLOOR_Y = 0.70
CLOUD_CEILING_Y = 1.18
CLOUD_MIN_X = -3.65
CLOUD_MAX_X = 3.65
CLOUD_BURST_RADIUS = 0.68
CLOUD_BURST_LIFE = 0.50
CLOUD_SOUND_ATTACK = 0.045
CLOUD_SOUND_RELEASE = 1.35
BIRD_WAVE_SPEED = 1.15
BIRD_WAVE_RADIUS = 0.72
BIRD_HIDDEN_DELAY = 7.0
BIRD_FADE_DURATION = 2.0
BIRD_OFFSCREEN_X = 4.1
BIRD_SOUND_ATTACK = 0.06
BIRD_SOUND_RELEASE = 1.2


def _sky_palm(hand):
    points = hand["world"]
    ids = (0, 5, 9, 13, 17)
    return (sum(points[i][0] for i in ids) / len(ids),
            sum(points[i][1] for i in ids) / len(ids))


class SkyBirds:
    def __init__(self):
        self.clouds = []
        for index in range(CLOUD_COUNT):
            self.clouds.append(self._new_cloud(
                CLOUD_MIN_X + 1.1 + index * 1.75, index + 1))
        self.fragments = [[] for _ in range(CLOUD_COUNT)]
        self.cloud_gain = 0.0
        self.wind_peak_time = 0.0
        self.bird_gain = AUDIO_BASE_GAIN
        self.bird_peak_time = 0.0
        self.palms = {}
        self.birds = []
        home_x, home_y = GROUPS["tr"]["home"]
        for index, (x, y, _) in enumerate(GROUPS["tr"]["circles"]):
            self.birds.append({
                "home": (home_x + x, home_y + y),
                "pos": [home_x + x, home_y + y],
                "hop": [0.0, 0.0], "hop_target": [0.0, 0.0],
                "pause": random.uniform(0.3, 1.8),
                "velocity": [0.0, 0.0],
            })
        self.bird_phase = "idle"
        self.bird_timer = 0.0

    def _new_cloud(self, x, asset):
        width = random.uniform(0.85, 1.15)
        ratio = CLOUD_IMAGE_SIZES[asset - 1][1] / CLOUD_IMAGE_SIZES[asset - 1][0]
        return {"x": x, "y": random.uniform(CLOUD_FLOOR_Y, CLOUD_CEILING_Y),
                "width": width, "height": width * ratio,
                "asset": asset, "speed": random.uniform(7.3 / 18.0, 7.3 / 12.0)}

    def _burst_cloud(self, index, cloud):
        for _ in range(4):
            angle = random.uniform(0.0, 2.0 * math.pi)
            speed = random.uniform(0.35, 1.10)
            self.fragments[index].append({
                "x": cloud["x"], "y": cloud["y"],
                "vx": math.cos(angle) * speed,
                "vy": math.sin(angle) * speed,
                "width": cloud["width"] * random.uniform(0.18, 0.30),
                "asset": cloud["asset"], "life": CLOUD_BURST_LIFE,
            })

    def _scatter_birds(self, palm_x):
        self.bird_phase = "out"
        self.bird_timer = 0.0
        self.bird_peak_time = 0.65
        for index, bird in enumerate(self.birds):
            dx = bird["pos"][0] - palm_x
            direction = -1.0 if dx < 0 else 1.0
            if abs(dx) < 0.08:
                direction = -1.0 if index % 2 else 1.0
            bird["velocity"] = [direction * (1.2 + index * 0.22),
                                0.55 + (index % 3) * 0.26]

    def update(self, hands, dt):
        dt = _clamp(dt, 1.0 / 240.0, 0.1)
        for index, cloud in enumerate(self.clouds):
            if cloud is None:
                continue
            cloud["x"] -= cloud["speed"] * dt
            if cloud["x"] + cloud["width"] * 0.5 < CLOUD_MIN_X:
                self.clouds[index] = self._new_cloud(
                    CLOUD_MAX_X + cloud["width"], index + 1)

        seen = set()
        burst = False
        wave = False
        for hand in hands:
            slot = hand["slot"]
            seen.add(slot)
            palm = _sky_palm(hand)
            label = hand.get("label", "None")
            previous = self.palms.get(slot)
            if label != "Open_Palm" and previous is not None:
                previous["open_age"] = previous.get("open_age", 1.0) + dt
            if (label == "Closed_Fist" and previous is not None and
                    previous.get("open_age", 1.0) < 0.45 and
                    not previous.get("fist_latched", False)):
                for index, cloud in enumerate(self.clouds):
                    if cloud is None:
                        continue
                    if math.hypot(palm[0] - cloud["x"], palm[1] - cloud["y"]) <= CLOUD_BURST_RADIUS:
                        self._burst_cloud(index, cloud)
                        self.clouds[index] = None
                        burst = True
                if burst:
                    self.wind_peak_time = 0.45
                previous["fist_latched"] = True
            if label == "Open_Palm" and previous is not None and previous["label"] == "Open_Palm":
                vx = (palm[0] - previous["palm"][0]) / dt
                center = GROUPS["tr"]["home"]
                sweep_mid_x = (palm[0] + previous["palm"][0]) * 0.5
                if (self.bird_phase == "idle" and abs(vx) >= BIRD_WAVE_SPEED and
                        abs(sweep_mid_x - center[0]) <= BIRD_WAVE_RADIUS and
                        abs(palm[1] - center[1]) <= BIRD_WAVE_RADIUS):
                    self._scatter_birds(palm[0])
                    wave = True
            if label == "Open_Palm":
                self.palms[slot] = {"label": label, "palm": palm, "open_age": 0.0,
                                    "fist_latched": False}
            else:
                self.palms[slot] = previous or {"label": label, "palm": palm,
                                                "open_age": 1.0, "fist_latched": False}
                self.palms[slot]["label"] = label
                self.palms[slot]["palm"] = palm
        for slot in tuple(self.palms):
            if slot not in seen:
                del self.palms[slot]

        for index, fragments in enumerate(self.fragments):
            for fragment in fragments:
                fragment["x"] += fragment["vx"] * dt
                fragment["y"] += fragment["vy"] * dt
                fragment["life"] -= dt
            self.fragments[index] = [f for f in fragments if f["life"] > 0]
            if self.clouds[index] is None and not self.fragments[index]:
                self.clouds[index] = self._new_cloud(
                    CLOUD_MAX_X + random.uniform(0.3, 1.0), index + 1)

        if self.bird_phase == "out":
            for bird in self.birds:
                bird["pos"][0] = _clamp(
                    bird["pos"][0] + bird["velocity"][0] * dt,
                    -BIRD_OFFSCREEN_X, BIRD_OFFSCREEN_X)
                bird["pos"][1] = min(2.0, bird["pos"][1] + bird["velocity"][1] * dt)
            if all(abs(bird["pos"][0]) >= BIRD_OFFSCREEN_X for bird in self.birds):
                self.bird_phase = "hidden"
                self.bird_timer = 0.0
        elif self.bird_phase == "hidden":
            self.bird_timer += dt
            if self.bird_timer + 1e-9 >= BIRD_HIDDEN_DELAY:
                self.bird_phase = "fade"
                self.bird_timer = 0.0
                for bird in self.birds:
                    bird["pos"][:] = bird["home"]
                    bird["hop"][:] = [0.0, 0.0]
                    bird["hop_target"][:] = [0.0, 0.0]
        elif self.bird_phase == "fade":
            self.bird_timer += dt
            if self.bird_timer + 1e-9 >= BIRD_FADE_DURATION:
                self.bird_phase = "idle"
        else:
            for bird in self.birds:
                bird["pause"] -= dt
                if bird["pause"] <= 0:
                    bird["hop_target"] = [random.uniform(-0.11, 0.11),
                                          random.uniform(0.0, 0.11)]
                    bird["pause"] = random.uniform(0.7, 2.4)
                alpha = 1.0 - math.exp(-dt / 0.22)
                for axis in (0, 1):
                    bird["hop"][axis] += (bird["hop_target"][axis] - bird["hop"][axis]) * alpha
                    bird["pos"][axis] = bird["home"][axis] + bird["hop"][axis]

        self.wind_peak_time = max(0.0, self.wind_peak_time - dt)
        wind_target = 0.70 if self.wind_peak_time > 0 else 0.0
        wind_tau = CLOUD_SOUND_ATTACK if self.wind_peak_time > 0 else CLOUD_SOUND_RELEASE
        self.cloud_gain += (wind_target - self.cloud_gain) * (1.0 - math.exp(-dt / wind_tau))
        self.bird_peak_time = max(0.0, self.bird_peak_time - dt)
        bird_target = 0.70 if self.bird_peak_time > 0 else AUDIO_BASE_GAIN
        bird_tau = BIRD_SOUND_ATTACK if self.bird_peak_time > 0 else BIRD_SOUND_RELEASE
        self.bird_gain += (bird_target - self.bird_gain) * (1.0 - math.exp(-dt / bird_tau))

    def clouds_and_fragments(self):
        rows = []
        for cloud in self.clouds:
            if cloud is None:
                rows.append((0, 0, GROUP_DEPTH, 0, 0, 0))
            else:
                rows.append((cloud["x"], cloud["y"], GROUP_DEPTH,
                             cloud["width"], cloud["height"], 1))
        for asset, fragments in enumerate(self.fragments, 1):
            for index in range(4):
                if index >= len(fragments):
                    rows.append((0, 0, GROUP_DEPTH, 0, 0, 0))
                    continue
                fragment = fragments[index]
                width = fragment["width"]
                ratio = CLOUD_IMAGE_SIZES[asset - 1][1] / CLOUD_IMAGE_SIZES[asset - 1][0]
                rows.append((fragment["x"], fragment["y"], GROUP_DEPTH,
                             width, width * ratio,
                             _clamp(fragment["life"] / CLOUD_BURST_LIFE, 0.0, 1.0)))
        return rows

    def cloud_alpha(self):
        alpha = [1.0 if cloud is not None else 0.0 for cloud in self.clouds]
        for fragments in self.fragments:
            alpha.extend(_clamp(fragments[index]["life"] / CLOUD_BURST_LIFE, 0.0, 1.0)
                         if index < len(fragments) else 0.0 for index in range(4))
        return alpha

    def bird_rows(self):
        rows = []
        for i, bird in enumerate(self.birds):
            width = BIRD_WIDTHS[i]
            ratio = BIRD_IMAGE_SIZES[i][1] / BIRD_IMAGE_SIZES[i][0]
            rows.append((bird["pos"][0], bird["pos"][1], GROUP_DEPTH,
                         width, width * ratio, 1.0))
        return rows

    def bird_alpha(self):
        if self.bird_phase in ("hidden", "out"):
            return 0.0 if self.bird_phase == "hidden" else 1.0
        if self.bird_phase == "fade":
            progress = _clamp(self.bird_timer / BIRD_FADE_DURATION, 0.0, 1.0)
            return progress * progress * (3.0 - 2.0 * progress)
        return 1.0
