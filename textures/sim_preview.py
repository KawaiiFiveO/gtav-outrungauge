"""Draws the gauge as OutRunGauge.cs does, from the built textures, over a
2560x1440 GTA V screenshot with the DriftPhysicsV gauge inpainted out.

Usage: python sim_preview.py <textures_dir> <screenshot> <out_png> <rpm 0..1> <speed m/s> <gear> <throttle 0|1> <kmh|mph> [<rev_rpm>]

<rev_rpm> is the dial reading that lights the rev lamp, 8000 by default; the
lamp is drawn lit at the start of its flash.
"""
import math
import os
import sys

import cv2
import numpy as np
from PIL import Image

TEX, SHOT, OUT = sys.argv[1], sys.argv[2], sys.argv[3]
rpm, mps, gear, throttle, units = float(sys.argv[4]), float(sys.argv[5]), int(sys.argv[6]), sys.argv[7] == '1', sys.argv[8]
rev_rpm = float(sys.argv[9]) / 100 if len(sys.argv) > 9 else 80.0

# Constants from OutRunGauge.cs.
BASE_R, DIAL_SPAN = 76.0, 800 / 383.5
ANGLE0, SWEEP = 196.6, 259.6
NEEDLE_W, NEEDLE_H = 128 / 383.5, 1024 / 383.5
SPEED_RIGHT, SPEED_BOTTOM, DIGIT_W, DIGIT_H, PITCH = 1.70, 1.0, 30, 34, 24
UNIT_LEFT, UNIT_BOTTOM, KMH_W, MPH_W = 1.72, 1.02, 0.60, 0.55
GEAR_LEFT, GEAR_TOP, BOX0, GPITCH, GMID = -0.78, 1.20, 8, 13, 9
REV_X, REV_Y, LAMP_X, LAMP_Y = 1.48, -1.06, 1.33, -0.54
EXT_R, EXT_D = UNIT_LEFT + KMH_W, GEAR_TOP + 18 / 48
BOXES = {
    '0': (4, 4, 124, 140), '1': (132, 4, 252, 140), '2': (260, 4, 380, 140), '3': (388, 4, 508, 140),
    '4': (4, 148, 124, 284), '5': (132, 148, 252, 284), '6': (260, 148, 380, 284), '7': (388, 148, 508, 284),
    '8': (4, 292, 124, 428), '9': (132, 292, 252, 428), 'kmh': (0, 432, 128, 512), 'mph': (132, 432, 263, 512),
    'strip6': (0, 0, 328, 72), 'strip5': (0, 76, 276, 148), 'frame': (280, 76, 344, 164),
    'g1': (348, 76, 372, 124), 'g2': (376, 76, 422, 124), 'g3': (426, 76, 468, 124), 'g4': (0, 168, 49, 216),
    'g5': (53, 168, 97, 216), 'g6': (101, 168, 146, 216), 'gR': (150, 168, 198, 216),
    'rev': (0, 0, 184, 88), 'lamp': (188, 0, 308, 120), 'lit': (312, 0, 456, 144),
}

tex = {n: Image.open(os.path.join(TEX, n + '.dds')).convert('RGBA')
       for n in ('dial', 'needle', 'digits_orange', 'digits_blue', 'gears', 'rev')}

im = Image.open(SHOT).convert('RGB')
W, H = im.size
box = (1980, 950, 2450, 1380)
small = cv2.resize(np.asarray(im)[:, :, ::-1], (W // 4, H // 4), interpolation=cv2.INTER_AREA)
mask = np.zeros(small.shape[:2], np.uint8)
mask[box[1] // 4:box[3] // 4, box[0] // 4:box[2] // 4] = 255
fill = cv2.GaussianBlur(cv2.resize(cv2.inpaint(small, mask, 12, cv2.INPAINT_TELEA), (W, H)), (31, 31), 0)
a = np.asarray(im).copy()
a[box[1]:box[3], box[0]:box[2]] = fill[box[1]:box[3], box[0]:box[2], ::-1]
canvas = Image.fromarray(a).convert('RGBA')
k = H / 720.0


def sprite(name, x, y, w, h, angle=0.0, alpha=255, part=None):
    src = tex[name]
    if part:
        src = src.crop(BOXES[part])
    src = src.resize((max(1, round(w * k)), max(1, round(h * k))), Image.LANCZOS)
    if angle:
        src = src.rotate(-angle, resample=Image.BICUBIC, expand=True)
    if alpha < 255:
        src.putalpha(src.getchannel('A').point(lambda v: v * alpha // 255))
    canvas.alpha_composite(src, (round(x * k - src.width / 2), round(y * k - src.height / 2)))


width = 720 * W / H
r = BASE_R
n = r / 48
cx = width - 20 - EXT_R * r
cy = 720 - 16 - EXT_D * r
reading = rpm / 0.2 * 10 if rpm < 0.2 else 10 + (rpm - 0.2) / 0.8 * 75
sprite('dial', cx, cy, DIAL_SPAN * r, DIAL_SPAN * r)
sprite('needle', cx, cy, NEEDLE_W * r, NEEDLE_H * r, ANGLE0 + min(1, reading / 100) * SWEEP)
metric = units == 'kmh'
text = f'{min(999, int(mps * (3.6 if metric else 2.236936))):03d}'
for texture in ['digits_blue' if throttle else 'digits_orange']:
    left = cx + SPEED_RIGHT * r - PITCH * n * (len(text) - 1) - DIGIT_W * n
    mid = cy + SPEED_BOTTOM * r - DIGIT_H * n / 2
    for i, ch in enumerate(text):
        sprite(texture, left + i * PITCH * n + DIGIT_W * n / 2, mid, DIGIT_W * n, DIGIT_H * n, part=ch)
    unit = 'kmh' if metric else 'mph'
    b = BOXES[unit]
    w = (KMH_W if metric else MPH_W) * r
    h = w * (b[3] - b[1]) / (b[2] - b[0])
    sprite(texture, cx + UNIT_LEFT * r + w / 2, cy + UNIT_BOTTOM * r - h / 2, w, h, part=unit)
left, top, q = cx + GEAR_LEFT * r, cy + GEAR_TOP * r, n / 4
s = BOXES['strip6']
sprite('gears', left + (s[2] - s[0]) * q / 2, top + (s[3] - s[1]) * q / 2, (s[2] - s[0]) * q, (s[3] - s[1]) * q, part='strip6')
bx = 1 if gear <= 0 else min(gear, 6)
for part in ('frame', 'gR' if gear <= 0 else f'g{bx}'):
    b = BOXES[part]
    sprite('gears', left + (BOX0 + (bx - 1) * GPITCH) * n, top + GMID * n, (b[2] - b[0]) * q, (b[3] - b[1]) * q, part=part)
for part, x, y in (('rev', REV_X, REV_Y), ('lit' if reading >= rev_rpm else 'lamp', LAMP_X, LAMP_Y)):
    b = BOXES[part]
    sprite('rev', cx + x * r, cy + y * r, (b[2] - b[0]) * q, (b[3] - b[1]) * q, part=part)
canvas.convert('RGB').save(OUT)
canvas.crop((1500, 760, 2560, 1440)).convert('RGB').save(OUT.replace('.png', '-crop.png'))
