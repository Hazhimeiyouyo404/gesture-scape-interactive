# -*- coding: utf-8 -*-
"""Prepare the supplied willow and sparrow artwork for TouchDesigner."""

from pathlib import Path

import numpy as np
from PIL import Image


ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "素材"
OUTPUT = ROOT / "td_gesture" / "media"


def prepare_willow():
    image = Image.open(SOURCE / "柳树.png").convert("RGBA")
    rgba = np.array(image)
    if rgba.shape[:2] != (1881, 1254):
        raise ValueError("Unexpected willow image size")
    if np.count_nonzero(rgba[1770:1800, :, 3]) > 0:
        raise ValueError("Willow drawing extends into watermark separator")
    rgba[1800:, :, 3] = 0
    result = OUTPUT / "willow.png"
    Image.fromarray(rgba, "RGBA").save(result, optimize=True)
    return result


def prepare_sparrow():
    image = Image.open(SOURCE / "麻雀.png").convert("RGB")
    rgb = np.asarray(image, dtype=np.uint8)
    if rgb.shape[:2] != (2048, 2048):
        raise ValueError("Unexpected sparrow image size")
    luminance = np.mean(rgb.astype(np.float32), axis=2)
    drawing = luminance < 220
    drawing[1780:, :] = False
    ys, xs = np.where(drawing)
    if len(xs) < 10000:
        raise ValueError("Sparrow drawing not detected")
    pad = 40
    left, top = max(0, int(xs.min()) - pad), max(0, int(ys.min()) - pad)
    right = min(rgb.shape[1], int(xs.max()) + pad + 1)
    bottom = min(1780, int(ys.max()) + pad + 1)

    gray = luminance[top:bottom, left:right]
    alpha = np.clip((255.0 - gray - 5.0) * 1.2, 0.0, 255.0).astype(np.uint8)
    alpha[alpha < 6] = 0
    rgba = np.zeros((bottom - top, right - left, 4), dtype=np.uint8)
    rgba[:, :, 3] = alpha
    result = OUTPUT / "sparrow.png"
    Image.fromarray(rgba, "RGBA").save(result, optimize=True)
    return result


def main():
    for output in (OUTPUT / "willow.png", OUTPUT / "sparrow.png"):
        if output.exists():
            raise FileExistsError(output)
    for result in (prepare_willow(), prepare_sparrow()):
        with Image.open(result) as image:
            print(result, image.size, image.mode)


if __name__ == "__main__":
    main()
