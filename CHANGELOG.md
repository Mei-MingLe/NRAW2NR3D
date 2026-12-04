# 变更记录

本项目采用语义化版本 `MAJOR.MINOR.PATCH`。只记录用户可见的变化；完整说明见
[docs/FULL-GUIDE-zh.md](docs/FULL-GUIDE-zh.md)。

## Unreleased

### Added

- 色彩分析报告四份，均含独立复算脚本与 SHA256SUMS：
  - [docs/reports/z8-sdr-three-matrix/](docs/reports/z8-sdr-three-matrix/) —— Z8 SDR 三矩阵对照（−1.5 EV 主口径）
  - [docs/reports/material-firstframe-inventory/](docs/reports/material-firstframe-inventory/) —— 全素材首帧盘点
  - [docs/reports/ved3894-blue-gradient-four-matrix/](docs/reports/ved3894-blue-gradient-four-matrix/) —— VED3894 蓝渐变四矩阵首帧
  - [docs/reports/nraw-ref-frame-matrix/](docs/reports/nraw-ref-frame-matrix/) —— N-RAW 帧头矩阵（0012）

## 1.3.3 — 2026-12-01

### Added

- 采用 **GNU GPL v3.0**（SPDX: `GPL-3.0`），新增 [`LICENSE`](LICENSE) 全文；
  README 增加「许可」与「致谢」两节。
- 致谢：Bilibili UP 主 **摄影师游烨** 提供 24 色卡拍摄素材；
  **Xinmiao Zhao**（[NikonFirmwarePatch](https://github.com/XinmiaoZhao/NikonFirmwarePatch)）
  就 N-RAW / R3D 容器与元数据问题交流。
- 新增色彩分析补充报告 [docs/reports/z9-nraw2nr3d-firstframe/](docs/reports/z9-nraw2nr3d-firstframe/)：
  Z9 三矩阵首帧对比，独立复现 KOM_Z9 对 Komodo `4.04 → 2.40`。

### Changed

- 仅版本号随包更新（GUI 1.3.3 / 向导 1.1.2）；字节逻辑零改动。

## 1.3.2 — 2026-12-01

### Changed

- 文案分层：界面不再用「数据头」笼统指代 fourcc。
  - 勾选框：`改格式标识 fourcc 为 NR3D（打开是灰片；不影响矩阵）`
  - 状态栏：`预期产物：R3D NE / N-RAW 格式（fourcc=…）`
  - 小助手：`改成 NR3D 格式`；另两张卡 `不改格式标识`
- 「字段说明」窗新增层级说明：fourcc 在容器 `stsd`，`NRMT` 字段（含 `0x01900012` 矩阵）在每帧 1024 B 头。
- 文档同步：README / MATRIX-GUIDE / DATA-HEADER-GUIDE / 使用说明。

### Unchanged

- 字节逻辑零改动：同一样本经 1.3.1 与 1.3.2 转换，产物 sha256 相同。

## 1.3.1 — 2026-12-01

### Added

- 补回 `启动GUI.bat` / `启动_简单版.bat`（修复 1.2.0 小助手启动器路径断行）。

### Changed

- 快捷预设「还原 R3D NE」「贴近 Komodo」不再修改「改格式标识」勾选。
- 小助手正文改为可滚动容器；两套界面按屏幕可用区计算窗口尺寸。
- GUI 的 SHA256SUMS 默认不勾（与「哈希默认不算」口径一致）。
- 图库懒加载（首批 120 张）；状态栏回显缓存源矩阵档位。

### Fixed

- 大素材性能：每帧矩阵按连续块写、产物自检合并为一次 box walk。
  - 2.9 GB / 393 帧：`apply_file` 2.733 s → 1.816 s；GUI 默认路径 4.833 s → 1.816 s。
- 退出时取消 after 定时器，不再刷 `invalid command name`。

## 1.3.0 — 2026-12-01

### Added

- Komodo 色彩拟合：`--matrix-mode komodo` / 下拉「贴近 Komodo」。
- 可命名预设库（`%APPDATA%\NRAW2NR3D\presets.json`）+ 导入导出。
- 3×3 矩阵编辑器（内嵌）；目录即矩阵（`matrices/`）。
- 命名模板支持 `{matrix}`。

### Changed

- 矩阵下拉收敛为四项：不改写 / 还原 R3D NE / 贴近 Komodo / 自定义。
- `FIT_TARGETS` 表驱动；移除 `auto` / `a` / `d` 旧参数（CLI 直接报错）。

## 1.2.0 — 2026-11-24

- 新增四步向导（小助手）；免安装 exe 包；向导自带「转换报告.txt」。
- 向导自检支持 `NEV2R3D_SIMPLE_SELFTEST*` 环境变量。

## 1.1.9 — 2026-11-23

- macOS 启动器与平台适配（字体、滚轮、删除走废纸篓）。

## 1.1.8 — 2026-11-23

- 布局稳定：提示行固定高度、设置区独立滚动；最小窗口 1280×800。

## 1.1.7 — 2026-11-23

- 字体统一 HarmonyOS Sans SC；字号上调一档；状态栏跑马灯。

## 1.1.5 — 2026-11-23

- 默认窗口 1600×1200；日志面板加高。

## 1.1.4 — 2026-11-23

- 接入 Z5 II（`0012` 与 Z8 逐字节相同，共用 C 矩阵 / D 路径）。

## 1.1.3 — 2026-11-23

- 矩阵下拉改为「谁的矩阵」人话标签；CLI 接受中文名。

## 1.1.2 — 2026-11-23

- 高级字段「?」说明 + 「取当前值」；字段说明补格式与示例。

## 1.1.1 — 2026-11-23

- 修同名输出静默失败：自动加 `-1/-2`，不覆盖。
- 结束给成功/失败计数；日志分色；`--on-exists`。

## 1.1.0 — 2026-11-23

- 扩展名 / fourcc / 矩阵三轴解耦；一致性实时提示。
- 产物自检（等价 SDK `IdentifyFile`）；`nr_fields.py` 字段字典；`--probe` / `--dump-fields`。

## 1.0.1 — 2026-11-23

- 矩阵写入与方向；默认勾选「仅转换选中」。

## 1.0 — 2026-11-23

- 首版：fourcc + 矩阵写入。
