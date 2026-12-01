# -*- coding: utf-8 -*-
"""对比 v1.3.0（旧）与 v1.3.1（新）的 apply_file 耗时。

用法：python bench_apply.py --src <样本> [--rounds 5]
同时量两组：sha 关闭（默认）与 sha 开启（完整读一遍产物）。
两版各起独立进程，避免模块缓存串味。
"""
import argparse, os, shutil, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, "..", ".."))
VER = os.path.basename(ROOT)
OLD = os.path.join(os.path.dirname(ROOT), "v1.3.0", "tools")
NEW = os.path.join(ROOT, "tools")


def run(tools, src, out, sha, rounds):
    p = subprocess.run([sys.executable, os.path.join(HERE, "bench_worker.py"),
                        tools, src, out, "1" if sha else "0", str(rounds)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    return (p.stdout or "").strip() or (p.stderr or "").strip()[-300:]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True)
    ap.add_argument("--rounds", type=int, default=5)
    a = ap.parse_args()
    if not os.path.isfile(a.src):
        print("样本不存在"); return 1
    print(f"样本 {a.src}  {os.path.getsize(a.src)/1048576:.1f} MB  rounds={a.rounds}")
    ok = True
    for sha in (False, True):
        print(f"\n--- sha_list={'开' if sha else '关'} ---")
        for name, tools in (("v1.3.0", OLD), ("v1.3.1", NEW)):
            if not os.path.isdir(tools):
                print(f"{name}: 缺少 {tools}"); ok = False; continue
            out = tempfile.mkdtemp(prefix=f"bench_{name}_")
            print(f"{name}: {run(tools, os.path.abspath(a.src), out, sha, a.rounds)}")
            shutil.rmtree(out, ignore_errors=True)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
