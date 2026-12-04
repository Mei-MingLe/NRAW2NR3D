# -*- coding: utf-8 -*-
import os, json
import numpy as np
from PIL import Image, ImageDraw, ImageFont
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager

D = r"E:\TEST-NikonZ\_work_z8ev"
OUT = os.path.join(D, "assets"); os.makedirs(OUT, exist_ok=True)
fp = next((p for p in (r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\simhei.ttf") if os.path.exists(p)), None)
if fp:
    font_manager.fontManager.addfont(fp)
    plt.rcParams["font.family"] = font_manager.FontProperties(fname=fp).get_name()
plt.rcParams["axes.unicode_minus"] = False

EVS = [("0", "ev0", "0 EV"), ("-1", "evm1", "−1 EV"), ("-1.5", "evm15", "−1.5 EV"), ("-2", "evm2", "−2 EV")]
ROWS = [("C", "矩阵 C（仅换格式）"), ("K", "KOM_Z9")]
W = 420
th = {}
for tag, _ in ROWS:
    for ev, suf, _lab in EVS:
        im = Image.open(os.path.join(D, f"z8_{tag}_{suf}.png")).convert("RGB")
        th[(tag, ev)] = im.resize((W, int(im.height * W / im.width)), Image.LANCZOS)
hh = th[("C", "0")].height
canvas = Image.new("RGB", (W*4, (hh+28)*2+30), (28, 28, 30))
dr = ImageDraw.Draw(canvas); f = ImageFont.truetype(fp, 19) if fp else None
for j, (_e, _s, lab) in enumerate(EVS):
    dr.text((j*W+8, 5), lab, fill=(240, 240, 240), font=f)
for i, (tag, lab) in enumerate(ROWS):
    for j, (ev, _s, _l) in enumerate(EVS):
        canvas.paste(th[(tag, ev)], (j*W, 30 + i*(hh+28) + 24))
    dr.text((8, 30 + i*(hh+28) + 1), lab, fill=(240, 240, 240), font=f)
canvas.save(os.path.join(OUT, "fig_ev_grid.jpg"), quality=90)

st = json.load(open(os.path.join(D, "ev_sweep4.json"), encoding="utf-8"))
xs = [lab for _e, _s, lab in EVS]
fig, axes = plt.subplots(1, 2, figsize=(11.5, 4), facecolor="#1C1C1E")
for ax, key, title in zip(axes, ["mean", "gt3"], ["ΔE00 均值", "ΔE00 > 3 的像素占比 %"]):
    for ci, (cmp, name) in enumerate([("C_D", "矩阵 C→D"), ("C_K", "矩阵 C→KOM_Z9")]):
        vals = [st[e][cmp][key] for e, _s, _l in EVS]
        ax.plot(xs, vals, "o-", lw=2, color=["#8E8E93", "#3BA7C4"][ci], label=name)
        for i, v in enumerate(vals):
            ax.annotate(f"{v:g}", (i, v), textcoords="offset points", xytext=(0, 8),
                        ha="center", color="#F2F2F7", fontsize=9)
    ax.set_title(title, color="#F2F2F7")
    ax.set_facecolor("#2C2C2E"); ax.tick_params(colors="#F2F2F7")
    ax.spines[:].set_color("#3A3A3C"); ax.grid(color="#3A3A3C", lw=.6, alpha=.7)
leg = axes[1].legend(facecolor="#2C2C2E", edgecolor="#3A3A3C")
for t in leg.get_texts(): t.set_color("#F2F2F7")
fig.tight_layout(); fig.savefig(os.path.join(OUT, "fig_ev_bars.png"), dpi=170, facecolor="#1C1C1E")
print("ok")
