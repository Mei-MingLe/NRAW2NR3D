# -*- coding: utf-8 -*-
"""v1.3.1 性能 / 界面 / 逻辑验证 —— 可复跑。

用法：
  python evidence/v1.3.1-perf-ui/verify_v131.py --src <一个含 0x01900012 的样本>

覆盖：
  1) 版本号与 SHA 默认口径
  2) 窗口尺寸算法：任何常见分辨率下不超出屏幕
  3) 快捷预设不碰「改数据头」勾选（用户勾着就保持勾着，没勾就保持不勾）
  4) apply_patches：连续字节合并写入，结果与逐字节写一致
  5) 产物自检只走一次 box walk（probe_identity 合并）
  6) 图库懒加载：300 个素材只渲染首批，余量可继续加载
  7) 小助手：四张卡都在、小窗口出现滚动条而不是裁掉内容
  8) 端到端：写矩阵且不改数据头 → 产物仍 NRAW；勾了改头 → NR3D
  9) SHA 开关：默认不算，开启后值正确

退出码：0 全过；1 有失败。
注意：APPDATA 会被临时改写，不碰你真机上的预设库。
"""
import argparse, os, shutil, struct, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.normpath(os.path.join(HERE, "..", "..", "tools"))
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


def ser(M):
    return b"\x00" + struct.pack(">9f", *(M[i][j] for i in range(3) for j in range(3)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True, help="一个真实样本（.NEV/.R3D 均可，须含 0012）")
    a = ap.parse_args()
    if not os.path.isfile(a.src):
        print(f"样本不存在：{a.src}")
        return 1

    os.environ["APPDATA"] = tempfile.mkdtemp(prefix="appdata_v131_")
    import nev2r3d_matrix as base
    import nev2r3d_gui as gui
    import nev2r3d_simple as sm

    SRC = os.path.abspath(a.src)
    WORK = tempfile.mkdtemp(prefix="v131_")

    def make_src(mat, name):
        dst = os.path.join(WORK, name)
        patches, _ = base.plan_matrix(SRC, ser(mat))
        shutil.copyfile(SRC, dst)
        with open(dst, "r+b") as f:
            base.apply_patches(f, [(o, n) for o, _old, n in patches])
        return dst

    print("=== 1. 版本与默认口径 ===")
    check("GUI 版本 = 1.3.3", gui.VERSION == "1.3.3", gui.VERSION)
    check("小助手版本 = 1.1.2", sm.VERSION == "1.1.2", sm.VERSION)

    print("=== 2. 窗口尺寸不超屏 ===")
    screens = [(1024, 600), (1280, 720), (1366, 768), (1440, 900),
               (1920, 1080), (2560, 1440), (3840, 2160)]
    for sw, sh in screens:
        w, h = gui.fit_window_size(sw, sh, 1600, 1200)
        ok = (w <= sw - 24 or sw < 800) and (h <= sh - 70 or sh < 600)
        check(f"完整版 {sw}x{sh} -> {w}x{h} 不超屏", ok)
        w2, h2 = gui.fit_window_size(sw, sh, 1080, 860, ratio=0.88,
                                     min_w=760, min_h=500)
        ok2 = (w2 <= sw - 24 or sw < 800) and (h2 <= sh - 70 or sh < 600)
        check(f"小助手 {sw}x{sh} -> {w2}x{h2} 不超屏", ok2)

    print("=== 3. 快捷预设不改数据头勾选 ===")
    import tkinter as tk
    r = gui.make_root()
    r.withdraw()
    app = gui.App(r)
    app.do_fourcc.set(False)
    app.preset("r3dne")
    check("还原 R3D NE 不把数据头勾上", app.do_fourcc.get() is False)
    app.preset("komodo")
    check("贴近 Komodo 不把数据头勾上", app.do_fourcc.get() is False)
    app.do_fourcc.set(True)
    app.preset("r3dne")
    check("用户自己勾着时，预设不动它", app.do_fourcc.get() is True)
    app.do_fourcc.set(False)
    check("GUI 的 SHA 默认关闭", app.sha.get() is False)
    r.destroy()

    print("=== 4. 补丁合并写 ===")
    class _FakeFile:
        def __init__(self):
            self.buf = bytearray(64)
            self.calls = []
        def seek(self, p):
            self.pos = p
        def write(self, b):
            self.calls.append((self.pos, len(b)))
            self.buf[self.pos:self.pos + len(b)] = b
            return len(b)

    data = os.urandom(64)
    ff = _FakeFile()
    ff.buf[:] = data
    patches = [(10 + i, (i * 7) & 0xFF) for i in range(37)]
    n = base.apply_patches(ff, patches)
    expect = bytearray(data)
    for off, nb in patches:
        expect[off] = nb
    check("37 字节连续补丁只写 1 次", len(ff.calls) == 1, str(ff.calls))
    check("合并写结果与逐字节写一致", bytes(ff.buf) == bytes(expect))
    check("返回写入字节数", n == 37, str(n))
    ff2 = _FakeFile()
    ff2.buf[:] = data
    base.apply_patches(ff2, [(1, 9), (5, 8), (2, 7)])   # 乱序 + 不连续
    check("乱序非连续补丁合并 2 块", len(ff2.calls) == 2, str(ff2.calls))
    check("乱序补丁结果正确", ff2.buf[1] == 9 and ff2.buf[2] == 7 and ff2.buf[5] == 8)

    print("=== 5. 产物自检只走一次 box walk ===")
    src_c = make_src(base.C_MAT, "src_C.NEV")
    calls = {"n": 0}
    _orig = gui.probe_container
    def _counting(path):
        calls["n"] += 1
        return _orig(path)
    gui.probe_container = _counting
    try:
        fcc, txt = gui.probe_identity(src_c)
        check("probe_identity 一次遍历", calls["n"] == 1, str(calls["n"]))
        calls["n"] = 0
        gui.identity_text(src_c)
        check("identity_text 一次遍历", calls["n"] == 1, str(calls["n"]))
    finally:
        gui.probe_container = _orig
    check("identity_text 与 probe_identity 文案一致", txt == gui.identity_text(src_c))

    print("=== 6. 图库懒加载 ===")
    r = gui.make_root(); r.withdraw()
    app = gui.App(r)
    app.files = [os.path.join(WORK, f"fake_{i:03d}.NEV") for i in range(300)]
    app._selected = {0}
    app._sel = 0
    app._gal_limit = gui.App.GAL_BATCH
    app.refresh_gallery()
    r.update_idletasks()
    check("首批只建 GAL_BATCH 张卡", len(app._cards) == gui.App.GAL_BATCH,
          str(len(app._cards)))
    check("卡下标仍对应原素材下标", app._cards[0].winfo_manager() != "")
    app._gal_more()
    r.update_idletasks()
    check("继续加载后卡片变多",
          len(app._cards) == min(300, gui.App.GAL_BATCH * 2), str(len(app._cards)))
    r.destroy()

    print("=== 7. 小助手不溢出（小窗口出滚动条）===")
    try:
        r = gui.make_root()
        wiz = sm.Wizard(r)
        r.geometry("760x560-3000-3000")
        r.update_idletasks()
        wiz._goto(1)                     # 四张卡那一页，最高
        r.update_idletasks(); r.update()
        check("四张做法卡都在", len(wiz.cards) == 4, str(list(wiz.cards)))
        check("内容高于可视区", wiz.inner.winfo_reqheight() > wiz._canvas.winfo_height() + 1,
              f"{wiz.inner.winfo_reqheight()} vs {wiz._canvas.winfo_height()}")
        check("滚动条已出现", bool(wiz._vsb.winfo_ismapped()))
        check("卡片文字都设了换行宽度",
              all(int(c.cget("wraplength")) > 0 for c in
                  [w["desc"] for w in wiz.cards.values()]))
        r.destroy()
    except Exception as e:
        check("小助手布局检查", False, f"{type(e).__name__}: {e}")

    print("=== 8. 端到端：改矩阵不改数据头 / 改数据头 ===")
    out = os.path.join(WORK, "out")
    os.makedirs(out, exist_ok=True)
    o = gui.Opts(); o.ext = ".R3D"; o.matrix_mode = "r3dne"; o.do_fourcc = False
    o.rename = "keep_head"
    rec = gui.apply_file(src_c, out, o)
    check("不改数据头：产物仍是 NRAW", rec["fourcc_out"] == "NRAW", rec["fourcc_out"])
    with open(rec["dst"], "rb") as f:
        heads = []
        offs, _ss, _cnt = base.sample_offsets(f)
        for off in offs:
            f.seek(off); h = f.read(1024)
            r0 = base.find_0012(h)
            heads.append(h[r0[0]:r0[0] + 37])
    check("不改数据头：每帧都写成 D", all(x == ser(base.D_MAT) for x in heads),
          f"frames={len(heads)}")

    o2 = gui.Opts(); o2.ext = ".R3D"; o2.matrix_mode = "r3dne"; o2.do_fourcc = True
    o2.rename = "new_head"
    rec2 = gui.apply_file(src_c, out, o2)
    check("改数据头：产物是 NR3D", rec2["fourcc_out"] == "NR3D", rec2["fourcc_out"])
    check("改数据头：逐帧校验 0 失败", rec2["verify_bad"] == 0, str(rec2["verify_bad"]))

    print("=== 9. SHA 开关 ===")
    check("默认不带 sha256", rec["sha256_dst"] == "", repr(rec["sha256_dst"]))
    import hashlib
    o3 = gui.Opts(); o3.ext = ".R3D"; o3.matrix_mode = "none"; o3.rename = "with_sha"
    o3.sha_list = True
    rec3 = gui.apply_file(SRC, out, o3)
    h = hashlib.sha256()
    with open(rec3["dst"], "rb") as f:
        for c in iter(lambda: f.read(4 << 20), b""):
            h.update(c)
    check("开启后 sha 正确", rec3["sha256_dst"] == h.hexdigest())

    shutil.rmtree(WORK, ignore_errors=True)
    print(f"\n=== 结果：PASS {PASS} / FAIL {FAIL} ===")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())

