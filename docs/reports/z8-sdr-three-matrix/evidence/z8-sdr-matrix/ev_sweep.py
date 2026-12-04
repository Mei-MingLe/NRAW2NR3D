# -*- coding: utf-8 -*-
"""0 / -1 / -1.5 / -2 EV 四档扫描：路径轴与矩阵轴"""
import json, os
import numpy as np
from PIL import Image

D = r"E:\TEST-NikonZ\_work_z8ev"
LEVELS = [("0", "ev0"), ("-1", "evm1"), ("-1.5", "evm15"), ("-2", "evm2")]
M = np.array([[0.4124564, 0.3575761, 0.1804375],
              [0.2126729, 0.7151522, 0.0721750],
              [0.0193339, 0.1191920, 0.9503041]], dtype=np.float32)
Wt = np.array([0.95047, 1.0, 1.08883], dtype=np.float32)

def to_lab(rgb):
    c = rgb.astype(np.float32) / 255.0
    lin = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    xyz = lin @ M.T / Wt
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

res = {}
for lvl, suf in LEVELS:
    imgs = {t: np.asarray(Image.open(os.path.join(D, f"z8_{t}_{suf}.png")).convert("RGB"))
            for t in ("src", "C", "D", "K")}
    labs = {t: to_lab(imgs[t]) for t in imgs}
    ref = imgs["C"].astype(np.int16)
    mblue = (ref[...,2] - np.maximum(ref[...,0], ref[...,1]) > 15) & (ref[...,2] > 30)
    d = {}
    for name, (a, b) in {"path": ("src", "C"), "C_D": ("C", "D"), "C_K": ("C", "K")}.items():
        e = de00(labs[a], labs[b])
        d[name] = dict(mean=round(float(e.mean()), 2), p95=round(float(np.percentile(e, 95)), 2),
                       gt3=round(float((e > 3).mean()*100), 2), blue=round(float(e[mblue].mean()), 2))
    d["L_C"] = round(float(labs["C"][..., 0].mean()), 1)
    d["clip"] = round(float((imgs["C"].max(-1) >= 254).mean()*100), 2)
    res[lvl] = d
print(json.dumps(res, ensure_ascii=False, indent=1))
json.dump(res, open(os.path.join(D, "ev_sweep4.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
