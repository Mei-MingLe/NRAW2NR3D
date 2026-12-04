# -*- coding: utf-8 -*-
"""Extra figures for the report: S-Log3-domain code difference + blue dE bars.
Memory-safe: np.memmap, x8 downsample, one file at a time, explicit del/gc."""
import gc
import numpy as np
from PIL import Image, ImageDraw

W, H = 8256, 4644
STEP = 8
TOE = 171.2102946929 - 95
SLOPE = TOE / 0.01125
OUT = r'D:\Tool\破解\CEVA\DELIVERABLES\20261203_NRAW_REF_FRAME_MATRIX\evidence\frame-matrix-ab'


def load_ds(tag):
    mm = np.memmap(r'C:\rlt\%s.000000.tif' % tag, dtype='<u2', mode='r', offset=8, shape=(H, W, 3))
    a = np.asarray(mm[::STEP, ::STEP], dtype=np.float32) / 65535.0
    del mm
    gc.collect()
    return a


def undo_f(rgb):
    peak = rgb.max(axis=2, keepdims=True)
    dom = rgb.argmax(axis=2)
    t = np.where(dom == 2, 0.5, 0.05).astype(np.float32)[..., None]
    with np.errstate(divide='ignore', invalid='ignore'):
        ratios = np.where(peak > 0, rgb / np.maximum(peak, 1e-9), 1.0)
    omin = ratios.min(axis=2, keepdims=True)
    active = (omin < t) & (peak > 1e-9)
    s = (t + 1.0) * np.power(np.clip(omin, 1e-12, None) / t, t / (t + 1.0)) - 1.0
    s = np.clip(s, -1.0, None)
    scale = (1.0 - omin) / np.maximum(1.0 - s, 1e-9)
    v = 1.0 - (1.0 - ratios) / np.maximum(scale, 1e-9)
    return np.where(active, peak * v, rgb)


def npm(prim):
    p = np.asarray(prim)
    m = np.array([p[:, 0] / p[:, 1], np.ones(3), (1 - p.sum(1)) / p[:, 1]])
    return m * np.linalg.solve(m, np.array([.3127 / .329, 1, (1 - .3127 - .329) / .329]))


RWGP = np.array([[.780308, .304253], [.121595, 1.493994], [.095612, -.084589]])
CINEP = np.array([[.766, .275], [.225, .800], [.089, -.087]])
CST = np.linalg.inv(npm(CINEP)) @ npm(RWGP)


def slog3(x):
    return np.where(x >= 0.01125, 420 + 261.5 * np.log10((x + 0.01) / 0.19), 95 + x * SLOPE)


data = {}
for tag in ('C', 'KZ9'):
    a = undo_f(load_ds(tag))
    data[tag] = slog3(a @ CST.T)
    del a
    gc.collect()
    print(tag, 'code mean', np.round(data[tag].mean(axis=(0, 1)), 2).tolist())

d = np.abs(data['KZ9'] - data['C'])
print('code diff mean', np.round(d.mean(axis=(0, 1)), 2).tolist(), 'max', np.round(d.max(axis=(0, 1)), 1).tolist())


def to8(img):
    return (np.clip(img, 0, 1) ** (1 / 2.2) * 255 + 0.5).astype(np.uint8)


def heat(v, vmax):
    x = np.clip(v / vmax, 0, 1)
    r = np.clip(2 * x, 0, 1); g = np.clip(2 - 2 * x, 0, 1); b = np.zeros_like(x)
    return (np.stack([r, g, b], -1) * 255 + 0.5).astype(np.uint8)


# display: S-Log3 codes -> normalized
dispC = to8((data['C'] - 95) / (1023 - 95))
dispK = to8((data['KZ9'] - 95) / (1023 - 95))
panels = [dispC, dispK, heat(d.max(axis=2), 8.0)]
hgt, wid = panels[0].shape[:2]
out = np.ones((hgt, wid * 3 + 8, 3), np.uint8) * 255
for i, p in enumerate(panels):
    out[:, i * (wid + 4):i * (wid + 4) + wid] = p
Image.fromarray(out).save(OUT + r'\fig_slog3_codediff.png')
print('WROTE fig_slog3_codediff.png', out.shape)

# --- bars: blue dE00 mean/P95 for D and KOM, reference line 2.885 ---
bars = [('D (R3DNE)', 2.241, 8.617), ('KOM_Z9', 6.145, 11.109)]
Wp, Hp = 900, 460
img = Image.new('RGB', (Wp, Hp), 'white')
dr = ImageDraw.Draw(img)
x0, y0, y1 = 90, 60, Hp - 70
vmax = 12.0
dr.line([(x0, y0), (x0, y1)], fill=(0, 0, 0), width=2)
dr.line([(x0, y1), (Wp - 30, y1)], fill=(0, 0, 0), width=2)
for v in range(0, 13, 2):
    y = y1 - (y1 - y0) * v / vmax
    dr.line([(x0 - 5, y), (x0, y)], fill=(0, 0, 0), width=1)
    dr.text((x0 - 28, y - 6), str(v), fill=(0, 0, 0))
bw = 90
for i, (name, mean, p95) in enumerate(bars):
    cx = x0 + 160 + i * 300
    hmean = (y1 - y0) * mean / vmax
    hp95 = (y1 - y0) * p95 / vmax
    dr.rectangle([cx, y1 - hmean, cx + bw, y1], fill=(40, 110, 190))
    dr.rectangle([cx + bw + 8, y1 - hp95, cx + bw + 26, y1], fill=(120, 170, 220))
    dr.text((cx, y1 + 8), name, fill=(0, 0, 0))
    dr.text((cx, y1 - hmean - 18), '%.2f' % mean, fill=(0, 0, 0))
    dr.text((cx + bw + 30, y1 - hp95 + 4), 'P95 %.2f' % p95, fill=(90, 90, 90))
yref = y1 - (y1 - y0) * 2.885 / vmax
dr.line([(x0, yref), (Wp - 30, yref)], fill=(200, 40, 40), width=3)
dr.text((Wp - 230, yref - 20), 'their S-Log3 worst 2.885', fill=(200, 40, 40))
dr.text((x0 + 40, 20), 'Blue-pixel dE00 (S-Log3/Cine target): mean (dark) vs P95 (light)', fill=(0, 0, 0))
img.save(OUT + r'\fig_blue_bars.png')
print('WROTE fig_blue_bars.png')
