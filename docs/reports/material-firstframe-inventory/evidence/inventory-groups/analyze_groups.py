# -*- coding: utf-8 -*-
"""全素材首帧：分组对照统计 + 拼图"""
import json, os
import numpy as np
from PIL import Image, ImageDraw, ImageFont
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager

D = r"E:\TEST-NikonZ\_probe_all"
OUT = os.path.join(D, "report_assets")
os.makedirs(OUT, exist_ok=True)

font_path = None
for p in (r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\simhei.ttf"):
    if os.path.exists(p):
        font_path = p; break
if font_path:
    font_manager.fontManager.addfont(font_path)
    plt.rcParams["font.family"] = font_manager.FontProperties(fname=font_path).get_name()
plt.rcParams["axes.unicode_minus"] = False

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

GROUPS = {
    "CYX_ZR_雾霾城市": ("cyx_native", [
        ("cyx_native", "原生 R3D NE（4032）"),
        ("cyx_nev", "N-RAW 原厂 C（6048→缩放）"),
        ("cyx_A", "N-RAW + D（A 口径）"),
        ("cyx_B", "NR3D + KOM_Z9（B 口径）")]),
    "Z63_碰碰车": ("z63_nev", [
        ("z63_nev", "N-RAW 原厂 C"),
        ("z63_C", "改后缀 NR3D（矩阵仍是 C）"),
        ("z63_A", "矩阵 D"),
        ("z63_B", "矩阵 KOM_Z9")]),
    "Z8_机内三模式": ("z8_sdr", [
        ("z8_sdr", "SDR 模式"),
        ("z8_nlog", "N-Log 模式")]),
}
SINGLES = [("sun", "ZR × RED 向日葵（NR3D, 矩阵 D）"),
           ("z5", "Z5 II（N-RAW, C）"),
           ("z8b", "Z8 暗部测试（N-RAW, C）")]

refs, labs, stats = {}, {}, {}
for g, (ref_tag, members) in GROUPS.items():
    ref = np.asarray(Image.open(os.path.join(D, ref_tag + ".png")).convert("RGB"))
    h, w = ref.shape[:2]
    refs[g] = (ref, w, h)
    labs[g] = {}
    for tag, _ in members:
        im = Image.open(os.path.join(D, tag + ".png")).convert("RGB")
        if im.size != (w, h):
            im = im.resize((w, h), Image.LANCZOS)
        a = np.asarray(im)
        labs[g][tag] = to_lab(a)
    # blue mask from reference: blue-dominant, not near-black/white
    r = ref.astype(np.int16)
    bm = (r[..., 2] - np.maximum(r[..., 0], r[..., 1]) > 20) & (r[..., 2] > 40) & (r[..., 2] < 250)
    stats[g] = {}
    for tag, label in members:
        a = np.asarray(Image.open(os.path.join(D, tag + ".png")).convert("RGB").resize((w, h), Image.LANCZOS))
        L = labs[g][tag]
        C = np.hypot(L[..., 1], L[..., 2])
        d = de00(L, labs[g][ref_tag])
        rows = dict(label=label, px=int(a.shape[0]*a.shape[1]),
                    blue_ratio=round(float(bm.mean()*100), 1),
                    L_mean=round(float(L[..., 0].mean()), 1),
                    C_mean=round(float(C.mean()), 1),
                    blue_L_mean=round(float(L[..., 0][bm].mean()), 1) if bm.any() else None,
                    blue_C_mean=round(float(C[bm].mean()), 1) if bm.any() else None,
                    dE_mean=round(float(d.mean()), 2), dE_blue=round(float(d[bm].mean()), 2) if bm.any() else None,
                    dE_p95=round(float(np.percentile(d, 95)), 2),
                    B_ge250_pct=round(float((a[..., 2] >= 250).mean()*100), 2),
                    any_ge254_pct=round(float((a.max(-1) >= 254).mean()*100), 2))
        stats[g][tag] = rows

def save_montage(tags_labels, fn, cols=None, W=680):
    n = len(tags_labels)
    cols = cols or (2 if n > 2 else n)
    rows = (n + cols - 1)//cols
    th = []
    for tag, _ in tags_labels:
        im = Image.open(os.path.join(D, tag + ".png")).convert("RGB")
        th.append(im.resize((W, int(im.height*W/im.width)), Image.LANCZOS))
    hh = th[0].height
    canvas = Image.new("RGB", (W*cols, (hh+30)*rows), (28, 28, 30))
    dr = ImageDraw.Draw(canvas)
    fnt = ImageFont.truetype(font_path, 20) if font_path else None
    for i, im in enumerate(th):
        x = (i % cols)*W; y = (i//cols)*(hh+30)+30
        canvas.paste(im, (x, y))
        dr.text((x+8, y-26), tags_labels[i][1], fill=(240, 240, 240), font=fnt)
    canvas.save(os.path.join(OUT, fn), quality=90)
    return canvas.size

sizes = {}
for g, (ref_tag, members) in GROUPS.items():
    sizes[g] = save_montage([(t, l) for t, l in members], "fig_" + ("cyx" if "CYX" in g else ("z63" if "Z63" in g else "z8")) + ".jpg",
                            cols=2 if len(members) > 2 else 2)
for tag, label in SINGLES:
    pass

print(json.dumps(stats, ensure_ascii=False, indent=1))
json.dump(stats, open(os.path.join(OUT, "stats_groups.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("montage sizes", sizes)
