# -*- coding: utf-8 -*-
"""Z9 NRAW2NR3D 三素材首帧对比：24 块采样 + ΔE 矩阵 + 曝光对齐 + 细分。
口径沿用主包：IPP2 MEDIUM/R2 出图，Z9_NRAW 栅格，6 中性块中位数增益→ZR NRAW。
"""
import os, sys, json
import numpy as np
sys.path.insert(0, r'D:\Tool\破解\CEVA\_probe\素材对比')
import analyze_sdr3 as A
import cv2

BASE = r'D:\Tool\破解\CEVA\_probe\素材对比'
DIR = os.path.join(BASE, 'export', 'z9_nraw2nr3d')
REF = json.load(open(os.path.join(BASE, 'analysis', '2x2', 'patches_24_raw.json'), encoding='utf-8'))
CAL = json.load(open(os.path.join(BASE, '_manual_test', 'grid3_corners.json'), encoding='utf-8'))
CK = 'Z9_NRAW'

def rd(p): return cv2.imdecode(np.fromfile(p, dtype=np.uint8), cv2.IMREAD_COLOR)
def warp(img, c):
    h, w = img.shape[:2]
    s = np.float32([[x * w, y * h] for x, y in c]); d = np.float32([[0, 0], [600, 0], [600, 400], [0, 400]])
    return cv2.warpPerspective(img, cv2.getPerspectiveTransform(s, d), (600, 400), flags=cv2.INTER_AREA)
def patches(img):
    h0, w0 = img.shape[:2]
    if w0 != 1600:
        img = cv2.resize(img, (1600, int(round(1600.0 * h0 / w0))), interpolation=cv2.INTER_AREA)
    d = CAL['diag'][CK]; c = CAL['corners'][CK]
    Px, Py, gx, gy = d['Px'], d['Py'], d['gx'], d['gy']; wx, wy = Px - gx, Py - gy
    wp = warp(img, c); vals = []
    for j in range(4):
        for i in range(6):
            cx = i * Px + wx / 2; cy = j * Py + wy / 2; hx, hy = 0.30 * Px, 0.30 * Py
            q = wp[int(cy - hy):int(cy + hy), int(cx - hx):int(cx + hx)].astype(np.float32)
            vals.append(q.reshape(-1, 3).mean(axis=0))
    return np.array(vals)
def lin(r): return np.where(r <= 0.04045, r / 12.92, ((r + 0.055) / 1.055) ** 2.4)
def srgb(l): return np.where(l <= 0.0031308, l * 12.92, 1.055 * l ** (1 / 2.4) - 0.055) * 255
def Y_of(r):
    l = lin(np.asarray(r, np.float64) / 255.0)
    return 0.2126 * l[..., 0] + 0.7152 * l[..., 1] + 0.0722 * l[..., 2]
def de(a, b):
    return float(A.delta_e00(A.srgb_to_lab(np.asarray(a, np.float64)),
                             A.srgb_to_lab(np.asarray(b, np.float64))).mean())

names = [('C', 'C 原矩阵', 'DSC_9319.R3D'), ('D', 'D=A·B⁻¹·C', 'DSC_9319-A.R3D'),
         ('KZ9', 'KOM_Z9 拟合', 'DSC_9319-B.R3D')]
P = {}
for tag, label, fn in names:
    P[tag] = patches(rd(os.path.join(DIR, tag + '_IPP2.png')))
    print('%-5s white=%s' % (tag, np.round(P[tag][18], 1)), flush=True)

# 参考项：主包已有素材（同 IPP2 链）
for k in ('ZR_NRAW', 'Z9_NRAW', 'Z9_NRAW_N', 'Z9_NRAW_nm', 'KOM_R3D', 'ZR_R3DNE'):
    P[k] = np.array(REF['items'][k]['rgb'])

print('\n链路自检：C vs 主包 Z9_NRAW_N（同源同矩阵 C）')
print('  ΔE = %.2f，maxdiff = %.1f' % (de(P['C'], P['Z9_NRAW_N']), np.abs(P['C'] - P['Z9_NRAW_N']).max()))

Yr = Y_of(P['ZR_NRAW']); G = {}
for k, v in P.items():
    ym = Y_of(v)
    G[k] = float(np.median([Yr[i] / ym[i] for i in range(18, 24) if ym[i] > 1e-5]))
AL = {k: np.clip(srgb(np.clip(lin(v / 255.0) * G[k], 0, 1)), 0, 255) for k, v in P.items()}

print('\n增益 → ZR NRAW')
for tag, _, _ in names:
    print('  %-5s %.3f' % (tag, G[tag]))

print('\nΔE00（24 块均值）  raw / 对齐')
pairs = [('C', 'D'), ('C', 'KZ9'), ('D', 'KZ9'),
         ('C', 'Z9_NRAW_N'), ('C', 'KOM_R3D'), ('D', 'KOM_R3D'), ('KZ9', 'KOM_R3D'),
         ('C', 'Z9_NRAW'), ('D', 'Z9_NRAW'), ('KZ9', 'Z9_NRAW'),
         ('D', 'ZR_R3DNE'), ('KZ9', 'ZR_R3DNE')]
rows = []
for a, b in pairs:
    r_, a_ = de(P[a], P[b]), de(AL[a], AL[b])
    rows.append({'a': a, 'b': b, 'raw': round(r_, 2), 'aligned': round(a_, 2)})
    print('  %-12s %6.2f / %6.2f' % (a + ' ↔ ' + b, r_, a_))

print('\n细分（对齐→Komodo）：肤色1-6 / 饱和7-18 / 灰阶19-24')
seg = {}
for tag, _, _ in names:
    d = A.delta_e00(A.srgb_to_lab(AL[tag]), A.srgb_to_lab(AL['KOM_R3D']))
    seg[tag] = [round(d[:6].mean(), 2), round(d[6:18].mean(), 2), round(d[18:].mean(), 2)]
    print('  %-5s %5.2f  %5.2f  %5.2f' % (tag, *seg[tag]))

print('\n逐块 ΔE（对齐→Komodo）：C / D / KZ9')
per = {}
for tag, _, _ in names:
    per[tag] = [round(float(x), 1) for x in A.delta_e00(A.srgb_to_lab(AL[tag]), A.srgb_to_lab(AL['KOM_R3D']))]
    print('  %-4s %s' % (tag, ' '.join('%4.1f' % x for x in per[tag])))

# 完整 4x4 矩阵（三个新素材 + Komodo），对齐后
keys = ['C', 'D', 'KZ9', 'KOM_R3D']
mat = [[round(float(A.delta_e00(A.srgb_to_lab(AL[a]), A.srgb_to_lab(AL[b])).mean()), 2) for b in keys] for a in keys]
print('\n对齐后 4×4 矩阵:')
print('       ' + ' '.join('%9s' % k for k in keys))
for k, row in zip(keys, mat):
    print('%-8s' % k + ' '.join('%9.2f' % x for x in row))

out = {
    'names': {tag: {'label': label, 'src': fn} for tag, label, fn in names},
    'gain': G, 'patch_raw': {k: np.asarray(v).round(2).tolist() for k, v in P.items()},
    'patch_aln': {k: np.asarray(v).round(2).tolist() for k, v in AL.items()},
    'pairs': rows, 'segment': seg, 'per_patch': per,
    'matrix_aligned': {'keys': keys, 'values': mat},
    'selfcheck_C_vs_Z9_NRAW_N': round(float(de(P['C'], P['Z9_NRAW_N'])), 2),
}
json.dump(out, open(os.path.join(DIR, 'compare.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

# CSV（便于复核）
with open(os.path.join(DIR, 'pairs.csv'), 'w', encoding='utf-8-sig') as f:
    f.write('a,b,dE_raw,dE_aligned\n')
    for r_ in rows:
        f.write('%s,%s,%.2f,%.2f\n' % (r_['a'], r_['b'], r_['raw'], r_['aligned']))
with open(os.path.join(DIR, 'matrix_aligned.csv'), 'w', encoding='utf-8-sig') as f:
    f.write(',' + ','.join(keys) + '\n')
    for k, row in zip(keys, mat):
        f.write(k + ',' + ','.join('%.2f' % x for x in row) + '\n')
print('\nsaved', DIR)
