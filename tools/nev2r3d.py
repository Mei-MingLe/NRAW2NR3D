#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""nev2r3d.py — NEV(.NEV) -> R3D(.R3D) 容器头改写器（ZR C1.10 静态结论）

做什么
  - 解析 ISO BMFF 盒树：ftyp -> moov -> trak -> mdia -> minf -> stbl -> stsd。
  - 只改视频样本条目的 fourcc：NRAW(4E 52 41 57) -> NR3D(4E 52 33 44)，
    即条目内 +0x06/+0x07 两字节（41 57 -> 33 44）。
  - 默认把结果另存为同名 .R3D 副本；**绝不修改源文件**（源码只读打开）。
  - 改完做逐字节比对：除记录的那 2 B/条目外必须完全相同；再重解析确认条目已是 NR3D。

不改什么
  - ftyp 品牌：真实 .NEV 与 .R3D 同为 niko（major/minor/compatible 一致），不改。
  - 样本载荷：按用户裁定「N-RAW 与 R3D NE 编码器一致」，码流同源、可解码；本脚本只改容器头。
    C1.10 静态面：容器按上游样本尺寸原样写入，ARM 侧无 per-sample 1024 B 构造点（[A 负]）；
    样本内部结构静态不可判（[U]），不作为「头改不够」的理由；不引用 C1.11 原生运行文档。

安全
  - 默认 dry-run（只打印计划，不写文件）；写副本必须显式 --apply 且给 --out-dir。
  - 输出文件已存在默认跳过（--overwrite 才覆盖）；输出路径与输入相同则拒绝。
  - 失败即记录并跳过，不中断整批。

用法
  python tools/nev2r3d.py "D:\\path\\Nraw"                 # dry-run，列出将改的文件/偏移
  python tools/nev2r3d.py "D:\\path\\Nraw" -o D:\\out --apply
  python tools/nev2r3d.py "D:\\path\\Nraw" -o D:\\out --apply --recursive --report out.json
"""
import argparse
import hashlib
import json
import os
import shutil
import struct
import sys

CONTAINERS = {
    b"moov", b"trak", b"mdia", b"minf", b"stbl", b"udta", b"meta",
    b"dinf", b"edts", b"mvex", b"moof", b"traf",
}
FULLBOX_CHILDREN = {b"meta"}  # 4-byte version/flags before children
NRAW = b"NRAW"
NR3D = b"NR3D"
PATCH = b"\x33\x44"  # entry +0x06..+0x07: "AW" -> "3D"


def read_box(f, off, end):
    """Return (size, type, header_len) or None if not a valid box at off."""
    if off + 8 > end:
        return None
    f.seek(off)
    h = f.read(8)
    if len(h) < 8:
        return None
    size, typ = struct.unpack(">I4s", h)
    hdr = 8
    if size == 1:
        ext = f.read(8)
        if len(ext) < 8:
            return None
        size = struct.unpack(">Q", ext)[0]
        hdr = 16
    elif size == 0:
        size = end - off
    if size < hdr or off + size > end:
        return None
    return size, typ, hdr


def find_stsd_entries(f, file_size):
    """Walk the box tree; return [(entry_off, fourcc), ...] for all stsd entries."""
    out = []

    def walk(off, end, depth):
        if depth > 8:
            return
        while off + 8 <= end:
            r = read_box(f, off, end)
            if r is None:
                return
            size, typ, hdr = r
            if typ in CONTAINERS:
                inner = off + hdr + (4 if typ in FULLBOX_CHILDREN else 0)
                walk(inner, off + size, depth + 1)
            elif typ == b"stsd":
                f.seek(off + hdr + 4)  # skip version/flags
                raw = f.read(4)
                if len(raw) < 4:
                    off += size
                    continue
                cnt = struct.unpack(">I", raw)[0]
                eoff = off + hdr + 8
                stop = off + size
                for _ in range(cnt):
                    if eoff + 8 > stop:
                        break
                    f.seek(eoff)
                    eh = f.read(8)
                    if len(eh) < 8:
                        break
                    esize, etyp = struct.unpack(">I4s", eh)
                    if esize < 8 or eoff + esize > stop:
                        break
                    out.append((eoff, etyp))
                    eoff += esize
            off += size

    walk(0, file_size, 0)
    return out


def sha256_file(path, chunk=1 << 20):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def plan_file(path):
    """Return dict with candidates and patch offsets, or error."""
    size = os.path.getsize(path)
    with open(path, "rb") as f:
        entries = find_stsd_entries(f, size)
    nraw = [(off, fourcc) for off, fourcc in entries if fourcc == NRAW]
    nr3d = [(off, fourcc) for off, fourcc in entries if fourcc == NR3D]
    patches = []
    for off, _ in nraw:
        patches.append((off + 6, 0x41, 0x33))  # 'A' -> '3'
        patches.append((off + 7, 0x57, 0x44))  # 'W' -> 'D'
    return {
        "path": os.path.abspath(path),
        "bytes": size,
        "entries": [{"off": o, "fourcc": fc.decode("latin1")} for o, fc in entries],
        "nraw_entries": len(nraw),
        "nr3d_entries": len(nr3d),
        "patches": [{"off": o, "from": fr, "to": to} for o, fr, to in patches],
    }


def verify_copy(src, dst, planned_patches):
    """Byte-compare src/dst; assert diff == planned patches; re-parse dst."""
    expected = {(o, to) for o, _fr, to in planned_patches}
    got = set()
    with open(src, "rb") as a, open(dst, "rb") as b:
        off = 0
        while True:
            ba = a.read(1 << 20)
            bb = b.read(1 << 20)
            if not ba and not bb:
                break
            if len(ba) != len(bb):
                return False, "length mismatch"
            for i, (x, y) in enumerate(zip(ba, bb)):
                if x != y:
                    got.add((off + i, y))
            off += len(ba)
    if got != expected:
        return False, f"diff mismatch: got={sorted(got)} expected={sorted(expected)}"
    with open(dst, "rb") as f:
        entries = find_stsd_entries(f, os.path.getsize(dst))
    fourccs = [fc for _o, fc in entries]
    if not any(fc == NR3D for fc in fourccs):
        return False, "re-parse: no NR3D entry"
    if any(fc == NRAW for fc in fourccs):
        return False, "re-parse: NRAW still present"
    return True, "ok"


def collect_inputs(paths, recursive):
    files = []
    for p in paths:
        if os.path.isdir(p):
            if recursive:
                for root, _dirs, names in os.walk(p):
                    for n in names:
                        if n.lower().endswith(".nev"):
                            files.append(os.path.join(root, n))
            else:
                for n in os.listdir(p):
                    fp = os.path.join(p, n)
                    if os.path.isfile(fp) and n.lower().endswith(".nev"):
                        files.append(fp)
        elif os.path.isfile(p):
            files.append(p)
        else:
            print(f"[warn] not found: {p}")
    # stable order
    return sorted(set(os.path.abspath(x) for x in files))


def main(argv=None):
    ap = argparse.ArgumentParser(description="NEV -> R3D container-header rewriter (NRAW -> NR3D, 2 bytes)")
    ap.add_argument("inputs", nargs="+", help="NEV file(s) or directory(ies)")
    ap.add_argument("-o", "--out-dir", help="output directory (required with --apply)")
    ap.add_argument("--apply", action="store_true", help="actually write copies (default: dry-run)")
    ap.add_argument("--recursive", action="store_true", help="recurse into input directories")
    ap.add_argument("--overwrite", action="store_true", help="overwrite existing output files")
    ap.add_argument("--report", help="write a JSON report to this path")
    args = ap.parse_args(argv)

    if args.apply and not args.out_dir:
        ap.error("--apply requires -o/--out-dir")
    out_dir = os.path.abspath(args.out_dir) if args.out_dir else None
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)

    files = collect_inputs(args.inputs, args.recursive)
    if not files:
        print("no input files")
        return 1

    report = {"mode": "apply" if args.apply else "dry-run", "files": [], "summary": {}}
    ok = skipped = failed = 0
    for src in files:
        rec = {"src": src, "status": None}
        try:
            plan = plan_file(src)
            rec.update(plan)
            if plan["nraw_entries"] == 0:
                if plan["nr3d_entries"] > 0:
                    rec["status"] = "already-r3d"
                else:
                    rec["status"] = "no-nraw-entry"
                skipped += 1
                print(f"[skip] {src}: {rec['status']}")
                report["files"].append(rec)
                continue
            patches = [(p["off"], p["from"], p["to"]) for p in plan["patches"]]
            stem = os.path.splitext(os.path.basename(src))[0]
            dst = os.path.join(out_dir, stem + ".R3D") if out_dir else None
            rec["dst"] = dst
            print(f"[plan] {src}")
            print(f"       bytes={plan['bytes']} entries={plan['entries']}")
            print(f"       NRAW entries={plan['nraw_entries']} patches={len(patches)}")
            for p in plan["patches"]:
                print(f"       off=0x{p['off']:X}  {p['from']:02X}->{p['to']:02X}")
            if not args.apply:
                rec["status"] = "planned"
                ok += 1
                report["files"].append(rec)
                continue
            if dst is None:
                raise RuntimeError("no out-dir")
            if os.path.abspath(dst) == os.path.abspath(src):
                raise RuntimeError("refusing in-place write")
            if os.path.exists(dst) and not args.overwrite:
                rec["status"] = "exists"
                skipped += 1
                print(f"[skip] exists: {dst}")
                report["files"].append(rec)
                continue
            shutil.copyfile(src, dst)
            with open(dst, "r+b") as f:
                for off, _fr, to in patches:
                    f.seek(off)
                    f.write(bytes([to]))
            vok, vmsg = verify_copy(src, dst, patches)
            rec["verify"] = {"ok": vok, "msg": vmsg}
            rec["sha256_src"] = sha256_file(src)
            rec["sha256_dst"] = sha256_file(dst)
            if not vok:
                rec["status"] = "verify-failed"
                failed += 1
                print(f"[FAIL] verify: {vmsg}")
            else:
                rec["status"] = "converted"
                ok += 1
                print(f"[ok] {dst}")
                print(f"     sha256 src={rec['sha256_src']}")
                print(f"     sha256 dst={rec['sha256_dst']}")
                print(f"     verify: only planned bytes differ; re-parse NR3D OK")
        except Exception as e:  # noqa: BLE001
            rec["status"] = "error"
            rec["error"] = str(e)
            failed += 1
            print(f"[err] {src}: {e}")
        report["files"].append(rec)

    report["summary"] = {"ok": ok, "skipped": skipped, "failed": failed, "total": len(files)}
    if args.report:
        with open(args.report, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=1)
        print(f"report: {args.report}")
    print(f"SUMMARY: mode={report['mode']} ok={ok} skipped={skipped} failed={failed} total={len(files)}")
    return 0 if failed == 0 else 2


if __name__ == "__main__":
    sys.exit(main())
