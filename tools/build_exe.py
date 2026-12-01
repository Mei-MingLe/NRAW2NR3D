# -*- coding: utf-8 -*-
"""build_exe.py — 打包两个免安装 exe（小助手 / 完整版）

用法（在这台机器上，用带 PyInstaller 的解释器）：
    <pyinstaller 所在解释器> tools/build_exe.py

产物：
    dist/NEV转R3D小助手.exe    ← nev2r3d_simple.py，向导，--windowed
    dist/NEV转R3D完整版.exe    ← nev2r3d_gui.py，完整界面，--windowed

设计要点（都是踩过坑的）：
  · --windowed 下 sys.stdout 是 None，脚本里已加 _ensure_std_streams() 兜底；
  · 自检结果靠 NEV2R3D_SELFTEST_OUT 落盘验证，因为 exe 没有控制台；
  · matrices/ 目录由 nr_presets.app_root() 指向 **exe 旁边**，不是临时解压目录；
  · 预设存 %APPDATA%，跟 exe 位置无关，换目录也不会丢。
"""
import os, shutil, subprocess, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DIST = os.path.join(ROOT, "dist")
BUILD = os.path.join(ROOT, "build")

TARGETS = [
    dict(script="nev2r3d_simple.py", name="NEV转R3D小助手",
         desc="向导版，四步点点点"),
    dict(script="nev2r3d_gui.py", name="NEV转R3D完整版",
         desc="完整界面，可调矩阵/方向/字段"),
]


def _has_dnd():
    try:
        import tkinterdnd2  # noqa: F401
        return True
    except Exception:
        return False


def run(cmd, **kw):
    print("  $", " ".join(str(c) for c in cmd))
    return subprocess.run(cmd, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", **kw)


def build_one(t, extra=()):
    exe = os.path.join(DIST, t["name"] + ".exe")
    cmd = [sys.executable, "-m", "PyInstaller",
           "--onefile", "--windowed", "--noconfirm", "--clean",
           "--name", t["name"],
           "--paths", HERE,
           "--distpath", DIST, "--workpath", BUILD,
           "--specpath", BUILD,
           # tkinterdnd2 是可选依赖：装了才收集（拖拽要它的 tkdnd tcl 库）
           *(["--collect-all", "tkinterdnd2"] if _has_dnd() else []),
           "--exclude-module", "numpy",
           "--exclude-module", "matplotlib",
           "--exclude-module", "scipy",
           "--exclude-module", "pandas",
           "--exclude-module", "pytest",
           *extra,
           os.path.join(HERE, t["script"])]
    r = run(cmd, cwd=ROOT)
    if r.returncode != 0:
        print("  [FAIL] 打包失败")
        print((r.stderr or r.stdout)[-1500:])
        return None
    if not os.path.isfile(exe):
        print("  [FAIL] 没生成 exe")
        return None
    print(f"  [ok] {os.path.basename(exe)}  {os.path.getsize(exe)/1048576:.1f} MB")
    return exe


def smoke(exe, env_extra, out_key, timeout=180):
    """跑一次自检，靠落盘文件判断（exe 没有控制台）。

    注意：两个脚本的落盘变量名不一样 ——
      simple 用 NEV2R3D_SIMPLE_SELFTEST_OUT，gui 用 NEV2R3D_SELFTEST_OUT。
      早先传成同一个，导致小助手明明起来了却被判失败。
    """
    outp = os.path.join(tempfile.mkdtemp(prefix="exe_smoke_"), "r.txt")
    env = dict(os.environ)
    env.update(env_extra)
    env[out_key] = outp
    env.pop("NEV2R3D_SELFTEST_SRC", None)
    try:
        p = subprocess.run([exe], env=env, capture_output=True,
                           timeout=timeout)
    except subprocess.TimeoutExpired:
        return False, "超时"
    time.sleep(0.2)
    if os.path.isfile(outp):
        with open(outp, encoding="utf-8") as f:
            txt = f.read().strip()
        return True, txt
    return False, f"rc={p.returncode} 无落盘（stdout={p.stdout[:200]!r}）"


def main():
    if not os.path.isdir(DIST):
        os.makedirs(DIST)
    print(f"解释器：{sys.executable}")
    print(f"输出：{DIST}\n")

    built = []
    for t in TARGETS:
        print(f"=== 打包 {t['name']}（{t['desc']}）===")
        exe = build_one(t)
        if exe:
            built.append((t, exe))

    print("\n=== 冒烟：exe 能起得来吗 ===")
    ok_all = True
    for t, exe in built:
        is_simple = "simple" in t["script"]
        env_key = "NEV2R3D_SIMPLE_SELFTEST" if is_simple else "NEV2R3D_SELFTEST"
        out_key = ("NEV2R3D_SIMPLE_SELFTEST_OUT" if is_simple
                   else "NEV2R3D_SELFTEST_OUT")
        ok, detail = smoke(exe, {env_key: "1"}, out_key)
        print(f"  {t['name']}: {'[ok]' if ok else '[FAIL]'} {detail}")
        ok_all = ok_all and ok

    # 收拾中间产物
    shutil.rmtree(BUILD, ignore_errors=True)

    print(f"\n=== 结果：{len(built)}/{len(TARGETS)} 个 exe，冒烟{'全过' if ok_all else '有失败'} ===")
    return 0 if ok_all and len(built) == len(TARGETS) else 1


if __name__ == "__main__":
    sys.exit(main())
