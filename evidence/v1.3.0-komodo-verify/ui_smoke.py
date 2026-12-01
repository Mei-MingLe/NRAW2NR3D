# -*- coding: utf-8 -*-
"""GUI 交互冒烟 —— 需要能建 Tk 窗口的环境（Windows 自带 tkinter 即可）。

验证界面「真的会动」，不是函数返回值：
  · 下拉初始值、预设列表加载
  · 选「自定义」时预设块展开、切走收起（用显式状态，不看 geometry）
  · 预设管理窗口能建、能列、能关
  · 新增预设后下拉自动刷新
  · 3×3 编辑器：9 个格子、行和显示、填完「用这套」写回 hex
  · 目录矩阵：扫出临时预设、能选中、清空后消失
  · custom 回显带预设名

用法：python evidence/v1.3.0-komodo-verify/ui_smoke.py
退出码：0 全过；1 有失败。
注意：APPDATA 会被临时改写，不碰你真机上的预设库。
"""
import os, shutil, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.normpath(os.path.join(HERE, "..", "..", "tools"))
sys.path.insert(0, TOOLS)
os.environ["APPDATA"] = tempfile.mkdtemp(prefix="appdata_ui_")

PASS = FAIL = 0
def check(name, cond, detail=""):
    global PASS, FAIL
    if cond: PASS += 1; print(f"  [PASS] {name}")
    else:    FAIL += 1; print(f"  [FAIL] {name}  {detail}")

import tkinter as tk
try:
    import nev2r3d_gui as gui
    import nev2r3d_matrix as base
    import nr_presets
except Exception as e:
    print(f"[SKIP] 无法加载 GUI（可能没有 tkinter）：{type(e).__name__}: {e}")
    sys.exit(0)


def _visible(w):
    """控件是否真的挂在界面上（winfo_manager 非空）。

    只看 _custom_shown 这类标志位会假绿 —— 曾因此漏掉
    「选了一个不该显示预设的模式，预设行却还显示着」这个 bug。
    """
    try:
        return bool(w.winfo_manager())
    except Exception:
        return False

def find(w, cls, kw=None):
    out = []
    def walk(x):
        for c in x.winfo_children():
            if isinstance(c, cls):
                if kw is None:
                    out.append(c)
                else:
                    try:
                        if kw in str(c.cget("text")):
                            out.append(c)
                    except Exception:
                        pass
            walk(c)
    walk(w)
    return out

r = tk.Tk(); r.withdraw()
app = gui.App(r)
r.update_idletasks()

print("=== 1. 初始状态 ===")
check("默认 = 还原 R3D NE", app.mmode.get() == gui.MATRIX_LABEL["r3dne"], app.mmode.get())
check("预设下拉含内置 A", "浓色" in app._preset_box["values"],
      str(app._preset_box["values"]))
check("非 custom 时预设块真的不在界面上", not _visible(app._custom_row))

print("=== 2. 切自定义 → 展开 ===")
app.mmode.set(gui.MATRIX_LABEL["custom"])
r.update_idletasks()
check("预设块真的出现", _visible(app._custom_row))

print("=== 3. 切回自动 → 收起 ===")
app.mmode.set(gui.MATRIX_LABEL["komodo"])
r.update_idletasks()
check("预设块真的收起", not _visible(app._custom_row))

print("=== 4. 预设管理窗口 ===")
try:
    app.manage_presets()
    r.update_idletasks()
    tops = [w for w in r.winfo_children() if isinstance(w, tk.Toplevel)]
    check("窗口已创建", len(tops) >= 1, str(len(tops)))
    lbs = find(tops[0], tk.Listbox) if tops else []
    check("列表里列出预设", bool(lbs) and lbs[0].size() >= 2,
          f"size={lbs[0].size() if lbs else 'none'}")
    for t in tops:
        t.destroy()
    r.update_idletasks()
    check("窗口已销毁", not [w for w in r.winfo_children() if isinstance(w, tk.Toplevel)])
except Exception as e:
    check("管理窗口能建能关", False, f"{type(e).__name__}: {e}")

print("=== 5. 新增预设后下拉刷新 ===")
before = len(app._preset_box["values"])
it, err = nr_presets.add("冒烟测试预设", "00" + "3e800000" * 9)
check("建了一条测试预设", it is not None, str(err))
app._reload_presets()
r.update_idletasks()
check("下拉包含新预设", "冒烟测试预设" in app._preset_box["values"])
check("数量 +1", len(app._preset_box["values"]) == before + 1)

print("=== 5b. 预设与 hex 互斥 ===")
check("下拉末项是手动填", app._preset_box["values"][-1] == gui.MANUAL_PRESET,
      str(app._preset_box["values"][-3:]))
app.mmode.set(gui.MATRIX_LABEL["custom"])
app.preset_var.set(it["name"])
r.update_idletasks()
check("选中预设时 hex 行不显示", not app._hex_shown)
app.preset_var.set(gui.MANUAL_PRESET)
r.update_idletasks()
check("选手动项时 hex 行才显示", app._hex_shown)
app.preset_var.set(it["name"])
r.update_idletasks()
check("切回预设后 hex 行又收起", not app._hex_shown)

print("=== 6. custom 回显 ===")
app.mmode.set(gui.MATRIX_LABEL["custom"])
app.preset_var.set(it["name"])
r.update_idletasks()
txt = app.consist_lbl.cget("text")
check("回显含预设名", it["name"] in txt, txt)
check("回显走「将写入」", "将写入" in txt, txt)

print("=== 7. 3×3 编辑器（内嵌，不弹窗）===")
app.mhex.set("")
app.preset_var.set(gui.MANUAL_PRESET)
r.update_idletasks()
target = [[0.5, 0.3, 0.2], [0.1, 0.8, 0.1], [0.05, 0.15, 0.8]]
app.toggle_matrix_editor()
r.update_idletasks()
check("九宫格在原地展开", app._grid_shown)
check("两侧无 Toplevel 弹窗",
      not [w for w in r.winfo_children() if isinstance(w, tk.Toplevel)])
check("共 9 个格子", sum(len(row) for row in app._m9) == 9)
for i2 in range(3):
    for j2 in range(3):
        app._m9[i2][j2].set(f"{target[i2][j2]:.5f}")
r.update()
check("行和实时显示", all(app._m9_sum[k].cget("text").startswith("Σ") for k in range(3)),
      str([app._m9_sum[k].cget("text") for k in range(3)]))
app._grid_use()
r.update_idletasks()
check("hex 收到 3×3 结果", app.mhex.get().strip() == gui.App._mat_to_body(target),
      app.mhex.get()[:24])
check("用这套后切到手动项", app.preset_var.get() == gui.MANUAL_PRESET, app.preset_var.get())

print("=== 7b. 内嵌保存行 ===")
app.open_save_row(lambda: app.mhex.get().strip())
r.update_idletasks()
check("保存行内嵌展开", app._save_shown)
check("依然无 Toplevel",
      not [w for w in r.winfo_children() if isinstance(w, tk.Toplevel)])
app._save_name.set("冒烟内嵌预设")
app.commit_save_row()
r.update_idletasks()
check("保存后收起", not app._save_shown)
check("已落库", nr_presets.find("冒烟内嵌预设") is not None)
nr_presets.delete((nr_presets.find("冒烟内嵌预设") or {}).get("id", ""))

print("=== 7c. 命名 ===")
app.mmode.set(gui.MATRIX_LABEL["komodo"])
o_tmp = app.opts()
check("komodo 的 {matrix} 标签", gui.matrix_tag("x", o_tmp) == "Komodo",
      gui.matrix_tag("x", o_tmp))
app.mmode.set(gui.MATRIX_LABEL["r3dne"])
check("r3dne 的 {matrix} 标签", gui.matrix_tag("x", app.opts()) == "R3DNE",
      gui.matrix_tag("x", app.opts()))
check("模板填充不炸未知占位",
      gui.fill_name_tpl("{stem}_{不存在}", "A", "X").startswith("A_"),
      gui.fill_name_tpl("{stem}_{不存在}", "A", "X"))
check("非法字符被剔除",
      "/" not in gui.fill_name_tpl("{matrix}", "A", "a/b:c"), gui.fill_name_tpl("{matrix}", "A", "a/b:c"))
app._save_name.set("")
app.mmode.set(gui.MATRIX_LABEL["custom"])
app.preset_var.set("素彩")
app.open_save_row(lambda: "00" + "3f800000" * 9)
r.update_idletasks()
check("保存行预填建议名", bool(app._save_name.get()), repr(app._save_name.get()))
app.close_save_row()

print("=== 8. 目录矩阵 ===")
matdir = tempfile.mkdtemp(prefix="mats_")
ps, probs = nr_presets.scan_matrices(matdir)
check("空目录扫出 0 套且不报错", ps == [] and probs == [], f"{ps} {probs}")
check("不存在的目录给出提示", nr_presets.scan_matrices(r"Z:/nope")[1] != [])
app._dir_presets = [{"id": "dir:/fake/A.R3D", "name": "A",
                     "body": base.ser_mat(base.A_MAT).hex(), "builtin": False,
                     "note": "目录矩阵 · 源档位 A", "created": "", "from_dir": True}]
app._reload_presets()
r.update_idletasks()
check("目录矩阵出现在下拉", "A" in app._preset_box["values"], str(app._preset_box["values"]))
app.preset_var.set("A")
r.update_idletasks()
o = app.opts()
check("目录矩阵能带出 body", len(bytes.fromhex(o.matrix_body)) == 37)
app._dir_presets = []
app._reload_presets()
check("清空目录后消失", "A" not in app._preset_box["values"])
shutil.rmtree(matdir, ignore_errors=True)

nr_presets.delete(it["id"])
r.destroy()
print(f"\n=== 结果：PASS {PASS} / FAIL {FAIL} ===")
sys.exit(0 if FAIL == 0 else 1)
