#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""nev2r3d_variants.py — 生成 NEV→R3D 头改写测试变体（只写副本；默认 dry-run）

用途：为第三方 reader（如 DaVinci Resolve）差分测试准备变体。每个变体都从同一份 .NEV 复制，
在容器头层做不同改动；**不改源文件**。

变体（文件名/后缀随变体标注，统一 .R3D）：
  A_ext_only   只改名 .NEV -> .R3D（字节完全不变）        [测 reader 是否只看后缀]
  B_fourcc     fourcc NRAW -> NR3D（2 B）                 [基线]
  C_0x24       B + NCTG 0x24 = 1（从 2）                  [格式候选]
  D_0x26       B + NCTG 0x26 = 4（从 2）                  [tone 候选]
  E_tone       B + NCTG 0x2000023 = 模板 R3D 的 108 B tone 串 [tone 串，单列]
  F_combo      B + 0x24 + 0x26 + tone                     [组合]
  G_add0x27    F + 插入 0x27 = 3（NCTG 重建，free 吸收）    [R3D 独有 tag]
  H_add0x27_0x35  G + 插入 0x35 = 8×0                     [全集]

前提：模板 R3D 用于 v3+ 的 tone 串/私有 tag 值；可用 --template 指定。
写入：默认 dry-run；--apply 才写副本到 -o 目录。绝不改输入文件。

校验：fourcc 已 NR3D；同长变体逐字节 diff 必须等于计划字节；插入变体校验文件长度不变、
mdat 区逐字节不变、tag 已插入、盒树可解析。
"""
import argparse
import hashlib
import json
import os
import struct
import sys

NRAW = b"NRAW"
NR3D = b"NR3D"
VARIANT_NAMES = ["A_ext_only", "B_fourcc", "C_0x24", "D_0x26", "E_tone", "F_combo", "G_add0x27", "H_add0x27_0x35"]

# 真 R3D（ZR 1.00, RWG/Log3G10）的 NCTG 0x2000023 tone 串（type 7, 108 B）。
# 无模板 R3D 时用这份内嵌值，保证测试包可脱离 1.9 GB 样片独立运行。
TONE_RWGLOG3G10 = bytes.fromhex("30333131303331305257474c4f4733473130000000000000000000005257474c4f4733473130000000000000000000008003000000ff01ff0aff04ff04ff04ff04ff04ff04ff04ffffff04ff04ff040000000000000000000000ff01ff01ff01ff01ff010000000000000000")


def box_at(b, off):
    if off + 8 > len(b):
        return None
    size = int.from_bytes(b[off:off + 4], "big")
    typ = b[off + 4:off + 8]
    hdr = 8
    if size == 1:
        size = int.from_bytes(b[off + 8:off + 16], "big")
        hdr = 16
    elif size == 0:
        size = len(b) - off
    if size < hdr or off + size > len(b):
        return None
    return size, typ, hdr


def children(b, off, end):
    out = []
    o = off
    while o + 8 <= end:
        r = box_at(b, o)
        if r is None or o + r[0] > end:
            break
        out.append((o, r[0], r[1], r[2]))
        o += r[0]
    return out


def top_boxes(b):
    return children(b, 0, len(b))


def find_path(b, names):
    """Walk box tree by name path; return (off, size, hdr, typ) of the last box."""
    cur = [(0, len(b))]
    for idx, name in enumerate(names):
        found = []
        for start, end in cur:
            for co, cs, ct, ch in children(b, start, end):
                if ct == name:
                    found.append((co, cs, ch, ct))
        if not found:
            return None
        if idx == len(names) - 1:
            return found[0]
        cur = [(co + ch + (4 if ct == b"meta" else 0), co + cs) for co, cs, ch, ct in found]
    return None


def nctg_records(blob):
    """Return list of dicts {off, tag, typ, cnt, val_off, val_len}."""
    recs = []
    i = 0
    sizes = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 6: 1, 7: 1, 8: 2, 9: 4, 10: 8, 11: 4, 12: 8}
    while i + 8 <= len(blob):
        tag, typ, cnt = struct.unpack(">IHH", blob[i:i + 8])
        z = sizes.get(typ)
        if z is None:
            break
        n = cnt * z
        if n > len(blob) - i - 8:
            break
        recs.append(dict(off=i, tag=tag, typ=typ, cnt=cnt, val_off=i + 8, val_len=n))
        i += 8 + n
    return recs, i


def tag_values(blob):
    recs, _ = nctg_records(blob)
    out = {}
    for r in recs:
        out[r["tag"]] = (r["typ"], r["cnt"], blob[r["val_off"]:r["val_off"] + r["val_len"]])
    return out


def locate(b):
    """Return dict of absolute offsets for entry/NCTG/NCDT/udta/moov/free/mdat."""
    moov = find_path(b, [b"moov"])
    udta = find_path(b, [b"moov", b"udta"])
    ncdt = find_path(b, [b"moov", b"udta", b"NCDT"])
    nctg = find_path(b, [b"moov", b"udta", b"NCDT", b"NCTG"])
    free = None
    mdat = None
    for o, s, t, h in top_boxes(b):
        if t == b"free":
            free = (o, s, h)
        if t == b"mdat":
            mdat = (o, s, h)
    # video entry: first stsd child whose fourcc is NRAW/NR3D
    entry = None
    stsd = find_path(b, [b"moov", b"trak", b"mdia", b"minf", b"stbl", b"stsd"])
    if stsd:
        o, size, hdr, _ = stsd
        cnt = int.from_bytes(b[o + hdr + 4:o + hdr + 8], "big")
        eo = o + hdr + 8
        for _ in range(cnt):
            if eo + 8 > o + size:
                break
            es = int.from_bytes(b[eo:eo + 4], "big")
            et = b[eo + 4:eo + 8]
            if et in (NRAW, NR3D):
                entry = (eo, es, et)
            eo += es
    return dict(moov=moov, udta=udta, ncdt=ncdt, nctg=nctg, free=free, mdat=mdat, entry=entry)


def make_variant_bytes(src, variant, template_vals):
    """Return (new_bytes, expected_same_len_patches, inserted_tags) for one variant."""
    b = bytearray(src)
    loc = locate(bytes(b))
    assert loc["entry"], "no video sample entry"
    eo, es, et = loc["entry"]
    if et != NRAW:
        raise SystemExit("input fourcc is not NRAW")
    patches = []
    if variant >= 1:
        # fourcc NRAW -> NR3D (entry +0x06/+0x07)
        b[eo + 6] = 0x33
        b[eo + 7] = 0x44
        patches = [(eo + 6, 0x41, 0x33), (eo + 7, 0x57, 0x44)]
    nctg_off, nctg_size, nctg_hdr, _ = loc["nctg"]
    blob = bytes(b[nctg_off + nctg_hdr:nctg_off + nctg_size])
    recs, _ = nctg_records(blob)
    tag2rec = {r["tag"]: r for r in recs}

    def patch_tag(tag, newval, label):
        r = tag2rec.get(tag)
        if r is None:
            raise SystemExit(f"{label}: source has no tag 0x{tag:X}")
        if len(newval) != r["val_len"]:
            raise SystemExit(f"{label}: value length mismatch ({len(newval)} vs {r['val_len']})")
        abs_off = nctg_off + nctg_hdr + r["val_off"]
        b[abs_off:abs_off + len(newval)] = newval
        patches.extend([(abs_off + i, None, newval[i]) for i in range(len(newval))])

    if variant in (2, 5, 6, 7):
        patch_tag(0x24, (1).to_bytes(2, "big"), "0x24")
    if variant in (3, 5, 6, 7):
        patch_tag(0x26, (4).to_bytes(2, "big"), "0x26")
    if variant in (4, 5, 6, 7):
        tv = template_vals.get(0x2000023)
        if not tv:
            raise SystemExit("template missing 0x2000023")
        patch_tag(0x2000023, tv[2], "0x2000023")

    inserted = []
    if variant in (6, 7):
        # re-read NCTG after same-length patches so rebuild keeps them
        blob = bytes(b[nctg_off + nctg_hdr:nctg_off + nctg_size])
        # insert 0x27 after 0x26, 0x35 after 0x34 (rebuild NCTG and ancestors, free absorbs)
        insert_27 = bytes.fromhex("00000027000300010003")
        insert_35 = bytes.fromhex("00000035000100080000000000000000")
        recs, used = nctg_records(blob)
        def end_of(tag):
            r = tag2rec[tag]
            return r["off"] + 8 + r["val_len"]
        newblob = bytearray(blob)
        if 0x27 not in tag2rec:
            pos = end_of(0x26)
            newblob[pos:pos] = insert_27
            inserted.append(0x27)
        if variant == 7 and 0x35 not in tag2rec:
            # recompute position after earlier insert
            r34 = tag2rec[0x34]
            pos = r34["off"] + 8 + r34["val_len"]
            if 0x27 in inserted:
                pos += len(insert_27)
            newblob[pos:pos] = insert_35
            inserted.append(0x35)
        delta = len(newblob) - len(blob)
        # rebuild NCTG -> NCDT -> udta -> moov, shrink free by delta
        def rebuild_chain(old_nctg, new_blob):
            new_nctg = (len(new_blob) + 8).to_bytes(4, "big") + b"NCTG" + bytes(new_blob)
            return new_nctg
        new_nctg = rebuild_chain(blob, newblob)
        # NCDT children replace
        nc_off, nc_size, nc_hdr, _ = loc["ncdt"]
        kids = children(bytes(b), nc_off + nc_hdr, nc_off + nc_size)
        parts = []
        for ko, ks, kt, kh in kids:
            if kt == b"NCTG":
                parts.append(new_nctg)
            else:
                parts.append(bytes(b[ko:ko + ks]))
        body = b"".join(parts)
        new_ncdt = (len(body) + 8).to_bytes(4, "big") + b"NCDT" + body
        # udta children
        u_off, u_size, u_hdr, _ = loc["udta"]
        kids = children(bytes(b), u_off + u_hdr, u_off + u_size)
        parts = []
        for ko, ks, kt, kh in kids:
            parts.append(new_ncdt if kt == b"NCDT" else bytes(b[ko:ko + ks]))
        body = b"".join(parts)
        new_udta = (len(body) + 8).to_bytes(4, "big") + b"udta" + body
        # moov children
        m_off, m_size, m_hdr, _ = loc["moov"]
        kids = children(bytes(b), m_off + m_hdr, m_off + m_size)
        parts = []
        for ko, ks, kt, kh in kids:
            parts.append(new_udta if kt == b"udta" else bytes(b[ko:ko + ks]))
        body = b"".join(parts)
        new_moov = (len(body) + 8).to_bytes(4, "big") + b"moov" + body
        # free
        f_off, f_size, f_hdr = loc["free"]
        new_free_size = f_size - delta
        if new_free_size < 8:
            raise SystemExit("free box too small to absorb insertion")
        new_free = new_free_size.to_bytes(4, "big") + b"free" + b"\x00" * (new_free_size - 8)
        mdat_off = loc["mdat"][0]
        head = bytes(b[:m_off]) + new_moov + new_free
        if len(head) != mdat_off:
            raise SystemExit(f"layout mismatch: head={len(head)} mdat_off={mdat_off}")
        b = bytearray(head + bytes(b[mdat_off:]))
        return bytes(b), patches, inserted

    return bytes(b), patches, inserted


def verify(src, dst, variant, patches, inserted, template_vals):
    errs = []
    sb = open(src, "rb").read()
    db = open(dst, "rb").read()
    loc = locate(db)
    want = NRAW if variant == 0 else NR3D
    if not loc["entry"] or loc["entry"][2] != want:
        errs.append(f"fourcc not {want.decode()}")
    if len(sb) != len(db):
        errs.append("length changed")
    if inserted:
        # mdat identical, mdat offset unchanged
        m0 = locate(sb)["mdat"][0]
        m1 = loc["mdat"][0]
        if m0 != m1:
            errs.append(f"mdat offset changed {m0}->{m1}")
        if hashlib.sha256(sb[m0:]).hexdigest() != hashlib.sha256(db[m1:]).hexdigest():
            errs.append("mdat content changed")
        nctg_off, nctg_size, nctg_hdr, _ = loc["nctg"]
        vals = tag_values(db[nctg_off + nctg_hdr:nctg_off + nctg_size])
        for t in inserted:
            if t not in vals:
                errs.append(f"inserted tag 0x{t:X} missing")
    else:
        diffs = [(i, sb[i], db[i]) for i in range(len(sb)) if sb[i] != db[i]]
        expected = [(off, new) for off, _old, new in patches if sb[off] != new]
        if len(diffs) != len(expected):
            errs.append(f"diff count {len(diffs)} != expected {len(expected)}")
        else:
            exp = {(i, v) for i, v in expected}
            got = {(i, v) for i, _a, v in diffs}
            if exp != got:
                errs.append("diff set mismatch")
    nctg_off, nctg_size, nctg_hdr, _ = loc["nctg"]
    vals = tag_values(db[nctg_off + nctg_hdr:nctg_off + nctg_size])
    if variant in (2, 5, 6, 7) and vals.get(0x24, (None, None, None))[2] != (1).to_bytes(2, "big"):
        errs.append("0x24 != 1")
    if variant in (3, 5, 6, 7) and vals.get(0x26, (None, None, None))[2] != (4).to_bytes(2, "big"):
        errs.append("0x26 != 4")
    if variant in (4, 5, 6, 7) and vals.get(0x2000023, (None, None, b""))[2] != template_vals[0x2000023][2]:
        errs.append("0x2000023 != template")
    return errs


def default_template():
    here = os.path.dirname(os.path.abspath(__file__))
    cands = [
        os.path.join(here, "ZR_RED_Color_Science_Sunflower", "ZR_RED_Color_Science_Sunflower.R3D"),
        os.path.join(here, "..", "Nraw", "ZR_RED_Color_Science_Sunflower", "ZR_RED_Color_Science_Sunflower.R3D"),
        os.path.join(os.getcwd(), "Nraw", "ZR_RED_Color_Science_Sunflower", "ZR_RED_Color_Science_Sunflower.R3D"),
        os.path.join(os.getcwd(), "ZR_RED_Color_Science_Sunflower", "ZR_RED_Color_Science_Sunflower.R3D"),
    ]
    for c in cands:
        if os.path.exists(c):
            return os.path.normpath(c)
    return cands[0]


def main(argv=None):
    ap = argparse.ArgumentParser(description="Generate NEV->R3D header variants for reader testing")
    ap.add_argument("input", help=".NEV file")
    ap.add_argument("-o", "--out-dir", required=True)
    ap.add_argument("--template", default=None,
                    help="real R3D used to copy tone string / tag values (default: auto-locate near this script)")
    ap.add_argument("--apply", action="store_true", help="write variants (default: dry-run)")
    ap.add_argument("--variants", default="0,1,2,3,4,5,6,7", help="comma list of variant ids")
    args = ap.parse_args(argv)

    tvals = None
    template = args.template or default_template()
    have_template = os.path.exists(template)
    if have_template:
        tb = open(template, "rb").read()
        tl = locate(tb)
        nctg_off, nctg_size, nctg_hdr, _ = tl["nctg"]
        tvals = tag_values(tb[nctg_off + nctg_hdr:nctg_off + nctg_size])
    if tvals is None or 0x2000023 not in tvals:
        tvals = dict(tvals or {})
        tvals[0x2000023] = (7, len(TONE_RWGLOG3G10), TONE_RWGLOG3G10)
    wanted = [int(x) for x in args.variants.split(",")]
    src = os.path.abspath(args.input)
    out_dir = os.path.abspath(args.out_dir)
    if args.apply:
        os.makedirs(out_dir, exist_ok=True)
    print(f"input: {src} ({os.path.getsize(src)} B)")
    print(f"template: {template if have_template else '(none; embedded RWG/Log3G10 tone string)'} (ok)")
    report = {"input": src, "variants": []}
    for v in wanted:
        name = VARIANT_NAMES[v]
        try:
            nb, patches, inserted = make_variant_bytes(open(src, "rb").read(), v, tvals)
        except Exception as e:  # noqa: BLE001
            print(f"[FAIL] {name}: {e}")
            report["variants"].append({"variant": name, "error": str(e)})
            continue
        dst = os.path.join(out_dir, os.path.splitext(os.path.basename(src))[0] + f"_{name}.R3D")
        print(f"[plan] {name}: patches={len(patches)} inserted={inserted} -> {dst}")
        if not args.apply:
            report["variants"].append({"variant": name, "planned": True, "patches": len(patches)})
            continue
        with open(dst, "wb") as f:
            f.write(nb)
        errs = verify(src, dst, v, patches, inserted, tvals)
        rec = {"variant": name, "dst": dst, "bytes": len(nb), "sha256": hashlib.sha256(nb).hexdigest(),
               "inserted": inserted, "verify": "ok" if not errs else "FAIL", "errors": errs}
        print(f"       verify: {'ok' if not errs else errs}")
        report["variants"].append(rec)
    if args.apply:
        with open(os.path.join(out_dir, "variants-report.json"), "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=1)
    print("SUMMARY:", {r["variant"]: r.get("verify", r.get("planned")) for r in report["variants"]})
    return 0


if __name__ == "__main__":
    sys.exit(main())
