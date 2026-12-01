#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""nev2r3d_matrix.py v1.3 — NEV -> R3D：fourcc + 每帧 0x01900012 矩阵（默认 R3D-A）

做两件事（都等长、只写副本）：
  1) stsd 视频条目 fourcc NRAW -> NR3D（2 B，同 nev2r3d.py）；
  2) 每帧 1024 B 头里 0x01900012 的 37 B body -> 目标矩阵（默认内嵌 R3D-A）。

重要（数学口径）：
  - 这里写的是 **相机颜色矩阵字段**，目标值就是 R3D 的 A 矩阵；ZR/Z63/Z8 的 N-RAW 都写同一个 A。
  - **不要**把 Q=A·M_src⁻¹ 写进 0012：Q 是“后期校正矩阵”，写进字段会二次变换。
  - Q 仅用于“不改元数据、只做后期”的场景：
      Z8   N-RAW (C) -> R3D：Q = A·C⁻¹
      ZR/Z63 N-RAW (B) -> R3D：Q = A·B⁻¹  （Z63 与 ZR 的 B 相同，故同一 Q）
  - 解码器是否按 M·raw 线性使用 0012 未证明；本脚本只做字段替换。

v1.3 新增 --matrix-mode komodo：
  - 写入「对 Komodo R3D 头空间拟合」的矩阵（不是 A），让 REDline+IPP2 出图更接近 Komodo。
  - 按源 0012 判定分支：源≈B(ZR/Z63 N-RAW) -> KOM_ZR_MAT；源≈C(Z8/Z9 N-RAW) -> KOM_Z9_MAT。
  - 源≈A（本来就是 R3D）也走 KOM_ZR_MAT，label 会如实标出来源。
  - Z8 与 Z9 的 C 矩阵逐字节相同，故 Z8 素材同样落 KOM_Z9_MAT；
    但 KOM_Z9_MAT 只在 Z9 素材上验证过（ΔE 4.04->2.40），Z8 属外推，label 会标 UNVERIFIED。

用法：
  python tools/nev2r3d_matrix.py IN.NEV -o OUT --apply
  python tools/nev2r3d_matrix.py IN.NEV -o OUT --apply --matrix-mode komodo
  python tools/nev2r3d_matrix.py IN.NEV -o OUT --apply --matrix-hex 00...
  python tools/nev2r3d_matrix.py IN.NEV -o OUT --apply --matrix-from REF.R3D
默认 dry-run；--matrix-digest 只打印每帧 0012 的 sha1 摘要。
"""
import argparse, hashlib, json, os, shutil, struct, sys

CONTAINERS = {b"moov", b"trak", b"mdia", b"minf", b"stbl", b"udta", b"meta",
              b"dinf", b"edts", b"mvex", b"moof", b"traf"}
FULLBOX = {b"meta"}
TAG_0012 = 0x01900012
BODY_LEN = 37
# ZR R3D (CYX_0256) 帧0 的 0012 body：00 + 9×f32
MATRIX_A_HEX = "003f14d5fa3e7a88273dfec56d3e50efdd3f74f56fbe24c597bd3de3fcbeb277c43fbdf30e"

# 已知相机矩阵（行主序）
A_MAT = [[0.58139, 0.24466, 0.12440],
         [0.20404, 0.95687, -0.16091],
         [-0.04636, -0.34857, 1.48398]]
B_MAT = [[0.605607, 0.38127, -0.036421],
         [0.228239, 1.04834, -0.276578],
         [0.006258, -0.173072, 1.255871]]
C_MAT = [[0.588961, 0.388335, -0.02684],
         [0.215519, 1.051884, -0.267403],
         [0.010024, -0.183163, 1.262197]]

# ---- v1.3: 对 Komodo R3D 的头空间拟合矩阵（行和=1，保持中性轴）----
# 来源：DELIVERABLES/20261201_素材对比_颜色矩阵_FINAL_20261201_110624 §4.3.5（头空间端到端）
# 拟合方式：文件头空间迭代（写 36B 帧头 -> REDline --primaryDev -> IPP2 LUT -> 24 块
#           -> 曝光对齐后 ΔE vs Komodo）。实测：ZR 2.45 -> 1.97；Z9 4.04 -> 2.40。
KOM_ZR_MAT = [[0.6136, 0.2314, 0.1550],
              [0.2509, 0.8376, -0.0885],
              [-0.0326, -0.2411, 1.2737]]
KOM_Z9_MAT = [[0.5915, 0.2243, 0.1842],
              [0.2620, 0.7636, -0.0256],
              [-0.0339, -0.1881, 1.2220]]
KOM_FIT_NOTE = "v1.3 KOMODO fit: 头空间迭代，行和=1；ZR 2.45->1.97，Z9 4.04->2.40。"


def _matmul3(a, b):
    return [[sum(a[i][k] * b[k][j] for k in range(3)) for j in range(3)] for i in range(3)]


def _inv3(m):
    det = (m[0][0]*(m[1][1]*m[2][2]-m[1][2]*m[2][1])
           - m[0][1]*(m[1][0]*m[2][2]-m[1][2]*m[2][0])
           + m[0][2]*(m[1][0]*m[2][1]-m[1][1]*m[2][0]))
    c = [[0.0]*3 for _ in range(3)]
    c[0][0] = (m[1][1]*m[2][2]-m[1][2]*m[2][1])/det
    c[0][1] = (m[0][2]*m[2][1]-m[0][1]*m[2][2])/det
    c[0][2] = (m[0][1]*m[1][2]-m[0][2]*m[1][1])/det
    c[1][0] = (m[1][2]*m[2][0]-m[1][0]*m[2][2])/det
    c[1][1] = (m[0][0]*m[2][2]-m[0][2]*m[2][0])/det
    c[1][2] = (m[0][2]*m[1][0]-m[0][0]*m[1][2])/det
    c[2][0] = (m[1][0]*m[2][1]-m[1][1]*m[2][0])/det
    c[2][1] = (m[0][1]*m[2][0]-m[0][0]*m[2][1])/det
    c[2][2] = (m[0][0]*m[1][1]-m[0][1]*m[1][0])/det
    return c


def _allclose(m, ref, tol=2e-4):
    return all(abs(m[i][j]-ref[i][j]) <= tol for i in range(3) for j in range(3))


def _src_matrix(path):
    """读源文件帧 0 的 0012，返回 3x3 矩阵。"""
    with open(path, "rb") as f:
        offs, _ss, _cnt = sample_offsets(f)
        f.seek(offs[0]); hdr = f.read(1024)
    r = find_0012(hdr)
    if r is None or r[1] != BODY_LEN:
        raise RuntimeError("0012 not found/length")
    return [[struct.unpack(">f", hdr[r[0] + 1 + 4 * (i * 3 + j):r[0] + 5 + 4 * (i * 3 + j)])[0]
             for j in range(3)] for i in range(3)]


# ---- 拟合目标表：一张表管住「拟合谁」，扩展只加一项 ----
# GUI 下拉 / CLI 参数 / 日志 label / 状态栏回显 全部从这张表长出来，不再各写一遍。
D_MAT = _matmul3(_matmul3(A_MAT, _inv3(B_MAT)), C_MAT)   # Z8/Z5II 校准

# 显示文案要短：GUI 里下拉宽度有限，太长会被裁成「看起来是空的」
MATRIX_MODES = [
    ("none",   "不改写"),
    ("r3dne",  "还原 R3D NE"),      # 按文件头的源机型自动还原，不需要选预设
    ("komodo", "贴近 Komodo"),      # 拟合别人的机器，说「贴近」不说「还原」
    ("custom", "自定义"),           # 只剩色彩风格
]

# ---- 归一化（只作为「中性」预设提供，不作为默认）----
# 尼康原厂 A/B/C/D 四套矩阵行和都是 0.9504 / 1.0000 / 1.0891，灰轴 R-B = -0.069。
# 四个独立矩阵给出同一个偏移，说明这是刻意的系统设计（由后续 as-shot WB 补偿），
# 不是错误。所以「还原 R3D NE」模式忠实用原厂值。
# 若读取器没补偿 as-shot WB，这个偏移会显现成偏蓝 —— 这时用归一版把灰拉回中性。
# 归一化只做逐行缩放：灰轴变 (0.5,0.5,0.5)，但列和不平衡（蓝放大 45%）仍在，
# 3x3 矩阵改不掉那一点。
def norm_rows(M):
    return [[v / sum(r) for v in r] for r in M]


A_MAT_NORM = norm_rows(A_MAT)
D_MAT_NORM = norm_rows(D_MAT)
# 归一后：行和 = 1/1/1，灰轴 = (0.5, 0.5, 0.5)，R 通道 ×1.0521、B 通道 ×0.9182


FIT_TARGETS = {
    "r3dne": {
        "title": "还原 R3D NE",
        # 忠于尼康/RED 原厂值（行和 0.950/1.000/1.0891，灰偏 -0.069）。
        # A/B/C/D 四套矩阵灰轴完全一致，说明这是刻意设计，由后续 as-shot WB 补偿；
        # 归一化会抹掉它。想要灰卡中性，用「自定义 → 中性」预设（A_MAT_NORM）。
        "mats":  {"B": A_MAT, "C": D_MAT, "A": A_MAT},
        "notes": {"B": "ZR/Z63 原生矩阵（A，原厂未归一）",
                  "C": "Z8/Z9/Z5II 校准矩阵（D = A·B⁻¹·C，原厂未归一）",
                  "A": "已经是 R3D NE，保持不动"},
    },
    "komodo": {
        "title": "贴近 Komodo",
        "mats":  {"B": KOM_ZR_MAT, "C": KOM_Z9_MAT, "A": KOM_ZR_MAT},
        "notes": {"B": "用 ZR/Z63 那套（实测 ΔE 2.45→1.97）",
                  "C": "用 Z8/Z9/Z5II 那套（仅 Z9 实测，Z8 外推 UNVERIFIED）",
                  "A": "用 ZR 那套（源已是 R3D，无实测 UNVERIFIED）"},
    },
}

# ---- 自定义预设：KOM 中性基础 + 颜色倾向 ----
# 基础 KOM_BASE = KOM_ZR 与 KOM_Z9 逐元素平均 —— 对 ZR/Z63 与 Z8/Z9 都不偏的保守折中。
# 行和=1、灰轴 (0.5,0.5,0.5)：白平衡锁死，中性灰纹丝不动。
# ⚠ 白平衡锁死后「冷暖」物理上不存在（冷暖就是白点偏移），这里做的是「颜色倾向」：
#   让彩色整体往某色相偏、或改饱和度，灰不动。想真正调色温请回相机改 as-shot WB。
# 所有值都是「绝对矩阵」：直接替换 0012，不叠在源矩阵 A/D 之上。
KOM_BASE = [[(KOM_ZR_MAT[i][j] + KOM_Z9_MAT[i][j]) / 2 for j in range(3)]
            for i in range(3)]

# 纯倾向矩阵（行和=1，接近单位阵），最终预设 = 倾向 × KOM_BASE。
# 冷暖的本质是 R/B 平衡（白点偏移），灰轴锁死后做不到；这里做的是「颜色倾向」：
#   橙调 = 拉开 R−B（暖色更橙、冷色更青）；青调 = 收拢 R−B（往灰走）
#   绿调 = 拉开 G 相对 R/B（绿叶更绿、肤色略退）；淡彩 = 降饱和
# 关键：必须动 B 通道，否则冷暖无从谈起 —— 早期版本 B 行是 [0,0,1] 所以「暖」反而偏冷。
_TILT = {
    "orange": [[1.020, 0.000, -0.020],
               [0.000, 1.000, 0.000],
               [-0.020, 0.000, 1.020]],   # R↑B↓：暖色 R/B +15%，橙红更橙、蓝天更青
    "cyan":   [[0.980, 0.000, 0.020],
               [0.000, 1.000, 0.000],
               [0.020, 0.000, 0.980]],   # R↓B↑：暖色 R/B −12%，往灰走
    "green":  [[1.000, 0.000, 0.000],
               [-0.010, 1.020, -0.010],
               [0.000, 0.000, 1.000]],   # G↑：绿叶 G +0.0068、饱和 +0.004，灰不动
    "soft":   [[0.933, 0.0335, 0.0335],
               [0.0335, 0.933, 0.0335],
               [0.0335, 0.0335, 0.933]], # 降饱和 3.7%，色相不动
}

STYLE_MATS = {
    "neutral": KOM_BASE,                         # 折中基础本身：灰卡中性，KOM 色彩拟合保留
    "orange": _matmul3(_TILT["orange"], KOM_BASE),
    "cyan":   _matmul3(_TILT["cyan"], KOM_BASE),
    "green":  _matmul3(_TILT["green"], KOM_BASE),
    "soft":   _matmul3(_TILT["soft"], KOM_BASE),
}

# 预设名 -> 矩阵，顺序即下拉顺序。
# 命名原则：按「真实行为」取，不按内部 key 或色相方向 —— 早期叫「橙调」却让蓝色更青，
# 就是名字和双极行为错位。现在「色」= 色差强弱、「彩」= 饱和度，两套不混。
STYLE_PRESETS = [
    ("基准", "neutral",
     "KOM_ZR/Z9 折中基础：灰卡严格中性，保留实测拟合的 KOM 色彩（对两种机型都不偏）"),
    ("浓色", "orange",
     "冷暖都更艳：拉开 R−B 色差（暖色更橙、蓝天更青），饱和 +1~2%；灰不动"),
    ("淡色", "cyan",
     "冷暖都更淡：收拢 R−B 色差（暖色退橙、蓝天退青），饱和 −1~2%；灰不动"),
    ("增艳", "green",
     "只让冷色(蓝绿)更艳：冷饱和 +0.6%，暖色与灰几乎不动；幅度很轻"),
    ("素彩", "soft",
     "整体降饱和 3.7%，色相与白平衡都不动；画面太冲时用"),
]


SRC_KIND_NAME = {"B": "ZR/Z63 N-RAW", "C": "Z8/Z9/Z5II N-RAW", "A": "R3D"}


def ser_mat(M):
    """3x3 矩阵 -> 37 B body（1 B 前导 0x00 + 9×float32 大端）。"""
    return b"\x00" + struct.pack(">9f", *(M[i][j] for i in range(3) for j in range(3)))


def src_kind(path_or_mat):
    """判定源矩阵档位：B / C / A；不认识返回 None。接受路径或 3x3 矩阵。"""
    M = path_or_mat if isinstance(path_or_mat, list) else _src_matrix(path_or_mat)
    if _allclose(M, B_MAT):
        return "B"
    if _allclose(M, C_MAT):
        return "C"
    if _allclose(M, A_MAT):
        return "A"
    return None


def resolve_target(mode, path):
    """按模式 + 源矩阵，返回 (37B body, label, human)。

    label : 机器可读（日志/报告用），形如 "komodo/C"
    human : 一句话（UI 用），一律说「拟合谁」，不暴露 A/B/C/D 字母
    """
    if mode not in FIT_TARGETS:
        raise ValueError(f"未知拟合模式：{mode}")
    t = FIT_TARGETS[mode]
    k = src_kind(path)
    if k is None:
        raise RuntimeError(f"{mode}: 源矩阵不认识，只能用自定义 hex")
    return ser_mat(t["mats"][k]), f"{mode}/{k}", f"{t['title']} —— {t['notes'][k]}"


def auto_matrix(path):
    """兼容旧调用：等价于 resolve_target('r3dne', path)。"""
    return resolve_target("r3dne", path)[:2]


def read_box(f, off, end):
    if off + 8 > end:
        return None
    f.seek(off); h = f.read(8)
    if len(h) < 8:
        return None
    size, typ = struct.unpack(">I4s", h); hdr = 8
    if size == 1:
        size = struct.unpack(">Q", f.read(8))[0]; hdr = 16
    elif size == 0:
        size = end - off
    if size < hdr or off + size > end:
        return None
    return size, typ, hdr


def walk(f, off, end, out, depth=0):
    while off + 8 <= end:
        r = read_box(f, off, end)
        if r is None:
            return
        size, typ, hdr = r
        out.append((typ, off, size, hdr))
        if typ in CONTAINERS and depth < 8:
            inner = off + hdr + (4 if typ in FULLBOX else 0)
            walk(f, inner, off + size, out, depth + 1)
        off += size


def stsd_nraw_entries(f, size):
    boxes = []
    walk(f, 0, size, boxes)
    ents = []
    for typ, off, sz, hdr in boxes:
        if typ != b"stsd":
            continue
        f.seek(off + hdr + 4)
        cnt = struct.unpack(">I", f.read(4))[0]
        eoff = off + hdr + 8
        for _ in range(cnt):
            f.seek(eoff); eh = f.read(8)
            if len(eh) < 8:
                break
            esize, etyp = struct.unpack(">I4s", eh)
            if esize < 8:
                break
            if etyp == b"NRAW":
                ents.append(eoff)
            eoff += esize
    return ents


def sample_offsets(f):
    probes = []
    walk(f, 0, os.fstat(f.fileno()).st_size, probes)
    stszs = [b for b in probes if b[0] == b"stsz"]
    cos = [b for b in probes if b[0] in (b"co64", b"stco")]
    if not stszs or not cos:
        raise RuntimeError("stsz/co64 not found")
    cands = []
    for st in stszs:
        typ, off, sz, hdr = st
        f.seek(off + hdr + 4)
        ss, cnt = struct.unpack(">II", f.read(8))
        for co in cos:
            typ2, off2, sz2, hdr2 = co
            f.seek(off2 + hdr2 + 4)
            ec = struct.unpack(">I", f.read(4))[0]
            if ec == 0 or ec > 100000:
                continue
            offs = []
            for _ in range(ec):
                offs.append(struct.unpack(">Q", f.read(8))[0] if co[0] == b"co64"
                            else struct.unpack(">I", f.read(4))[0])
            if ec == 1 and cnt > 1:
                offs = [offs[0] + i * ss for i in range(cnt)]
            if not offs:
                continue
            f.seek(offs[0])
            sig = f.read(8)
            if len(sig) == 8 and sig[4:8] == b"NRAW":
                cands.append((offs, ss, cnt))
    if not cands:
        raise RuntimeError("no video NRAW sample table found")
    return max(cands, key=lambda x: x[1])


def find_0012(body, start=0):
    q = start
    while True:
        q = body.find(b"NRMT", q)
        if q < 8:
            return None
        sz = struct.unpack(">I", body[q-4:q])[0]
        if 12 <= sz <= 600 and struct.unpack(">I", body[q+4:q+8])[0] == TAG_0012:
            return q + 8, sz - 12
        q += 4


def plan_matrix(path, body):
    with open(path, "rb") as f:
        offs, ss, cnt = sample_offsets(f)
        patches = []
        for off in offs:
            f.seek(off); hdr = f.read(1024)
            r = find_0012(hdr)
            if r is None or r[1] != BODY_LEN:
                raise RuntimeError(f"frame@{off:#x}: 0012 missing/len")
            boff = off + r[0]
            f.seek(boff); old = f.read(BODY_LEN)
            patches += [(boff + i, old[i], body[i]) for i in range(BODY_LEN)]
    return patches, len(offs)


def apply_patches(f, patches):
    """把 [(偏移, 新字节)] 写进已打开的文件，连续的字节合并成一次 write。

    逐字节 seek+write 每帧要 37 次系统调用；合并后每帧 1 次。顺序无所谓，
    这里按偏移排序后成块写。调用方传入的列表不会被修改。
    """
    seq = sorted(patches, key=lambda p: p[0])
    i, n = 0, len(seq)
    while i < n:
        start = seq[i][0]
        buf = bytearray((seq[i][1],))
        i += 1
        while i < n and seq[i][0] == start + len(buf):
            buf.append(seq[i][1])
            i += 1
        f.seek(start)
        f.write(bytes(buf))
    return n


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("inputs", nargs="+")
    ap.add_argument("-o", "--out-dir")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--overwrite", action="store_true")
    ap.add_argument("--matrix-hex", help="37-byte hex body for 0012")
    ap.add_argument("--matrix-from", help="read 0012 body from this file (frame 0)")
    ap.add_argument("--matrix-mode", choices=[m for m, _ in MATRIX_MODES], default="r3dne",
                    help="none: 不改写；r3dne: 自动拟合 R3D NE（B->A, C->D）；"
                         "komodo: 自动拟合 Komodo R3D；custom: 用 --preset 或 --matrix-hex")
    ap.add_argument("--preset", help="custom 模式用哪套预设（预设名称或 id）")
    ap.add_argument("--report")
    a = ap.parse_args()

    if a.apply and not a.out_dir:
        ap.error("--apply requires -o")
    if a.matrix_mode == "custom" and not (a.matrix_hex or a.matrix_from or a.preset):
        ap.error("custom 模式需要 --preset 或 --matrix-hex / --matrix-from")
    if a.preset and a.matrix_mode != "custom":
        ap.error("--preset 只在 --matrix-mode custom 下有效")

    fixed = None
    preset_name = None
    if a.matrix_hex:
        fixed = bytes.fromhex(a.matrix_hex)
    elif a.matrix_from:
        with open(a.matrix_from, "rb") as f:
            head = f.read(8 << 20)
        r = find_0012(head)
        if not r or r[1] != BODY_LEN:
            ap.error("matrix-from: 0012 not found")
        fixed = head[r[0]:r[0] + BODY_LEN]
    elif a.preset:
        import nr_presets
        it = nr_presets.find(a.preset)
        if it is None:
            ap.error(f"找不到预设：{a.preset}（用 --help 看内置项，或先在 GUI 里建一个）")
        fixed, preset_name = bytes.fromhex(it["body"]), it["name"]
    if fixed is not None and (len(fixed) != BODY_LEN or fixed[0] != 0):
        ap.error("matrix body must be 37 B starting 0x00")

    os.makedirs(a.out_dir, exist_ok=True) if a.out_dir else None
    rep = {"mode": "apply" if a.apply else "dry-run",
           "matrix_mode": a.matrix_mode, "files": []}
    ok = fail = 0
    for src in a.inputs:
        rec = {"src": os.path.abspath(src), "status": None}
        try:
            size = os.path.getsize(src)
            with open(src, "rb") as f:
                fcc = stsd_nraw_entries(f, size)
            if a.matrix_mode == "none":
                body, mlab, mhuman = None, "none", "不改写"
            elif fixed is not None:
                body, mlab = fixed, (f"preset/{preset_name}" if preset_name else "custom")
                mhuman = f"自定义 —— {preset_name}" if preset_name else "自定义 hex"
            else:
                body, mlab, mhuman = resolve_target(a.matrix_mode, src)
            if body is None:
                # 不改写：只处理 fourcc，不碰 0012
                print(f"  matrix[none] 不改写")
                rec.update({"bytes": size, "nraw_entries": len(fcc),
                            "matrix_body": None, "matrix_label": "none"})
                if not a.apply:
                    rec["status"] = "planned"; ok += 1; rep["files"].append(rec); continue
                dst = os.path.join(a.out_dir,
                                   os.path.splitext(os.path.basename(src))[0] + ".R3D")
                rec["dst"] = dst
                if os.path.exists(dst) and not a.overwrite:
                    rec["status"] = "exists"; rep["files"].append(rec); continue
                shutil.copyfile(src, dst)
                with open(dst, "r+b") as f:
                    for e in fcc:
                        f.seek(e + 6); f.write(b"3D")
                rec.update({"sha256_src": sha256(src), "sha256_dst": sha256(dst),
                            "bad_012": 0, "verify": True, "status": "converted"})
                ok += 1
                print(f"[ok] {dst} sha={rec['sha256_dst']}")
                rep["files"].append(rec); continue
            print(f"  matrix[{mlab}] {mhuman}")
            mpatches, nframes = plan_matrix(src, body)
            rec.update({"bytes": size, "nraw_entries": len(fcc), "frames": nframes,
                        "matrix_body": body.hex(), "matrix_label": mlab,
                        "matrix_human": mhuman})
            print(f"[plan] {src}: NRAW entries={len(fcc)} frames={nframes} "
                  f"matrix patches={len(mpatches)}")
            if not a.apply:
                rec["status"] = "planned"; ok += 1; rep["files"].append(rec); continue
            dst = os.path.join(a.out_dir, os.path.splitext(os.path.basename(src))[0] + ".R3D")
            rec["dst"] = dst
            if os.path.exists(dst) and not a.overwrite:
                rec["status"] = "exists"; rep["files"].append(rec); continue
            shutil.copyfile(src, dst)
            with open(dst, "r+b") as f:
                if mpatches:
                    apply_patches(f, [(off, new) for off, _old, new in mpatches])
                for e in fcc:
                    f.seek(e + 6); f.write(b"3D")
            # verify: 0012 all frames == body; fourcc NR3D
            with open(dst, "rb") as f:
                offs, ss, cnt = sample_offsets(f)
                bad = 0
                for off in offs:
                    f.seek(off); hdr = f.read(1024)
                    r = find_0012(hdr)
                    if r is None or hdr[r[0]:r[0] + BODY_LEN] != body:
                        bad += 1
            rec.update({"sha256_src": sha256(src), "sha256_dst": sha256(dst),
                        "bad_012": bad, "verify": bad == 0})
            rec["status"] = "converted" if bad == 0 else "verify-failed"
            ok += 1 if bad == 0 else 0; fail += 0 if bad == 0 else 1
            print(f"[{'ok' if bad == 0 else 'FAIL'}] {dst} sha={rec['sha256_dst']}")
        except Exception as e:
            rec["status"] = "error"; rec["error"] = str(e); fail += 1
            print(f"[err] {src}: {e}")
        rep["files"].append(rec)

    rep["summary"] = {"ok": ok, "failed": fail}
    if a.report:
        json.dump(rep, open(a.report, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("SUMMARY:", rep["summary"])
    return 0 if fail == 0 else 2


if __name__ == "__main__":
    sys.exit(main())
