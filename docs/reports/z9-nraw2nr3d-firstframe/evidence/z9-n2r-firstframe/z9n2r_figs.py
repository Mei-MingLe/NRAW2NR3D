# -*- coding: utf-8 -*-
"""三矩阵首帧对比图：四面板色卡 + ΔE 条形图（沿用 SUPP 报告风格）。"""
import os, json
import numpy as np, cv2
from PIL import Image, ImageDraw, ImageFont

BASE = r'D:\Tool\破解\CEVA\_probe\素材对比'
DIR = os.path.join(BASE, 'export', 'z9_nraw2nr3d')
CAL = json.load(open(os.path.join(BASE, '_manual_test', 'grid3_corners.json'), encoding='utf-8'))
NUM = json.load(open(os.path.join(DIR, 'compare.json'), encoding='utf-8'))
F_T = ImageFont.truetype(r'C:\Windows\Fonts\msyhbd.ttc', 23)
F_XS = ImageFont.truetype(r'C:\Windows\Fonts\msyh.ttc', 12)
F_S = ImageFont.truetype(r'C:\Windows\Fonts\msyh.ttc', 13)

def rd(p): return cv2.imdecode(np.fromfile(p, dtype=np.uint8), cv2.IMREAD_COLOR)
def warp(img, c):
    h, w = img.shape[:2]
    s = np.float32([[x * w, y * h] for x, y in c]); t = np.float32([[0, 0], [600, 0], [600, 400], [0, 400]])
    return cv2.warpPerspective(img, cv2.getPerspectiveTransform(s, t), (600, 400), flags=cv2.INTER_AREA)
def lin(r): return np.where(r <= 0.04045, r / 12.92, ((r + 0.055) / 1.055) ** 2.4)
def srgb(l): return np.where(l <= 0.0031308, l * 12.92, 1.055 * l ** (1 / 2.4) - 0.055) * 255
def align_img(img, g):
    return np.clip(srgb(np.clip(lin(img.astype(np.float64) / 255.0) * g, 0, 1)), 0, 255).astype(np.uint8)

G = NUM['gain']
pairs = {(p['a'], p['b']): (p['raw'], p['aligned']) for p in NUM['pairs']}
def de_aligned(a, b):
    if (a, b) in pairs: return pairs[(a, b)][1]
    if (b, a) in pairs: return pairs[(b, a)][1]
    return 0.0

panels = [
    ('Komodo R3D（IPP2）· 基准', os.path.join(BASE, 'export', 'ipp2', 'KOM_R3D_IPP2.png'), 'KOMODO_R3D', 'KOM_R3D', '基准'),
    ('C · 原矩阵（DSC_9319.R3D）', os.path.join(DIR, 'C_IPP2.png'), 'Z9_NRAW', 'C', 'C'),
    ('D = A·B⁻¹·C（DSC_9319-A）', os.path.join(DIR, 'D_IPP2.png'), 'Z9_NRAW', 'D', 'D'),
    ('KOM_Z9（DSC_9319-B）', os.path.join(DIR, 'KZ9_IPP2.png'), 'Z9_NRAW', 'KZ9', 'KZ9'),
]
cw, ch, pad = 300, 200, 12
W = 4 * cw + 5 * pad; H = ch + 110
c = Image.new('RGB', (W, H), (245, 245, 245)); d = ImageDraw.Draw(c)
d.text((pad, 8), 'Z9 NRAW2NR3D 三矩阵首帧对比（REDline --primaryDev + 同一 IPP2，曝光对齐后）', fill=(20, 20, 20), font=F_T)
for i, (lab, p, ck, key, name) in enumerate(panels):
    im = align_img(rd(p), G[key])
    im = Image.fromarray(cv2.cvtColor(warp(im, CAL['corners'][ck]), cv2.COLOR_BGR2RGB)).resize((cw, ch), Image.LANCZOS)
    x = pad + i * (cw + pad); c.paste(im, (x, 44))
    d.text((x, 44 + ch + 6), lab, fill=(40, 40, 40), font=F_XS)
    if name != '基准':
        d.text((x, 44 + ch + 24), 'ΔE %.2f（对 Komodo）' % de_aligned(name, 'KOM_R3D'),
               fill=(90, 90, 90), font=F_XS)
out1 = os.path.join(DIR, 'FIG_firstframe_panels.jpg')
c.save(out1, quality=92); print('saved', out1, c.size)

# ---------- 条形图 ----------
items = [
    ('C 原矩阵', de_aligned('C', 'KOM_R3D'), True),
    ('C raw', pairs[('C', 'KOM_R3D')][0], False),
    ('D = A·B⁻¹·C', de_aligned('D', 'KOM_R3D'), True),
    ('D raw', pairs[('D', 'KOM_R3D')][0], False),
    ('KOM_Z9', de_aligned('KZ9', 'KOM_R3D'), True),
    ('KZ9 raw', pairs[('KZ9', 'KOM_R3D')][0], False),
]
bw, bh, gap = 15, 15, 32
H2 = 46 + len(items) * (bh + gap) + 26
c2 = Image.new('RGB', (760, H2), (245, 245, 245)); d2 = ImageDraw.Draw(c2)
d2.text((pad, 8), '对 Komodo R3D 的 ΔE00：raw vs 曝光对齐', fill=(20, 20, 20), font=F_T)
x0, maxv = 150, 5.5; scale = (760 - x0 - 60) / maxv
for i, (lab, v, al) in enumerate(items):
    y = 46 + i * (bh + gap)
    d2.text((pad, y - 2), lab, fill=(40, 40, 40), font=F_S)
    col = (70, 110, 160) if al else (190, 130, 70)
    d2.rectangle([x0, y, x0 + max(1, v * scale), y + bh], fill=col)
    d2.text((x0 + v * scale + 5, y - 1), '%.2f' % v, fill=(50, 50, 50), font=F_XS)
y = 46 + len(items) * (bh + gap)
d2.rectangle([x0, y, x0 + 10, y + 8], fill=(70, 110, 160)); d2.text((x0 + 14, y - 3), '对齐（口径 B）', fill=(60, 60, 60), font=F_XS)
d2.rectangle([x0 + 140, y, x0 + 150, y + 8], fill=(190, 130, 70)); d2.text((x0 + 154, y - 3), 'raw 未对齐', fill=(60, 60, 60), font=F_XS)
out2 = os.path.join(DIR, 'FIG_firstframe_bars.jpg')
c2.save(out2, quality=92); print('saved', out2, c2.size)
