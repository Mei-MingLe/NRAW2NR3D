# -*- coding: utf-8 -*-
"""汇总 layout_audit.py 的输出：逐档打印，最后给出问题总数与退出码。"""
import json, sys

d = json.load(open(sys.argv[1], encoding="utf-8"))
problems = 0
for x in d:
    if "error" in x:
        print(x["tag"], "ERROR", x["error"])
        problems += 1
        continue
    line = (f"{x['tag']:<26} geo={x['geo']:<10} req={x['req']:<11} "
            f"clip={len(x['clipped']):<2} off={len(x['offscreen']):<2}")
    if "page_req" in x:
        line += (f" page={x['page_req']:<9} canvas={x['canvas_alloc']:<9} "
                 f"inner={x['inner_req']:<9} sb={'Y' if x['scrollbar_shown'] else '-'}")
    print(line)
    problems += len(x["clipped"]) + len(x["offscreen"])
    for c in x["clipped"][:5]:
        print("     CLIP", c)
    for c in x["offscreen"][:3]:
        print("     OFF", c)
print(f"\n总计：{len(d)} 个界面状态，裁切/越界 {problems} 处")
sys.exit(0 if problems == 0 else 1)
