# 20261204_Z8_SDR_三矩阵对照 · 交付索引

## 主文档

| 中文名 | 实际文件名 |
|---|---|
| Z8 SDR 三矩阵对照（−1.5 EV 主口径，路径 / 矩阵双轴） | `README.md` |

## 产物（源目录内）

| 文件 | 矩阵 | fourcc |
|---|---|---|
| `E:/TEST-NikonZ/Nraw/Z8三种色彩对比/NRAW2NR3D/SDR模式_C.R3D` | C（未改） | NR3D |
| `E:/TEST-NikonZ/Nraw/Z8三种色彩对比/NRAW2NR3D/SDR模式_D.R3D` | D（还原 R3D NE） | NR3D |
| `E:/TEST-NikonZ/Nraw/Z8三种色彩对比/NRAW2NR3D/SDR模式_KOM9.R3D` | KOM_Z9 | NR3D |

## 成片静帧（4 K，−1.5 EV）

| 文件 | 内容 |
|---|---|
| `E:/TEST-NikonZ/video/stills/Z8SDR_m15/01_原片_NRAW_C.png` | 原片（NRAW，矩阵 C） |
| `E:/TEST-NikonZ/video/stills/Z8SDR_m15/02_仅换格式_NR3D_C.png` | 仅换格式（NR3D，矩阵 C） |
| `E:/TEST-NikonZ/video/stills/Z8SDR_m15/03_矩阵D.png` | 矩阵 D |
| `E:/TEST-NikonZ/video/stills/Z8SDR_m15/04_矩阵KOM_Z9.png` | 矩阵 KOM_Z9 |

> 4128×2322，8-bit PNG，可直进时间线做硬切/叠化。

## 图片（images/，均为 −1.5 EV）

| 文件 | 内容 |
|---|---|
| `FIG_4up_m15.jpg` | 四联：原片 / 仅换格式 / 矩阵 D / KOM_Z9（−1.5 EV） |
| `FIG_axes_m15.png` | 路径轴 vs 矩阵轴 ΔE00 条形（−1.5 EV） |
| `FIG_heat_m15.png` | ΔE00（KOM_Z9 − C）空间分布（−1.5 EV） |
| `FIG_proof_ev0_vs_m15.jpg` | 同帧 A/B：0 EV vs −1.5 EV（均值 172 → 118） |
| `FIG_ev_grid_4lv.jpg` | 曝光扫描：0 / −1 / −1.5 / −2 EV × 矩阵 C / KOM_Z9（2×4） |
| `FIG_ev_bars_4lv.png` | ΔE00 均值与 >3 占比随曝光变化 |

> 文件名带 `_m15` / `_4lv` 后缀，用于绕开界面按路径缓存的旧图；改图必换名。

## 证据（evidence/）

| 文件 | 说明 |
|---|---|
| `stats_m15.json` | −1.5 EV 四帧 L\*/C\*/蓝区/绿区/ΔE（主口径数字源） |
| `stats_z8sdr.json` | 0 EV 四帧统计（对照用） |
| `ev_sweep.json` | 四档曝光的 ΔE、>3 占比、L\* |
| `clip_stats.json` | B≥250 / 任一通道 ≥254 占比（全 0.0%） |
| `sha256_variants.json` | 源与三份产物的 SHA256 |
| `convert_none/r3dne/komodo.log` | 三次生成的完整日志（含 verify_bad） |
| `analyze_m15.py` / `analyze_z8sdr.py` | 采样 + ΔE + 出图脚本（−1.5 / 0 EV） |
| `ev_sweep.py` / `fig_ev.py` | 曝光扫描与出图脚本 |

## 边界

- 主口径 **−1.5 EV**；与 0 EV 的绝对 L\*/C\* 不可混用。
- KOM_Z9 用于 Z8 属**外推（UNVERIFIED）**：工具只标"仅 Z9 实测"。
- 单帧（第 0 帧）；蓝区仅占 0.7%，量级可信、细排序不宜过度解读。
- 三份产物为副本，源 `.NEV` 未改动；删产物不影响源素材。
