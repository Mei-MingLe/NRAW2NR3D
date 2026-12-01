# 20261201_Z9_NRAW2NR3D_三矩阵首帧对比 · 交付索引

## 主文档

| 中文名 | 实际文件名 |
|---|---|
| Z9 NRAW2NR3D 三矩阵首帧对比 | `Z9三矩阵首帧对比_20261201.md` |

## 图片（images/）

| 文件 | 内容 |
|---|---|
| `FIG_firstframe_panels.jpg` | 四面板：Komodo R3D / C 原矩阵 / D=A·B⁻¹·C / KOM_Z9（REDline 首帧 + 同一 IPP2，曝光对齐后） |
| `FIG_firstframe_bars.jpg` | 条形：三矩阵对 Komodo 的 ΔE00（raw / 对齐） |

## 证据原件（evidence/z9-n2r-firstframe/）

| 文件 | 说明 | 来源 |
|---|---|---|
| `z9n2r_header.py` / `header_identity.json` | 三文件帧头矩阵身份判定（C / D / KOM_Z9） | `_probe/素材对比/` |
| `z9n2r_render.py` / `render.log` / `render_result.json` | REDline 首帧渲染 + IPP2 LUT 转换（含退出码 0xC0000005 记录） | 同目录 |
| `z9n2r_compare.py` / `compare.json` / `pairs.csv` / `matrix_aligned.csv` | 24 块采样、ΔE 矩阵、曝光增益、细分（报告数字源） | 同目录 |
| `z9n2r_figs.py` | 两张图生成脚本 | 同目录 |
| `ipp2.cube` | 三素材共用的 IPP2 MEDIUM_CONTRAST / R_2_Medium LUT（**本仓库未分发**，见附录 B） | `C:/Temp/dsh_lut/ipp2_med_r2.cube` |
| `source_convert_report.json` | `DSC_9319-B.R3D` 的转换记录（matrix_label komodo/C） | `E:/BaiduNetdiskDownload/素材对比/Z9/NRAW2NR3D/` |

## 边界

- 源素材只读、未改动；每素材只取首帧。
- TIFF/PNG 原件体积 110–230 MB/张，不入包；见报告附录 A 的落盘路径，脚本可重建。
- 与主包 `20261201_素材对比_颜色矩阵_FINAL_20261201_110624` 同口径；C 与主包 `Z9_NRAW_N` 逐块 0.00，KZ9 复现主包 §4.3.5 的 4.04→2.40。
