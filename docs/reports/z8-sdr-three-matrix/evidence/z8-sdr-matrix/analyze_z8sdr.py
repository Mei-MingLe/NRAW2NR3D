# -*- coding: utf-8 -*-
"""Z8 SDR：原厂 / 仅换格式 / 矩阵 D / KOM_Z9 —— 同帧四联 + 双轴分解"""
import json, os
import numpy as np
from PIL import Image, ImageDraw, ImageFont
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager

D = r"E:\TEST-NikonZ\_work_z8"
OUT = os.path.join(D, "assets")
os.makedirs(OUT, exist_ok=True)
font_path = next((p for p in (r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\simhei.ttf") if os.path.exists(p)), None)
if font_path:
    font_manager.fontManager.addfont(font_path)
    plt.rcParams["font.family"] = font_manager.FontProperties(fname=font_path).get_name()
plt.rcParams["axes.unicode_minus"] = False

ITEMS = [("z8s_src", "原片 SDR（NRAW · 矩阵 C）"),
         ("z8s_C", "仅换格式（NR3D · 矩阵 C 未改）"),
         ("z8s_D", "矩阵 D（还原 R3D NE）"),
         ("z8s_K", "矩阵 KOM_Z9（贴近 Komodo）")]

M = np.array([[0.4124564, 0.3575761, 0.1804375],
              [0.2126729, 0.7151522, 0.0721750],
              [0.0193339, 0.1191920, 0.9503041]], dtype=np.float32)
W = np.array([0.95047, 1.0, 1.08883], dtype=np.float32)

def to_lab(rgb):
    c = rgb.astype(np.float32) / 255.0
    lin = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    xyz = lin @ M.T / W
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

imgs = {t: np.asarray(Image.open(os.path.join(D, t + ".png")).convert("RGB")) for t, _ in ITEMS}
ref = imgs["z8s_C"].astype(np.int16)
Rr, Gr, Br = ref[..., 0], ref[..., 1], ref[..., 2]
mask_blue = (Br - np.maximum(Rr, Gr) > 15) & (Br > 30)
mask_green = (Gr - Rr > 10) & (Gr - Br > 10) & (Gr > 40)
print("blue %", round(float(mask_blue.mean()*100), 2), "green %", round(float(mask_green.mean()*100), 2))

labs = {t: to_lab(imgs[t]) for t, _ in ITEMS}
stats = {}
for t, label in ITEMS:
    L = labs[t]; C = np.hypot(L[..., 1], L[..., 2])
    row = dict(label=label,
               L_mean=round(float(L[..., 0].mean()), 1), C_mean=round(float(C.mean()), 1),
               blue_L=round(float(L[..., 0][mask_blue].mean()), 1), blue_C=round(float(C[mask_blue].mean()), 1),
               green_L=round(float(L[..., 0][mask_green].mean()), 1), green_C=round(float(C[mask_green].mean()), 1))
    for other in ("z8s_src", "z8s_C"):
        d = de00(L, labs[other])
        row[f"dE_vs_{other}"] = round(float(d.mean()), 2)
        row[f"dEblue_vs_{other}"] = round(float(d[mask_blue].mean()), 2)
        row[f"dEgreen_vs_{other}"] = round(float(d[mask_green].mean()), 2)
    stats[t] = row
print(json.dumps(stats, ensure_ascii=False, indent=1))
json.dump(stats, open(os.path.join(OUT, "stats_z8sdr.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)

# montage
Wm = 680
th = [Image.open(os.path.join(D, t + ".png")).convert("RGB").resize((Wm, int(4128*Wm/4128*0 + 2322*Wm/4128)), Image.LANCZOS) for t, _ in ITEMS]
hh = th[0].height
canvas = Image.new("RGB", (Wm*2, (hh+30)*2), (28, 28, 30))
dr = ImageDraw.Draw(canvas); fnt = ImageFont.truetype(font_path, 20) if font_path else None
for i, im in enumerate(th):
    x, y = (i % 2)*Wm, (i//2)*(hh+30)+30
    canvas.paste(im, (x, y)); dr.text((x+8, y-26), ITEMS[i][1], fill=(240,240,240), font=fnt)
canvas.save(os.path.join(OUT, "fig_4up.jpg"), quality=90)

# bars: dE vs C (matrix axis) and vs src (path axis)
fig, ax = plt.subplots(figsize=(9, 4.2), facecolor="#1C1C1E")
short = ["原片\n(NRAW·C)", "仅换格式\n(NR3D·C)", "矩阵 D", "KOM_Z9"]
xs = np.arange(4); w = .26
ax.bar(xs - w, [stats[t]["dE_vs_z8s_src"] for t, _ in ITEMS], w, label="vs 原片（路径+格式）", color="#8E8E93")
ax.bar(xs,     [stats[t]["dE_vs_z8s_C"] for t, _ in ITEMS], w, label="vs 仅换格式（纯矩阵）", color="#3BA7C4")
ax.bar(xs + w, [stats[t]["dEblue_vs_z8s_C"] for t, _ in ITEMS], w, label="蓝区 vs 仅换格式", color="#5AC8FA")
ax.set_xticks(xs); ax.set_xticklabels(short, color="#F2F2F7")
ax.set_title("ΔE00：路径轴 vs 矩阵轴", color="#F2F2F7")
ax.set_facecolor("#2C2C2E"); ax.tick_params(colors="#F2F2F7"); ax.spines[:].set_color("#3A3A3C")
ax.grid(axis="y", color="#3A3A3C", lw=.6, alpha=.7)
leg = ax.legend(facecolor="#2C2C2E", edgecolor="#3A3A3C")
for txt in leg.get_texts(): txt.set_color("#F2F2F7")
fig.tight_layout(); fig.savefig(os.path.join(OUT, "fig_axes.png"), dpi=170, facecolor="#1C1C1E"); plt.close(fig)

# heatmap dE (KOM vs C) downsampled 1/12
dK = de00(labs["z8s_K"], labs["z8s_C"])[::12, ::12]
fig, ax = plt.subplots(figsize=(7, 4), facecolor="#1C1C1E")
im = ax.imshow(dK, cmap="inferno")
ax.set_title("ΔE00（KOM_Z9 − 仅换格式 C）空间分布", color="#F2F2F7")
ax.axis("off"); cb = fig.colorbar(im, ax=ax); cb.ax.tick_params(colors="#F2F2F7")
fig.tight_layout(); fig.savefig(os.path.join(OUT, "fig_heat.png"), dpi=170, facecolor="#1C1C1E"); plt.close(fig)
print("done")
