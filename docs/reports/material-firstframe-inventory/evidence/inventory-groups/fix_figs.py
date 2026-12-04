# -*- coding: utf-8 -*-
"""修正标签的拼图 + 逐像素一致性检查"""
import os, json
import numpy as np
from PIL import Image, ImageDraw, ImageFont

D = r"E:\TEST-NikonZ\_probe_all"
OUT = os.path.join(D, "report_assets")
font_path = next((p for p in (r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\simhei.ttf") if os.path.exists(p)), None)

def load(tag):
    return np.asarray(Image.open(os.path.join(D, tag + ".png")).convert("RGB"))

def save(tags_labels, fn, cols=2, W=680):
    th = []
    for tag, _ in tags_labels:
        im = Image.open(os.path.join(D, tag + ".png")).convert("RGB")
        th.append(im.resize((W, int(im.height * W / im.width)), Image.LANCZOS))
    hh = th[0].height; rows = (len(th) + cols - 1) // cols
    canvas = Image.new("RGB", (W*cols, (hh+30)*rows), (28, 28, 30))
    dr = ImageDraw.Draw(canvas)
    fnt = ImageFont.truetype(font_path, 20) if font_path else None
    for i, im in enumerate(th):
        x, y = (i % cols)*W, (i//cols)*(hh+30)+30
        canvas.paste(im, (x, y))
        dr.text((x+8, y-26), tags_labels[i][1], fill=(240, 240, 240), font=fnt)
    canvas.save(os.path.join(OUT, fn), quality=90)

save([("cyx_native", "原生 R3D NE（矩阵 A，4032）"),
      ("cyx_nev", "N-RAW 原厂（矩阵 B，6048）"),
      ("cyx_A", "同 B，仅改后缀 .R3D（fourcc 仍 NRAW）"),
      ("cyx_B", "改回矩阵 A + fourcc NR3D（6048）")], "fig_cyx.jpg")
save([("z63_nev", "N-RAW 原厂（矩阵 B）"),
      ("z63_C", "改后缀 .R3D（fourcc NRAW，矩阵仍 B）"),
      ("z63_A", "矩阵 A（还原 R3D NE）"),
      ("z63_B", "矩阵 KOM_ZR")], "fig_z63.jpg")
save([("z8_sdr", "SDR 模式（NEV，直出）"),
      ("z8_nlog", "N-Log 模式（NEV，log 编码）")], "fig_z8.jpg")

pairs = [("cyx_nev", "cyx_A"), ("z63_nev", "z63_C")]
res = {}
for a, b in pairs:
    A = load(a).astype(np.int16); B = load(b).astype(np.int16)
    if A.shape != B.shape:
        res[f"{a}_vs_{b}"] = "shape mismatch"
        continue
    d = np.abs(A - B)
    res[f"{a}_vs_{b}"] = dict(maxdiff=int(d.max()), meandiff=round(float(d.mean()), 4),
                              identical=bool(d.max() == 0))
print(json.dumps(res, indent=1))
json.dump(res, open(os.path.join(OUT, "pixel_identity.json"), "w"), indent=1)
