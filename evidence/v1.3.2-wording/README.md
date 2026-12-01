# evidence/v1.3.2-wording · 文案分层验证

## 作用

证明 v1.3.2 把「每帧头」和「格式标识 fourcc」在界面/文档里分清了，**且只改文案、产物字节不变**。

## 内容

| 文件 | 说明 | 结果 |
|---|---|---|
| `verify_wording.py` | 勾选框文案 / 状态栏预期产物 / 小助手四张卡 / 实际格式显示 / 字段说明层级 / 与 v1.3.1 产物 sha 对照 | 15 PASS / 0 FAIL |
| `verify_wording.log` | 2026-12-01 本机运行输出 | 15 PASS / 0 FAIL |
| `../v1.3.1-perf-ui/` | v1.3.1 的性能/布局/回归脚本，在 v1.3.2 上复跑 | 41 + 37 + 79 PASS |

合计 **172 项断言，0 失败**（15 + 41 + 37 + 79）。

## 关键断言

1. 勾选框文案含「格式标识 fourcc」「不影响矩阵」，不含「数据头」；
2. 状态栏第一行含 `fourcc=NRAW` / `fourcc=NR3D`，不含「数据头」；
3. 小助手四张卡标题不含「数据头」，第一张为「改成 NR3D 格式」；
4. `friendly_ident("R3D NE (.R3D) [NR3D]")` → `NR3D 格式（灰片）`；
5. 「字段说明」窗含「容器 stsd」「每帧 1024 B」「0x01900012 / 矩阵」；
6. 同一样本分别用 v1.3.1 与 v1.3.2 的 `apply_file` 转换 → **产物 sha256 相同**、
   两边 fourcc 都保持 `NRAW`（证明本轮零字节改动）。

## 复跑

```bash
python evidence/v1.3.2-wording/verify_wording.py --src <含 0x01900012 的样本>
python evidence/v1.3.1-perf-ui/verify_v131.py --src <样本>
python evidence/v1.3.1-perf-ui/ui_smoke.py
python evidence/v1.3.1-perf-ui/verify_komodo_regression.py --src <C 源样本>
```

第 6 项需要同级目录存在 `../v1.3.1/tools/`（用于逐字节对照）；没有时该组打印 `[SKIP]` 并跳过，
其余 14 项照常执行。需要做对照时从 Releases 历史包解出 v1.3.1 放在仓库同级目录。

## 未覆盖

- 视觉验收（截图人工观感）与 NLE 实测不在本轮范围；
- 文案只覆盖中文界面，未做多语言。
