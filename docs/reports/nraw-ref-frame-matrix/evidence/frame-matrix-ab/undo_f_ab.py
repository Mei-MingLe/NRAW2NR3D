# -*- coding: utf-8 -*-
"""Replicate the counterpart's reference step: REDline linear RWG -> undo F.
Apply to Z9 C / D / KZ9 (differ only in 0x01900012) and see if they still differ.

F model (from their tools/build_f_lut.py):
  peak = max(rgb); ratios = rgb/peak; minimum = min(ratios)
  t = 0.5 if dominant channel is index 2 else 0.05
  if minimum >= t: identity
  mapped = 0                      if minimum < -1
         = t*((min+1)/(t+1))**((t+1)/t)   otherwise
  scale = (1-mapped)/(1-minimum)
  out = peak*(1 - scale*(1-v))  for each ratio v

Inverse (this script):
  o_min = min(out ratios) = mapped
  s = (t+1)*(o_min/t)**(t/(t+1)) - 1      (s = input minimum)
  scale = (1-o_min)/(1-s)
  v = 1 - (1-o)/scale ; in = peak*v
"""
import numpy as np

W, H = 8256, 4644
N = W * H * 3
STEP = 4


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
    t_safe = np.where(t > 0, t, 0.05)
    omin_c = np.clip(omin, 1e-12, None)
    s = (t_safe + 1.0) * np.power(omin_c / t_safe, t_safe / (t_safe + 1.0)) - 1.0
    s = np.clip(s, -1.0, None)
    scale = (1.0 - omin) / np.maximum(1.0 - s, 1e-9)
    v = 1.0 - (1.0 - ratios) / np.maximum(scale, 1e-9)
    out = peak * v
    return np.where(active, out, rgb)


def stats(A, B, name):
    d = np.abs(A - B)
    print('%s: mean|d|=%s  max=%.4f  identical=%.2f%%' % (
        name, [round(float(d[..., k].mean()), 5) for k in range(3)],
        float(d.max()), 100.0 * np.all(d == 0, axis=2).mean()))
    blue = (A[..., 2] > 0.5 * (A[..., 0] + A[..., 1] + 1e-6)) & (A[..., 2] > 0.05)
    if blue.sum() > 1000:
        print('   blue px=%.1f%%  blue mean|d|=%s' % (
            100 * blue.mean(), [round(float(d[..., k][blue].mean()), 5) for k in range(3)]))


imgs = {}
for tag in ('C', 'D', 'KZ9'):
    raw = load(r'C:\redline_linear_tmp\%s.000000.tif' % tag)
    imgs[tag] = undo_f(raw)
    print('%s loaded %s, after undo-F: mean=%s' % (
        tag, raw.shape, np.round(imgs[tag].mean(axis=(0, 1)), 5).tolist()))

print()
stats(imgs['C'], imgs['KZ9'], 'C vs KZ9 (undo F)')
stats(imgs['C'], imgs['D'], 'C vs D   (undo F)')
