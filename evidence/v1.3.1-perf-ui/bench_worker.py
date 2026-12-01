# -*- coding: utf-8 -*-
"""单次 apply_file 计时（给 bench_apply 用，单独进程避免两版模块互相污染）。

用法：python bench_worker.py <tools目录> <样本> <输出目录> <sha 0|1> <轮数>
"""
import os, sys, time

tools, src, out, sha, rounds = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4] == "1", int(sys.argv[5])
sys.path.insert(0, tools)
import nev2r3d_gui as g
import nev2r3d_matrix as base

body = base.ser_mat(base.C_MAT).hex()
os.makedirs(out, exist_ok=True)
times = []
for i in range(rounds):
    o = g.Opts(); o.ext = ".R3D"; o.matrix_mode = "custom"; o.matrix_body = body
    o.rename = f"bench_{i}"; o.overwrite = True; o.sha_list = sha
    t0 = time.perf_counter()
    g.apply_file(src, out, o)
    times.append(time.perf_counter() - t0)
print(f"min={min(times):.3f}s median={sorted(times)[len(times)//2]:.3f}s "
      f"all={','.join(f'{x:.3f}' for x in times)}")
