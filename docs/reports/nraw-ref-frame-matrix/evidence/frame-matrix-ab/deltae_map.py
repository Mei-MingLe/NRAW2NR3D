# -*- coding: utf-8 -*-
"""C vs KZ9 under the counterpart's method (REDline linear RWG -> undo F):
per-pixel CIEDE2000 + a 3-panel figure (C / KZ9 / dE00 heat)."""
import numpy as np
from PIL import Image

W, H = 8256, 4644
N = W * H * 3
STEP = 8


def load(p):
    a = np.fromfile(p, dtype='<u2', count=N, offset=8).reshape(H, W, 3)
    return a[::STEP, ::STEP].astype(np.float32) / 65535.0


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


PRIM = np.array([[.780308, .304253], [.121595, 1.493994], [.095612, -.084589]])
_m = np.array([PRIM[:, 0] / PRIM[:, 1], np.ones(3), (1 - PRIM.sum(1)) / PRIM[:, 1]])
MRGB = _m * np.linalg.solve(_m, np.array([.3127 / .329, 1, (1 - .3127 - .329) / .329]))
WP = np.array([0.95047, 1.0, 1.08883])


def lab(rgb):
    t = rgb @ MRGB.T / WP
    f = np.where(t > 0.008856, np.cbrt(t), 7.787 * t + 16 / 116)
    return np.stack([116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])], -1)


def de00(l1, l2):
    L1, a1, b1 = l1[..., 0], l1[..., 1], l1[..., 2]
    L2, a2, b2 = l2[..., 0], l2[..., 1], l2[..., 2]
    C1 = np.hypot(a1, b1); C2 = np.hypot(a2, b2); Cb = (C1 + C2) / 2
    G = .5 * (1 - np.sqrt(Cb ** 7 / (Cb ** 7 + 25 ** 7)))
    a1p = (1 + G) * a1; a2p = (1 + G) * a2
    C1p = np.hypot(a1p, b1); C2p = np.hypot(a2p, b2)
    h1 = np.degrees(np.arctan2(b1, a1p)) % 360; h2 = np.degrees(np.arctan2(b2, a2p)) % 360
    dL = L2 - L1; dC = C2p - C1p
    dh = h2 - h1
    dh = np.where(dh > 180, dh - 360, np.where(dh < -180, dh + 360, dh))
    dh = np.where(C1p * C2p == 0, 0.0, dh)
    dH = 2 * np.sqrt(C1p * C2p) * np.sin(np.radians(dh / 2))
    Lb = (L1 + L2) / 2; Cbp = (C1p + C2p) / 2; hs = h1 + h2
    hb = np.where(C1p * C2p == 0, hs,
                  np.where(np.abs(h1 - h2) <= 180, hs / 2,
                           np.where(hs < 360, (hs + 360) / 2, (hs - 360) / 2)))
    T = (1 - .17 * np.cos(np.radians(hb - 30)) + .24 * np.cos(np.radians(2 * hb))
         + .32 * np.cos(np.radians(3 * hb + 6)) - .20 * np.cos(np.radians(4 * hb - 63)))
    dTh = 30 * np.exp(-((hb - 275) / 25) ** 2)
    Rc = 2 * np.sqrt(Cbp ** 7 / (Cbp ** 7 + 25 ** 7))
    Sl = 1 + (0.015 * (Lb - 50) ** 2) / np.sqrt(20 + (Lb - 50) ** 2)
    Sc = 1 + 0.045 * Cbp; Sh = 1 + 0.015 * Cbp * T
    Rt = -np.sin(np.radians(2 * dTh)) * Rc
    return np.sqrt((dL / Sl) ** 2 + (dC / Sc) ** 2 + (dH / Sh) ** 2
                   + Rt * (dC / Sc) * (dH / Sh))


C = undo_f(load(r'C:\redline_linear_tmp\C.000000.tif'))
K = undo_f(load(r'C:\redline_linear_tmp\KZ9.000000.tif'))
d = de00(lab(C), lab(K))
print('shape', C.shape)
print('dE00: mean=%.3f median=%.3f P95=%.3f P99=%.3f max=%.3f' % (
    d.mean(), np.median(d), np.percentile(d, 95), np.percentile(d, 99), d.max()))
for th in (0.5, 1.0, 2.0, 3.0, 5.0, 10.0):
    print('  >%.1f: %.2f%%' % (th, 100 * (d > th).mean()))

# blue / neutral split by the reference's own chroma
labc = lab(C)
Ch = np.hypot(labc[..., 1], labc[..., 2])
blue = (labc[..., 2] < -10) & (Ch > 20)
neu = Ch < 5
print('blue px %.1f%%: dE mean=%.3f P95=%.3f' % (100 * blue.mean(), d[blue].mean(), np.percentile(d[blue], 95)))
print('neutral px %.1f%%: dE mean=%.3f P95=%.3f' % (100 * neu.mean(), d[neu].mean(), np.percentile(d[neu], 95)))


def to8(img):
    x = np.clip(img, 0, 1) ** (1 / 2.2)
    return (x * 255 + 0.5).astype(np.uint8)


def heat(d):
    x = np.clip(d / 10.0, 0, 1)
    r = np.clip(2 * x, 0, 1); g = np.clip(2 - 2 * x, 0, 1); b = np.zeros_like(x)
    return (np.stack([r, g, b], -1) * 255 + 0.5).astype(np.uint8)


panels = [to8(C), to8(K), heat(d)]
hgt, wid = panels[0].shape[:2]
out = np.ones((hgt, wid * 3 + 8, 3), np.uint8) * 255
for i, p in enumerate(panels):
    out[:, i * (wid + 4):i * (wid + 4) + wid] = p
Image.fromarray(out).save(r'D:\Tool\破解\CEVA\DELIVERABLES\20261203_NRAW_REF_FRAME_MATRIX\evidence\frame-matrix-ab\fig_C_vs_KZ9.png')
print('WROTE fig_C_vs_KZ9.png', out.shape)
