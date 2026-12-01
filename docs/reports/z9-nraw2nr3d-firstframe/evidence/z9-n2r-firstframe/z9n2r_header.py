# -*- coding: utf-8 -*-
"""记录三个 R3D 的帧头矩阵身份（0x01900012），判定对应 A/B/C/D/KOM_Z9 哪一套。"""
import os, sys, json, struct

sys.path.insert(0, r'D:\Tool\破解\CEVA\DELIVERABLES\NRAW2NR3D\v1.3.0\tools')
import nev2r3d_matrix as NM

SRC = r'E:\BaiduNetdiskDownload\素材对比\Z9\NRAW2NR3D'
REF = {
    'A': [[.58139, .24466, .12440], [.20404, .95687, -.16091], [-.04636, -.34857, 1.48398]],
    'B': [[.60561, .38127, -.03642], [.22824, 1.04834, -.27658], [.00626, -.17307, 1.25587]],
    'C': [[.58896, .38834, -.02684], [.21552, 1.05188, -.26740], [.01002, -.18316, 1.26220]],
    'D': [[.56655, .25030, .13360], [.19273, .95929, -.15203], [-.03973, -.36094, 1.48971]],
    'KOM_Z9': [[.5915, .2243, .1842], [.2620, .7636, -.0256], [-.0339, -.1881, 1.2220]],
}
out = {}
for fn in sorted(os.listdir(SRC)):
    if not fn.lower().endswith('.r3d'):
        continue
    p = os.path.join(SRC, fn)
    with open(p, 'rb') as f:
        offs, ss, cnt = NM.sample_offsets(f)
        f.seek(offs[0]); r = NM.find_0012(f.read(1024))
        f.seek(offs[0] + r[0]); body = f.read(r[1])
        M = [[float(x) for x in struct.unpack('>9f', body[1:37])[i * 3:i * 3 + 3]] for i in range(3)]
    import numpy as np
    diffs = {k: round(float(np.abs(np.array(M) - np.array(v)).max()), 6) for k, v in REF.items()}
    label = min(diffs, key=diffs.get)
    out[fn] = {'matrix': M, 'row_sums': [round(sum(r_), 5) for r_ in M],
               'label': label, 'maxdiff': diffs[label], 'all_maxdiff': diffs,
               'frames': len(offs), 'sample_size': ss, 'first_offset': hex(offs[0]),
               'file_size': os.path.getsize(p)}
    print('%-18s -> %-7s maxdiff %.6f  row_sums %s' % (fn, label, diffs[label], out[fn]['row_sums']))
json.dump(out, open(os.path.join(os.path.dirname(__file__), 'export', 'z9_nraw2nr3d', 'header_identity.json'),
                    'w', encoding='utf-8'), ensure_ascii=False, indent=1)
