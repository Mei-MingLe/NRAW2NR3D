# -*- coding: utf-8 -*-
"""VED_3894 蓝色 H/S 渐变：四矩阵首帧量化 + 出图"""
import json, os
import numpy as np
from PIL import Image, ImageDraw, ImageFont
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager

D = r"E:\TEST-NikonZ\_probe_nraw2nr3d"
OUT = os.path.join(D, "report_assets")
os.makedirs(OUT, exist_ok=True)
items = [("orig", "原厂 C", "v_orig.png"), ("D", "还原 R3D NE (D)", "v_D.png"),
         ("KOM", "贴近 Komodo (KOM_Z9)", "v_KOM.png"), ("green", "自定义 绿调", "v_green.png")]
imgs = {t: np.asarray(Image.open(os.path.join(D, f)).convert("RGB")).astype(np.float64) for t, _, f in items}

# CJK font
font_path = None
for p in (r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\msyhbd.ttc", r"C:\Windows\Fonts\simhei.ttf"):
    if os.path.exists(p):
        font_path = p; break
if font_path:
    font_manager.fontManager.addfont(font_path)
    plt.rcParams["font.family"] = font_manager.FontProperties(fname=font_path).get_name()
plt.rcParams["axes.unicode_minus"] = False

# ---------- locate chart quad ----------
o = imgs["orig"]
R, G, B = o[..., 0], o[..., 1], o[..., 2]
mask = (B - R > 50) & (B - G > 25) & (B > 40)
ys, xs = np.where(mask)
y0, y1 = int(np.percentile(ys, 0.5)), int(np.percentile(ys, 99.5))
x0, x1 = int(np.percentile(xs, 0.5)), int(np.percentile(xs, 99.5))

def robust_fit(yy, xx):
    keep = np.ones(len(xx), bool)
    for _ in range(3):
        p = np.polyfit(yy[keep], xx[keep], 1)
        res = np.abs(np.polyval(p, yy) - xx)
        keep = res < max(3, 3 * np.median(res[np.isfinite(res)]) + 1e-9)
    return p
rowsL, rowsR, ysL = [], [], []
for y in range(y0, y1 + 1):
    xr = np.where(mask[y])[0]
    if len(xr) < 20: continue
    rowsL.append(np.percentile(xr, 2)); rowsR.append(np.percentile(xr, 98)); ysL.append(y)
ysL = np.array(ysL)
pL = robust_fit(ysL, np.array(rowsL)); pR = robust_fit(ysL, np.array(rowsR))
colsT, colsB, xsT = [], [], []
for x in range(x0, x1 + 1):
    yr = np.where(mask[:, x])[0]
    if len(yr) < 20: continue
    colsT.append(np.percentile(yr, 2)); colsB.append(np.percentile(yr, 98)); xsT.append(x)
xsT = np.array(xsT)
pT = robust_fit(xsT, np.array(colsT)); pB = robust_fit(xsT, np.array(colsB))

def inter(ph, pv):
    a, b = ph; c, d = pv
    y = (c * b + d) / (1 - c * a); return np.array([a * y + b, y])
tl, tr, br, bl = inter(pL, pT), inter(pR, pT), inter(pR, pB), inter(pL, pB)
Q = (tl, tr, br, bl)
def bl_interp(u, v):
    return (tl * (1 - u) + tr * u) * (1 - v) + (bl * (1 - u) + br * u) * v

NR = NC = 9
S_LAB = [100, 90, 85, 80, 75, 70, 65, 60, 55]
H_LAB = [230, 235, 240, 250, 255, 260, 265, 270, 275]

grids = {}
for t, _, f in items:
    a = imgs[t]; g = np.zeros((NR, NC, 3))
    for r in range(NR):
        for c in range(NC):
            x, y = bl_interp((c + .5) / NC, (r + .5) / NR); x, y = int(round(x)), int(round(y))
            g[r, c] = a[y-10:y+10, x-10:x+10].reshape(-1, 3).mean(0)
    grids[t] = g

def srgb_to_lin(c):
    c = c / 255.0
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
M = np.array([[0.4124564, 0.3575761, 0.1804375],
              [0.2126729, 0.7151522, 0.0721750],
              [0.0193339, 0.1191920, 0.9503041]])
W = np.array([0.95047, 1.0, 1.08883])
def rgb_to_lab(rgb):
    xyz = srgb_to_lin(rgb) @ M.T / W
    f = np.where(xyz > 0.008856, np.cbrt(xyz), (7.787 * xyz) + 16 / 116)
    return np.stack([116*f[...,1]-16, 500*(f[...,0]-f[...,1]), 200*(f[...,1]-f[...,2])], -1)

def de00(l1, l2):
    L1,a1,b1 = l1[...,0],l1[...,1],l1[...,2]; L2,a2,b2 = l2[...,0],l2[...,1],l2[...,2]
    C1=np.hypot(a1,b1); C2=np.hypot(a2,b2); Cm=(C1+C2)/2
    G=0.5*(1-np.sqrt(Cm**7/(Cm**7+25**7+1e-12)))
    a1p=(1+G)*a1; a2p=(1+G)*a2; C1p=np.hypot(a1p,b1); C2p=np.hypot(a2p,b2)
    h1p=np.degrees(np.arctan2(b1,a1p))%360; h2p=np.degrees(np.arctan2(b2,a2p))%360
    dLp=L2-L1; dCp=C2p-C1p; dhp=h2p-h1p
    dhp=np.where(dhp>180,dhp-360,np.where(dhp<-180,dhp+360,dhp)); dhp=np.where(C1p*C2p==0,0,dhp)
    dHp=2*np.sqrt(C1p*C2p)*np.sin(np.radians(dhp)/2)
    Lpm=(L1+L2)/2; Cpm=(C1p+C2p)/2; hsum=h1p+h2p; hdiff=np.abs(h1p-h2p)
    hpm=np.where(C1p*C2p==0,hsum,np.where(hdiff<=180,hsum/2,np.where(hsum<360,(hsum+360)/2,(hsum-360)/2)))
    T=(1-0.17*np.cos(np.radians(hpm-30))+0.24*np.cos(np.radians(2*hpm))
       +0.32*np.cos(np.radians(3*hpm+6))-0.20*np.cos(np.radians(4*hpm-63)))
    dth=30*np.exp(-(((hpm-275)/25)**2)); Rc=2*np.sqrt(Cpm**7/(Cpm**7+25**7+1e-12))
    Sl=1+(0.015*(Lpm-50)**2)/np.sqrt(20+(Lpm-50)**2); Sc=1+0.045*Cpm; Sh=1+0.015*Cpm*T
    Rt=-np.sin(np.radians(2*dth))*Rc
    return np.sqrt((dLp/Sl)**2+(dCp/Sc)**2+(dHp/Sh)**2+Rt*(dCp/Sc)*(dHp/Sh))

lab = {t: rgb_to_lab(grids[t]) for t, _, _ in items}
stats = {}
pairS = {}
for t, _, _ in items:
    Lc = lab[t]
    de = de00(Lc, lab["orig"])
    percellS = np.array([[float(de00(Lc[r:r+1, c], Lc[r:r+1, c+1])[0]) for c in range(NC-1)] for r in range(NR)])
    percellH = np.array([[float(de00(Lc[r:r+1, c], Lc[r+1:r+2, c])[0]) for c in range(NC)] for r in range(NR-1)])
    vals = percellS.ravel()
    stats[t] = dict(
        dE_vs_orig_mean=round(float(de.mean()), 2), dE_vs_orig_max=round(float(de.max()), 2),
        L_mean=round(float(Lc[...,0].mean()), 1), L_min=round(float(Lc[...,0].min()), 1),
        C_mean=round(float(np.hypot(Lc[...,1],Lc[...,2]).mean()), 1),
        C_max=round(float(np.hypot(Lc[...,1],Lc[...,2]).max()), 1),
        adjS_median=round(float(np.median(vals)), 2), adjS_min=round(float(vals.min()), 2),
        adjS_lt1_pct=round(float((vals < 1).mean()*100), 1),
        adjS_lt2_pct=round(float((vals < 2).mean()*100), 1),
        adjH_median=round(float(np.median(percellH)), 2))
    pairS[t] = [round(float(percellS[:, i].mean()), 2) for i in range(NC-1)]
print(json.dumps(stats, ensure_ascii=False, indent=1))
print("pairs:", S_LAB)
for t in pairS: print(t, pairS[t])
json.dump({"stats": stats, "pairs": pairS, "S": S_LAB, "H": H_LAB}, open(os.path.join(OUT, "stats.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
np.save(os.path.join(OUT, "grids.npy"), np.stack([grids[t] for t, _, _ in items]))
json.dump({t: grids[t].round(2).tolist() for t, _, _ in items}, open(os.path.join(OUT, "grids_rgb.json"), "w"), indent=0)

# ---------- figures ----------
C_BG = "#1C1C1E"; C_FG = "#F2F2F7"; C_ACC = "#3BA7C4"

# 1) 4-up with labels
W = 760
th = [Image.open(os.path.join(D, f)).convert("RGB").resize((W, int(Image.open(os.path.join(D, f)).height*W/Image.open(os.path.join(D, f)).width)), Image.LANCZOS) for _, _, f in items]
h = th[0].height
canvas = Image.new("RGB", (W*2, h*2+64), C_BG)
for i, im in enumerate(th):
    canvas.paste(im, ((i % 2)*W, (i//2)*(h+32)+32))
d = ImageDraw.Draw(canvas)
fnt = ImageFont.truetype(font_path, 22) if font_path else None
for i, (_, label, _) in enumerate(items):
    d.text(((i % 2)*W+12, (i//2)*(h+32)+6), label, fill=C_FG, font=fnt)
canvas.save(os.path.join(OUT, "fig_4up.jpg"), quality=92)

# 2) crop: 深蓝段 S100..75 / H240..275
def crop_uv(u0, u1, v0, v1, pad=6):
    pts = np.array([bl_interp(u0, v0), bl_interp(u1, v0), bl_interp(u1, v1), bl_interp(u0, v1)])
    x_min = max(0, int(pts[:, 0].min())-pad); x_max = int(pts[:, 0].max())+pad
    y_min = max(0, int(pts[:, 1].min())-pad); y_max = int(pts[:, 1].max())+pad
    return (x_min, y_min, x_max, y_max)
box = crop_uv(0.0, 4/9, 2/9, 1.0)
crops = [Image.open(os.path.join(D, f)).convert("RGB").crop(box) for _, _, f in items[:3]]
cw = 560
crops = [c.resize((cw, int(c.height*cw/c.width)), Image.LANCZOS) for c in crops]
chh = crops[0].height
strip = Image.new("RGB", (cw*3, chh+30), C_BG)
for i, c in enumerate(crops):
    strip.paste(c, (i*cw, 30))
d = ImageDraw.Draw(strip)
for i, (_, label, _) in enumerate(items[:3]):
    d.text((i*cw+8, 4), label, fill=C_FG, font=fnt)
strip.save(os.path.join(OUT, "fig_darkblue_crop.jpg"), quality=92)

# 3) bars: L*, C*, adjS<1%
fig, axes = plt.subplots(1, 3, figsize=(13.5, 4.2), facecolor=C_BG)
labels = [l for _, l, _ in items]
short = ["原厂 C", "还原 D", "KOM_Z9", "绿调"]
colors = ["#8E8E93", "#3BA7C4", "#5AC8FA", "#9B8CF0"]
for ax, key, title in zip(axes, ["L_mean", "C_mean", "adjS_lt1_pct"],
                          ["蓝区平均 L*（越亮越高）", "蓝区平均 C*（越艳越高）", "相邻 S 档 ΔE00<1 占比 %"]):
    vals = [stats[t][key] for t, _, _ in items]
    ax.bar(short, vals, color=colors)
    for i, v in enumerate(vals):
        ax.text(i, v, f"{v:g}", ha="center", va="bottom", color=C_FG, fontsize=11)
    ax.set_title(title, color=C_FG, fontsize=12)
    ax.set_facecolor("#2C2C2E")
    ax.tick_params(colors=C_FG); ax.spines[:].set_color("#3A3A3C")
    ax.grid(axis="y", color="#3A3A3C", lw=.6, alpha=.7)
fig.tight_layout()
fig.savefig(os.path.join(OUT, "fig_bars.png"), dpi=160, facecolor=C_BG)
plt.close(fig)

# 4) heatmap dE(KOM vs orig) 9x9
fig, ax = plt.subplots(figsize=(6.4, 5.4), facecolor=C_BG)
de = de00(lab["KOM"], lab["orig"])
im = ax.imshow(de, cmap="magma", aspect="auto")
ax.set_xticks(range(NC)); ax.set_xticklabels(S_LAB); ax.set_yticks(range(NR)); ax.set_yticklabels(H_LAB)
ax.set_xlabel("S（饱和档）", color=C_FG); ax.set_ylabel("H（色相角）", color=C_FG)
ax.set_title("ΔE00（KOM_Z9 − 原厂 C）逐格", color=C_FG)
ax.tick_params(colors=C_FG)
for i in range(NR):
    for j in range(NC):
        ax.text(j, i, f"{de[i,j]:.1f}", ha="center", va="center",
                color="white" if de[i,j] < de.max()*.6 else "black", fontsize=7)
cb = fig.colorbar(im, ax=ax); cb.ax.tick_params(colors=C_FG)
fig.tight_layout(); fig.savefig(os.path.join(OUT, "fig_heatmap_kom.png"), dpi=170, facecolor=C_BG)
plt.close(fig)

# 5) per-pair bar (adjacent S separability), 4 variants
fig, ax = plt.subplots(figsize=(10, 4.2), facecolor=C_BG)
x = np.arange(NC-1); w = .2
for k, (t, _, _) in enumerate(items):
    ax.bar(x+(k-1.5)*w, pairS[t], w, label=short[k], color=colors[k])
ax.set_xticks(x); ax.set_xticklabels([f"{S_LAB[i]}→{S_LAB[i+1]}" for i in range(NC-1)])
ax.axhline(1, color="#FF453A", ls="--", lw=1)
ax.text(NC-1.6, 1.05, "ΔE00 = 1（刚可分辨）", color="#FF453A", fontsize=9)
ax.set_title("相邻 S 档的 ΔE00 均值（9 行平均）", color=C_FG)
ax.set_facecolor("#2C2C2E"); ax.tick_params(colors=C_FG); ax.spines[:].set_color("#3A3A3C")
ax.grid(axis="y", color="#3A3A3C", lw=.6, alpha=.7)
leg = ax.legend(facecolor="#2C2C2E", edgecolor="#3A3A3C")
for txt in leg.get_texts(): txt.set_color(C_FG)
fig.tight_layout(); fig.savefig(os.path.join(OUT, "fig_pairs.png"), dpi=170, facecolor=C_BG)
plt.close(fig)
print("figs done ->", OUT)
