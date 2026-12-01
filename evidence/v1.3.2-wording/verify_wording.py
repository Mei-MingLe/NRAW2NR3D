# -*- coding: utf-8 -*-
"""v1.3.2 文案验证：界面/文档把「每帧头」与「格式标识 fourcc」分清，且字节产物不变。

用法：
  python evidence/v1.3.2-wording/verify_wording.py --src <含 0x01900012 的样本>

覆盖：
  1) 完整版勾选框文案（不再叫「数据头」，写明 fourcc 与「不影响矩阵」）
  2) 状态栏预期产物行（R3D NE / N-RAW 格式 + fourcc）
  3) 小助手做法文案（四张卡不再出现「数据头」）
  4) 小助手实际格式显示「NR3D 格式（灰片）」
  5) 「字段说明」窗含层级说明（容器 stsd + 每帧 1024 B）
  6) 字节不动：v1.3.1 与 v1.3.2 对同一样本产出的文件 sha256 相同

退出码：0 全过；1 有失败。
"""
import argparse, hashlib, importlib.util, os, shutil, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, "..", ".."))
TOOLS = os.path.join(ROOT, "tools")
OLD_TOOLS = os.path.normpath(os.path.join(ROOT, "..", "v1.3.1", "tools"))
sys.path.insert(0, TOOLS)

PASS = FAIL = 0


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  [PASS] {name}")
    else:
        FAIL += 1
        print(f"  [FAIL] {name}  {detail}")


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(4 << 20), b""):
            h.update(b)
    return h.hexdigest()


def walk(w):
    yield w
    for c in w.winfo_children():
        yield from walk(c)


def texts(root):
    out = []
    for w in walk(root):
        try:
            out.append(str(w.cget("text")))
        except Exception:
            pass
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True)
    a = ap.parse_args()
    if not os.path.isfile(a.src):
        print("样本不存在")
        return 1
    os.environ["APPDATA"] = tempfile.mkdtemp(prefix="appdata_wording_")

    import tkinter as tk
    import nev2r3d_gui as gui
    import nev2r3d_simple as sm

    print("=== 1/2. 完整版文案 ===")
    r = gui.make_root(); r.withdraw()
    app = gui.App(r)
    app.files = [os.path.abspath(a.src)]
    app._selected = {0}; app._sel = 0
    r.update_idletasks()
    labels = [t for t in texts(r) if t]
    chk = [t for t in labels if t.startswith("改格式标识")]
    check("勾选框写「格式标识 fourcc」", bool(chk), str([t for t in labels if "NR3D" in t][:4]))
    check("勾选框写明不影响矩阵", bool(chk) and "不影响矩阵" in chk[0], chk[0] if chk else "")
    check("勾选框不再叫数据头", all("数据头" not in t for t in chk))
    app.do_fourcc.set(False); app._update_consistency(); r.update_idletasks()
    line1 = app.consist_lbl.cget("text")
    check("预期产物行写 fourcc", "fourcc=NRAW" in line1, line1.replace("\n", " ⏎ "))
    check("预期产物行不再叫数据头", "数据头" not in line1)

    print("=== 5. 字段说明层级 ===")
    app.show_fields(); r.update_idletasks()
    tops = [w for w in r.winfo_children() if isinstance(w, tk.Toplevel)]
    layer = " ".join(texts(tops[0])) if tops else ""
    check("说明窗含容器 stsd", "stsd" in layer)
    check("说明窗含每帧 1024 B", "每帧 1024 B" in layer)
    check("说明窗点明矩阵在帧头", "0x01900012" in layer and "矩阵" in layer)
    for t in tops:
        t.destroy()
    r.destroy()

    print("=== 3/4. 小助手文案 ===")
    check("MODE_TEXT 不再出现数据头",
          all("数据头" not in v for v in sm.MODE_TEXT.values()), str(sm.MODE_TEXT))
    check("MODE_TEXT 用「格式」",
          "格式" in sm.MODE_TEXT[sm.MODE_R3D], sm.MODE_TEXT[sm.MODE_R3D])
    r = gui.make_root(); r.withdraw()
    wiz = sm.Wizard(r); r.update_idletasks()
    card_titles = [wiz.cards[k]["title"].cget("text") for k in wiz.cards]
    check("四张卡标题不再出现数据头", all("数据头" not in t for t in card_titles), str(card_titles))
    check("第一张卡是「改成 NR3D 格式」", card_titles[0] == "改成 NR3D 格式", card_titles[0])
    check("实际格式显示为「NR3D 格式（灰片）」",
          sm.friendly_ident("R3D NE (.R3D) [NR3D]") == "NR3D 格式（灰片）",
          sm.friendly_ident("R3D NE (.R3D) [NR3D]"))
    r.destroy()

    print("=== 6. 字节产物与 v1.3.1 相同 ===")
    if not os.path.isdir(OLD_TOOLS):
        print(f"  [SKIP] 未找到 {OLD_TOOLS}；逐字节对照需要 v1.3.1 源码"
              "（见 Releases 历史包），本组跳过")
    else:
        work = tempfile.mkdtemp(prefix="wording_")
        spec = importlib.util.spec_from_file_location(
            "gui131", os.path.join(OLD_TOOLS, "nev2r3d_gui.py"))
        old = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(old)

        def run(mod, name):
            o = mod.Opts(); o.ext = ".R3D"; o.matrix_mode = "r3dne"
            o.do_fourcc = False; o.rename = name; o.overwrite = True
            rec = mod.apply_file(os.path.abspath(a.src), work, o)
            return sha256(rec["dst"]), rec["fourcc_out"]

        h_old, fc_old = run(old, "old131")
        h_new, fc_new = run(gui, "new132")
        check("v1.3.1 与 v1.3.2 产物 sha256 相同", h_old == h_new, f"{h_old[:12]} vs {h_new[:12]}")
        check("两边 fourcc 都保持 NRAW", fc_old == fc_new == "NRAW", f"{fc_old}/{fc_new}")
        shutil.rmtree(work, ignore_errors=True)

    print(f"\n=== 结果：PASS {PASS} / FAIL {FAIL} ===")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
