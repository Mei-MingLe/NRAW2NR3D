# -*- coding: utf-8 -*-
"""Z9 NRAW2NR3D 三素材首帧：REDline --primaryDev -> RWG/Log3G10 TIFF -> 同一 IPP2 cube -> PNG。
源文件只读，不改动；产物落 export/z9_nraw2nr3d/。
"""
import os, sys, json, shutil, subprocess, time

SRC = r'E:\BaiduNetdiskDownload\素材对比\Z9\NRAW2NR3D'
OUT = r'D:\Tool\破解\CEVA\_probe\素材对比\export\z9_nraw2nr3d'
os.makedirs(OUT, exist_ok=True)
RL = r'D:\Tool\Video\REDCINE-X PRO 64-bit\REDline.exe'
FF = r'D:\Tool\Video\MediaCoder\codecs64\ffmpeg.exe'
LUT = r'C:\Temp\dsh_lut\ipp2_med_r2.cube'
shutil.copy2(LUT, os.path.join(OUT, 'ipp2.cube'))

ITEMS = [
    ('C',  'DSC_9319.R3D',     'Z9 N-RAW 原矩阵 C'),
    ('D',  'DSC_9319-A.R3D',   'D = A·B⁻¹·C（Z9 改后）'),
    ('KZ9', 'DSC_9319-B.R3D',  'KOM_Z9（Komodo 头空间拟合）'),
]
logf = open(os.path.join(OUT, 'render.log'), 'w', encoding='utf-8')
def log(**kw):
    kw['t'] = time.strftime('%H:%M:%S')
    logf.write(json.dumps(kw, ensure_ascii=False) + '\n'); logf.flush()

results = {}
for tag, fn, desc in ITEMS:
    p = os.path.join(SRC, fn)
    tif = os.path.join(OUT, tag + '.000000.tif')
    png = os.path.join(OUT, tag + '_IPP2.png')
    for f in (tif, png):
        if os.path.exists(f): os.remove(f)
    t0 = time.time()
    r = subprocess.run([RL, '--i', p, '--o', tag, '--outDir', OUT,
                        '--format', '1', '--res', '1', '--start', '0', '--frameCount', '1',
                        '--primaryDev'], capture_output=True, text=True, encoding='utf-8', errors='replace')
    ok = os.path.exists(tif)
    log(step='redline', tag=tag, src=fn, rc=r.returncode, ok=ok,
        seconds=round(time.time() - t0, 1), size=os.path.getsize(tif) if ok else 0,
        stderr_tail=(r.stderr or '')[-200:])
    if not ok:
        print('FAIL redline', tag, r.stderr[-300:]); continue
    r2 = subprocess.run([FF, '-hide_banner', '-loglevel', 'error', '-y', '-i', os.path.basename(tif),
                         '-vf', 'format=rgb24,lut3d=ipp2.cube', os.path.basename(png)],
                        capture_output=True, text=True, cwd=OUT)
    ok2 = os.path.exists(png)
    log(step='lut3d', tag=tag, rc=r2.returncode, ok=ok2,
        size=os.path.getsize(png) if ok2 else 0, stderr_tail=(r2.stderr or '')[-200:])
    results[tag] = {'src': fn, 'desc': desc, 'tif': ok, 'png': ok2}
    print('%-5s redline=%s tif=%s  lut=%s png=%s' %
          (tag, r.returncode, os.path.getsize(tif) if ok else 0,
           r2.returncode, os.path.getsize(png) if ok2 else 0), flush=True)

json.dump(results, open(os.path.join(OUT, 'render_result.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
log(step='done', all_ok=all(v['tif'] and v['png'] for v in results.values()))
logf.close()
print('saved', OUT)
