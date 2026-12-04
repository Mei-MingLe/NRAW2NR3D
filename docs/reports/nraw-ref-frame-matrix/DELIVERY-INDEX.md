# INDEX · 20261203_NRAW_REF_FRAME_MATRIX（v5）

- 主题：N-RAW 帧头矩阵 `0x01900012` 与 REDline 参照的关系
- 日期：2026-12-03
- 性质：纯 Markdown 交付（无 HTML）；图以相对路径引用 `evidence/frame-matrix-ab/`
- 分级：`[A]` 数值 / `[B]` 归因 / `[推测]` 未验证

## 主文档

| 中文名 | 实际文件名 |
|---|---|
| N-RAW 帧头矩阵与 REDline 参照的关系（v5） | `README.md` |

## 文件清单（29 个）

- `evidence\frame-matrix-ab\CMD.txt`
- `evidence\frame-matrix-ab\cpxs_z8_32seg.json`
- `evidence\frame-matrix-ab\cpxs_zr_32seg.json`
- `evidence\frame-matrix-ab\deltae_map.py`
- `evidence\frame-matrix-ab\extra_figs.py`
- `evidence\frame-matrix-ab\fig_adobe_dE.png`
- `evidence\frame-matrix-ab\fig_adobe_slog3.png`
- `evidence\frame-matrix-ab\fig_bars3.png`
- `evidence\frame-matrix-ab\fig_cpxs_hue_k0.png`
- `evidence\frame-matrix-ab\fig_cpxs_hue_k5.png`
- `evidence\frame-matrix-ab\fig_cpxs_patches.png`
- `evidence\frame-matrix-ab\fig_de_D.png`
- `evidence\frame-matrix-ab\fig_de_KOM.png`
- `evidence\frame-matrix-ab\fig_four_heads.png`
- `evidence\frame-matrix-ab\fig_ident_dE.png`
- `evidence\frame-matrix-ab\fig_ident_slog3.png`
- `evidence\frame-matrix-ab\fig_nlog_blue_bars.png`
- `evidence\frame-matrix-ab\fig_nlog_patches.png`
- `evidence\frame-matrix-ab\fig_nraw_slog3_D.png`
- `evidence\frame-matrix-ab\fig_nraw_slog3.png`
- `evidence\frame-matrix-ab\fig_robust_bars.png`
- `evidence\frame-matrix-ab\fig_slog3_curve.png`
- `evidence\frame-matrix-ab\fig_three_dE.png`
- `evidence\frame-matrix-ab\fig_zero_dE.png`
- `evidence\frame-matrix-ab\fig_zero_slog3.png`
- `evidence\frame-matrix-ab\lin_ab.json`
- `evidence\frame-matrix-ab\nraw_matrix.json`
- `evidence\frame-matrix-ab\undo_f_ab.py`
- `README.md`

## 说明

- 渲染 TIFF 各 230 MB，未入包；按 §2.1 命令可逐帧重渲。
- Cpxs 32 段来源：`Z_8_0311.eg.bin`（Z8，k0 @ `0x441A8AAC`）、`ZR__0200.plain`（ZR，k0 @ `0x52435CA`）。
- 已撤下：用实拍判定“哪个 Log 用哪张 Cpxs 表”（三次近似互相矛盾，方法未校准）。
