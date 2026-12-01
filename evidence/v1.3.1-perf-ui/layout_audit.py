# -*- coding: utf-8 -*-
"""布局审计：把两套界面映射到桌面外，测量各尺寸下是否有控件被裁切。

用法：
  python evidence/v1.3.1-perf-ui/layout_audit.py > layout_audit.json
  python evidence/v1.3.1-perf-ui/layout_audit_summary.py layout_audit.json

安全：窗口放在 (-3000,-3000)，不进 mainloop，测完 destroy；不会抢焦点、不留常驻进程。
判据：文本/按钮类控件 winfo_width() < winfo_reqwidth()-2，且该控件不是已设 wraplength 的换行标签。
（Frame / Canvas 这类容器不参与判裁切：它们比请求窄只说明内部有滚动或压缩，
真正该看的是里面的文字与按钮有没有被切掉。）
"""
import json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, "..", ".."))
TOOLS = os.path.join(ROOT, "tools")
sys.path.insert(0, TOOLS)
os.environ["APPDATA"] = os.path.join(HERE, "_appdata_audit")

import tkinter as tk
import nev2r3d_gui as gui
import nev2r3d_simple as simple


def walk(w):
    yield w
    for c in w.winfo_children():
        yield from walk(c)


def audit(root, tag):
    root.update_idletasks()
    root.update()
    out = {"tag": tag, "geo": f"{root.winfo_width()}x{root.winfo_height()}",
           "req": f"{root.winfo_reqwidth()}x{root.winfo_reqheight()}",
           "clipped": [], "offscreen": []}
    sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
    for w in walk(root):
        try:
            if w.winfo_toplevel() is w or not w.winfo_ismapped():
                continue
            rq, wd = w.winfo_reqwidth(), w.winfo_width()
            try:
                txt = str(w.cget("text"))[:24]
            except Exception:
                txt = w.winfo_class()
            wrapped = False
            try:
                wrapped = int(w.cget("wraplength")) > 0
            except Exception:
                pass
            if txt and rq - wd > 2 and not wrapped and \
                    w.winfo_class() in ("Label", "TLabel", "Button", "TButton",
                                        "Checkbutton", "TCheckbutton",
                                        "Radiobutton", "TRadiobutton"):
                out["clipped"].append([w.winfo_class(), txt, rq, wd])
            x, y = w.winfo_rootx(), w.winfo_rooty()
            if x > 0 and (x + wd > sw + 2 or y + w.winfo_height() > sh + 2):
                out["offscreen"].append([w.winfo_class(), txt, x, y, wd, w.winfo_height()])
        except Exception:
            pass
    return out


def build_app(geo):
    r = gui.make_root()
    a = gui.App(r)
    r.geometry(geo + "-3000-3000")
    r.update_idletasks(); r.update()
    data = audit(r, f"full@{geo}")
    a.toggle_adv(); r.update_idletasks(); r.update()
    data2 = audit(r, f"full+adv@{geo}")
    r.destroy()
    return data, data2


def build_wizard(geo, page):
    r = gui.make_root()
    w = simple.Wizard(r)
    r.geometry(geo + "-3000-3000")
    r.update_idletasks()
    w._goto(page)
    r.update_idletasks(); r.update()
    data = audit(r, f"simple@p{page}@{geo}")
    pg = w.pages[page]
    data["page_req"] = f"{pg.winfo_reqwidth()}x{pg.winfo_reqheight()}"
    data["canvas_alloc"] = f"{w._canvas.winfo_width()}x{w._canvas.winfo_height()}"
    data["inner_req"] = f"{w.inner.winfo_reqwidth()}x{w.inner.winfo_reqheight()}"
    data["scrollbar_shown"] = bool(w._vsb.winfo_ismapped())
    r.destroy()
    return data


if __name__ == "__main__":
    res = []
    for geo in ("1280x800", "1120x680", "880x640", "760x560", "1366x700", "1024x600"):
        try:
            a, b = build_app(geo)
            res += [a, b]
        except Exception as e:
            res.append({"tag": f"full@{geo}", "error": f"{type(e).__name__}: {e}"})
        for page in (0, 1, 2, 3):
            try:
                res.append(build_wizard(geo, page))
            except Exception as e:
                res.append({"tag": f"simple@p{page}@{geo}", "error": f"{type(e).__name__}: {e}"})
    print(json.dumps(res, ensure_ascii=False, indent=1))
