# -*- coding: utf-8 -*-
"""v1.3.0 颜色矩阵口径验证 —— 可复跑（在包内直接执行）。

用法：
  python evidence/v1.3.0-komodo-verify/verify_komodo.py --src <样本.NEV>

覆盖：
  1) 模式表只有四项，不再有 auto/a/d；GUI 复用同一张表
  2) FIT_TARGETS 覆盖 B/C/A 三档，D = A·B⁻¹·C 自洽，KOM_* 行和=1
  3) 2 模式 × 3 源矩阵全对照（写入字节 + label + 文案）
  4) 预设库 CRUD：内置只读、重名/非法 body/空名被拒、改名、删除
  5) 预设导入导出：全量导出、删后导入回来、内置跳过
  6) CLI 拒绝旧参数（auto/a/d）、custom 缺参数、非 custom 传 --preset
  7) CLI 正跑四模式，custom+预设写出的就是该预设的矩阵
  8) GUI 自检 + 状态栏回显文案回读
  9) GUI 端到端 komodo 转换，逐帧比对

退出码：0 全过；1 有失败。
注意：会把 APPDATA 临时指向临时目录，不碰你真机上的预设库。
"""
import argparse, os, shutil, struct, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.normpath(os.path.join(HERE, "..", "..", "tools"))
sys.path.insert(0, TOOLS)

PASS = FAIL = 0
def check(name, cond, detail=""):
    global PASS, FAIL
    if cond: PASS += 1; print(f"  [PASS] {name}")
    else:    FAIL += 1; print(f"  [FAIL] {name}  {detail}")

def ser(M):
    return b"\x00" + struct.pack(">9f", *(M[i][j] for i in range(3) for j in range(3)))

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True, help="一个真实 .NEV 样本（C 源或 B 源均可）")
    a = ap.parse_args()
    if not os.path.isfile(a.src):
        print(f"样本不存在：{a.src}"); return 1

    os.environ["APPDATA"] = tempfile.mkdtemp(prefix="appdata_")
    import nev2r3d_matrix as base
    import nr_presets
    import nev2r3d_gui as gui

    SRC = os.path.abspath(a.src)
    WORK = tempfile.mkdtemp(prefix="v130_")

    def make_src(mat, name):
        dst = os.path.join(WORK, name)
        patches, _ = base.plan_matrix(SRC, ser(mat))
        shutil.copyfile(SRC, dst)
        with open(dst, "r+b") as f:
            for off, _o, new in patches:
                f.seek(off); f.write(bytes([new]))
        return dst

    print("=== 1. 模式表四项 ===")
    modes = [m for m, _ in base.MATRIX_MODES]
    check("模式 = none/r3dne/komodo/custom", modes == ["none", "r3dne", "komodo", "custom"], str(modes))
    check("GUI 复用同一张表", gui.MATRIX_MODES is base.MATRIX_MODES)
    for old in ("auto", "a", "d"):
        check(f"旧码 {old} 已不在表里", old not in modes)

    print("=== 2. 目标表自洽 ===")
    for m in ("r3dne", "komodo"):
        keys = set(base.FIT_TARGETS[m]["mats"])
        check(f"{m} 覆盖 B/C/A", keys == {"B", "C", "A"}, str(keys))
    check("r3dne: B->A(原厂)", base.FIT_TARGETS["r3dne"]["mats"]["B"] is base.A_MAT)
    check("r3dne: C->D(原厂)", base.FIT_TARGETS["r3dne"]["mats"]["C"] is base.D_MAT)
    check("A_NORM 行和=1", all(abs(sum(r) - 1) < 1e-9 for r in base.A_MAT_NORM))
    check("D_NORM 行和=1", all(abs(sum(r) - 1) < 1e-9 for r in base.D_MAT_NORM))
    check("komodo: B->KOM_ZR", base.FIT_TARGETS["komodo"]["mats"]["B"] is base.KOM_ZR_MAT)
    check("komodo: C->KOM_Z9", base.FIT_TARGETS["komodo"]["mats"]["C"] is base.KOM_Z9_MAT)
    check("D = A·B⁻¹·C 自洽",
          base.D_MAT == base._matmul3(base._matmul3(base.A_MAT, base._inv3(base.B_MAT)), base.C_MAT))
    for nm in ("KOM_ZR_MAT", "KOM_Z9_MAT"):
        rows = [sum(r) for r in getattr(base, nm)]
        check(f"{nm} 行和=1", all(abs(x - 1.0) < 1e-6 for x in rows), str(rows))

    print("=== 3. 2 模式 × 3 源矩阵全对照 ===")
    B_SRC = make_src(base.B_MAT, "src_B.NEV")
    A_SRC = make_src(base.A_MAT, "src_A.NEV")
    expect = {
        ("r3dne", "B"): base.A_MAT, ("r3dne", "C"): base.D_MAT, ("r3dne", "A"): base.A_MAT,
        ("komodo", "B"): base.KOM_ZR_MAT, ("komodo", "C"): base.KOM_Z9_MAT,
        ("komodo", "A"): base.KOM_ZR_MAT,
    }
    for (mode, kind), want in expect.items():
        src = {"B": B_SRC, "C": SRC, "A": A_SRC}[kind]
        body, lab, human = base.resolve_target(mode, src)
        check(f"{mode}/{kind} 写对矩阵", body == ser(want), f"label={lab}")
        check(f"{mode}/{kind} label 带档位", lab == f"{mode}/{kind}", lab)
        check(f"{mode}/{kind} 文案正确", base.FIT_TARGETS[mode]["title"] in human, human)

    print("=== 4. 预设库 CRUD ===")
    items, _w = nr_presets.all_presets()
    check("内置五条（无校准组）：基准+四倾向", len(items) == 5 and all(i["builtin"] for i in items), str(len(items)))
    check("基准预设写 KOM 折中基础", [i for i in items if i["name"] == "基准"][0]["body"] == ser(base.KOM_BASE).hex())
    check("KOM_BASE = ZR/Z9 逐元素平均",
          all(abs(base.KOM_BASE[i][j] - (base.KOM_ZR_MAT[i][j] + base.KOM_Z9_MAT[i][j]) / 2) < 1e-12
              for i in range(3) for j in range(3)))
    check("橙/青/绿/素彩 = 倾向 × KOM_BASE",
          all(base.STYLE_MATS[k] == base._matmul3(base._TILT[k], base.KOM_BASE)
              for k in ("orange", "cyan", "green", "soft")))
    check("浓色真偏暖：暖色 R/B 上升",
          (lambda v, M: (sum(M[0][j]*v[j] for j in range(3)) / sum(M[2][j]*v[j] for j in range(3))) > v[0]/v[2])
          ((.62,.40,.31), base._TILT["orange"]))
    check("淡色真偏冷：暖色 R/B 下降",
          (lambda v, M: (sum(M[0][j]*v[j] for j in range(3)) / sum(M[2][j]*v[j] for j in range(3))) < v[0]/v[2])
          ((.62,.40,.31), base._TILT["cyan"]))
    # 校准预设已移除；改验风格预设的 body 与 STYLE_MATS 对得上
    _w = [i for i in items if i["name"] == "素彩"]
    check("素彩 body = STYLE_MATS['soft']",
          bool(_w) and _w[0]["body"] == ser(base.STYLE_MATS["soft"]).hex())
    it, err = nr_presets.add("验证用暖调", ser(base.KOM_ZR_MAT).hex(), "备注")
    check("新增用户预设", it is not None, str(err))
    check("能从磁盘读回", any(i["name"] == "验证用暖调" for i in nr_presets.load_user()[0]))
    check("按名字找到", (nr_presets.find("验证用暖调") or {}).get("id") == it["id"])
    it2, err2 = nr_presets.add("验证用暖调", ser(base.A_MAT).hex())
    check("重名被拒", it2 is None and "同名" in (err2 or ""), str(err2))
    it3, err3 = nr_presets.add("坏数据", "ffff")
    check("非法 body 被拒", it3 is None and "37 B" in (err3 or ""), str(err3))
    it4, err4 = nr_presets.add("", ser(base.A_MAT).hex())
    check("空名被拒", it4 is None and "不能为空" in (err4 or ""), str(err4))
    _, err6 = nr_presets.update([i for i in items if i["builtin"]][0]["id"], name="想改内置")
    check("内置不可改", err6 is not None, str(err6))
    ok7, err7 = nr_presets.delete([i for i in items if i["builtin"]][0]["id"])
    check("内置不可删", not ok7, str(err7))

    print("=== 5. 预设导入导出 ===")
    exp = os.path.join(WORK, "p.json")
    n = nr_presets.export_to(exp)
    check("导出含内置+自建", os.path.isfile(exp) and n == 6, f"n={n}")
    nr_presets.delete(it["id"])
    r = nr_presets.import_from(exp)
    check("导入回来新增 1 条、内置跳过 5", r["added"] == 1 and r["skipped"] == 5, str(r))

    print("=== 6. CLI 拒绝旧参数 ===")
    def run(*args):
        return subprocess.run([sys.executable, os.path.join(TOOLS, "nev2r3d_matrix.py")] + list(args),
                              capture_output=True, text=True, encoding="utf-8", errors="replace")
    o = os.path.join(WORK, "o"); os.makedirs(o, exist_ok=True)
    for old in ("auto", "a", "d"):
        rr = run(SRC, "-o", o, "--matrix-mode", old)
        check(f"--matrix-mode {old} 被拒", rr.returncode != 0, f"rc={rr.returncode}")
    check("custom 缺参数被拒", run(SRC, "-o", o, "--matrix-mode", "custom").returncode != 0)
    check("非 custom 传 --preset 被拒",
          run(SRC, "-o", o, "--matrix-mode", "r3dne", "--preset", "素彩").returncode != 0)
    check("找不到预设被拒",
          run(SRC, "-o", o, "--matrix-mode", "custom", "--preset", "不存在").returncode != 0)

    print("=== 7. CLI 正跑四模式 ===")
    for mode in ("none", "r3dne", "komodo"):
        shutil.rmtree(o, ignore_errors=True); os.makedirs(o)
        rr = run(SRC, "-o", o, "--apply", "--matrix-mode", mode)
        check(f"--matrix-mode {mode} 退出码 0", rr.returncode == 0, (rr.stderr or "")[-300:])
    shutil.rmtree(o, ignore_errors=True); os.makedirs(o)
    rr = run(SRC, "-o", o, "--apply", "--matrix-mode", "custom", "--preset", "素彩")
    check("custom+预设 退出码 0", rr.returncode == 0, (rr.stderr or "")[-300:])
    dst = os.path.join(o, os.path.splitext(os.path.basename(SRC))[0] + ".R3D")
    if os.path.exists(dst):
        with open(dst, "rb") as f:
            offs, _ss, _cnt = base.sample_offsets(f)
            f.seek(offs[0]); hdr = f.read(1024)
            r0 = base.find_0012(hdr)
            got = hdr[r0[0]:r0[0] + base.BODY_LEN]
        check("custom 预设写的就是该预设的 body", got == ser(base.STYLE_MATS["soft"]))

    print("=== 8. GUI 自检 + 回显回读 ===")
    env = dict(os.environ); env["NEV2R3D_SELFTEST"] = "1"; env["NEV2R3D_SELFTEST_SRC"] = SRC
    rg = subprocess.run([sys.executable, os.path.join(TOOLS, "nev2r3d_gui.py")],
                        capture_output=True, text=True, encoding="utf-8",
                        errors="replace", env=env, timeout=180)
    out = rg.stdout or ""
    check("SELFTEST OK", "SELFTEST OK" in out, (out or rg.stderr)[-400:])
    for m in ("r3dne", "komodo", "none", "custom"):
        check(f"状态栏[{m}] 有回显", f"SELFTEST-LABEL[{m}]" in out)
    check("r3dne 回显说「还原 R3D NE」", "还原 R3D NE" in out)
    check("komodo 回显说「贴近 Komodo」", "贴近 Komodo" in out)

    print("=== 9. GUI 端到端 komodo ===")
    shutil.rmtree(o, ignore_errors=True); os.makedirs(o)
    rr2 = subprocess.run([sys.executable, os.path.join(TOOLS, "nev2r3d_gui.py"),
                          SRC, "-o", o, "--apply", "--matrix", "komodo"],
                         capture_output=True, text=True, encoding="utf-8", errors="replace")
    check("GUI CLI 退出码 0", rr2.returncode == 0, (rr2.stderr or rr2.stdout)[-300:])
    d2 = os.path.join(o, os.path.splitext(os.path.basename(SRC))[0] + ".R3D")
    if os.path.exists(d2):
        with open(d2, "rb") as f:
            offs, _ss, _cnt = base.sample_offsets(f)
            bad = 0
            for off in offs:
                f.seek(off); hdr = f.read(1024)
                r2 = base.find_0012(hdr)
                if r2 is None or hdr[r2[0]:r2[0] + base.BODY_LEN] != ser(base.KOM_Z9_MAT):
                    bad += 1
        check(f"全部 {len(offs)} 帧命中目标 body", bad == 0, f"bad={bad}")

    print("=== 8b. 大文件 SHA 分块读 ===")
    import hashlib as _hl
    _probe = os.path.join(WORK, "sha_probe.bin")
    with open(_probe, "wb") as _pf:
        _pf.write(os.urandom(3 << 20))          # 3MB，跨块边界
    _h_whole = _hl.sha256(open(_probe, "rb").read()).hexdigest()
    _h_chunk = _hl.sha256()
    with open(_probe, "rb") as _pf:
        for _c in iter(lambda: _pf.read(4 << 20), b""):
            _h_chunk.update(_c)
    check("分块 SHA == 全读 SHA（含跨块）", _h_whole == _h_chunk.hexdigest())

    # 真跑一次 apply_file：默认不算 SHA；开开关才算，且值正确
    import copy as _copy
    _o = gui.Opts(); _o.ext = ".R3D"; _o.matrix_mode = "none"; _o.rename = "sha_off"
    _r1 = gui.apply_file(SRC, WORK, _o)
    check("默认不生成 SHA（跳过全文件读）", _r1.get("sha256_dst") == "", repr(_r1.get("sha256_dst")))
    _o2 = _copy.copy(_o); _o2.sha_list = True; _o2.rename = "sha_on"
    _r2 = gui.apply_file(SRC, WORK, _o2)
    _expect = _hl.sha256(open(_r2["dst"], "rb").read()).hexdigest()
    check("开启后 SHA 正确", _r2.get("sha256_dst") == _expect, _r2.get("sha256_dst", "")[:16])

    print("=== 9. 小助手第四张卡（自定义预设）===")
    try:
        import tkinter as tk
        import nev2r3d_simple as sm
        _r = tk.Tk(); _r.withdraw()
        _w = sm.Wizard(_r)
        _r.update_idletasks()
        check("小助手有四张卡", len(_w.cards) == 4, str(list(_w.cards)))
        check("第四卡是自定义预设", sm.MODE_PRESET in _w.cards)
        check("预设下拉列出全部内置", set(_w._preset_box["values"]) >=
              {i["name"] for i in nr_presets.all_presets()[0]}, str(_w._preset_box["values"]))
        check("默认未选自定义时下拉禁用", str(_w._preset_box["state"]) == "disabled")
        _w._set_mode(sm.MODE_PRESET); _r.update_idletasks()
        check("选自定义卡后下拉可用", str(_w._preset_box["state"]) == "readonly")
        _r.destroy()
    except Exception as _e:
        check("小助手第四张卡检查", False, str(_e))

    shutil.rmtree(WORK, ignore_errors=True)
    print(f"\n=== 结果：PASS {PASS} / FAIL {FAIL} ===")
    return 0 if FAIL == 0 else 1

if __name__ == "__main__":
    sys.exit(main())
