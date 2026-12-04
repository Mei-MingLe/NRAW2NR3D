# NRAW2NR3D

把 Nikon N-RAW（`.NEV`）的副本改写为 R3D NE（`NR3D`）容器：改**格式标识 fourcc**、写**每帧颜色矩阵**、
方向与命名，并逐帧回读校验。原素材始终只读。

- 版本：**1.3.3**（2026-12-01）
- 平台：Windows 10/11；源码运行需 Python 3.9+（自带 tkinter）
- 验证：172 项断言 0 失败（其中 2 项是与 1.3.1 的逐字节对照）+ 布局审计 0 裁切（见 [`evidence/`](evidence/)）
- 许可：**GNU GPL v3.0**（见 [`LICENSE`](LICENSE)）
- 发布包：[Releases](https://github.com/Mei-MingLe/NRAW2NR3D/releases/tag/NRAW2NR3D-win-v1.3.3)

> 本仓库只放源码、文档与验证证据；**免安装 exe 与源码 zip 在 Releases**。
> 仓库不含 `dist/`、历史二进制与 `_versions/`。

## 功能

- **格式标识**：`stsd` 视频样本条目的 fourcc `NRAW → NR3D`（只改 2 字节，不重算偏移）；
- **颜色矩阵**：每帧 `0x01900012`（37 B body）写入，四种口径：不改写 / 还原 R3D NE / 贴近 Komodo / 自定义预设；
- **方向**：`tkhd` 36 B 矩阵，可选同步 Exif `0x01100112`；
- **命名**：前缀、文件名后缀、模板 `{stem}` / `{matrix}`；
- **安全**：源只读、同名自动加 `-1/-2`、逐帧回读校验、可选 SHA256SUMS（默认不算）；
- **两套界面**：四步向导（小助手）与完整版；支持拖入文件、预设库、3×3 矩阵编辑器、目录即矩阵。

## 下载

到 [Releases](https://github.com/Mei-MingLe/NRAW2NR3D/releases/tag/NRAW2NR3D-win-v1.3.3) 下载，**不用装 Python**：

| 资产 | 对应界面 | 说明 |
|---|---|---|
| `NEV2R3D-helper-1.3.3.exe` | 小助手 | 四步向导，适合第一次用 |
| `NEV2R3D-full-1.3.3.exe` | 完整版 | 矩阵 / 方向 / 字段 / 命名 / 批量勾选 |
| `usage-zh-1.3.3.txt` | 使用说明 | 含颜色矩阵与预设说明 |
| `20261201_NRAW2NR3D_v1.3.3.zip` | 源码包 | 源码 + 文档 + 验证证据 |

> GitHub 资产名只能用 ASCII，所以 exe 文件名是英文；下载后直接双击，程序界面仍是中文。
> 首次运行 Windows 可能提示「未知发布者」→ 更多信息 → 仍要运行。

## 快速开始

### 免安装 exe

1. 双击 `NEV2R3D-helper-1.3.3.exe`（小助手）或 `NEV2R3D-full-1.3.3.exe`（完整版）；
2. 选素材 → 选做法 → 选输出目录 → 开始；
3. 产物默认与原素材同目录的 `R3D输出/`（完整版为 `NRAW2NR3D/`）。

### 源码运行

```powershell
# Windows 启动器（需 Python 3.9+）
.\启动GUI.bat          # 完整版
.\启动_简单版.bat      # 小助手

# 或直接跑
python tools\nev2r3d_gui.py
python tools\nev2r3d_simple.py
```

### 命令行

```powershell
# 写矩阵、不改格式标识（打开是正常画面）
python tools\nev2r3d_gui.py IN.NEV -o OUT --apply --matrix r3dne

# 贴近 Komodo 色彩
python tools\nev2r3d_matrix.py IN.NEV -o OUT --apply --matrix-mode komodo

# 只改格式标识（打开是灰片；CLI 默认就改 fourcc）
python tools\nev2r3d_gui.py IN.NEV -o OUT --apply --matrix none

# 只改格式标识、不写矩阵；若要保留 NRAW fourcc 则加 --no-fourcc
python tools\nev2r3d_gui.py IN.NEV -o OUT --apply --matrix none --no-fourcc

# 只认格式，不写盘
python tools\nev2r3d_gui.py --probe IN.NEV OUT.R3D
```

默认 **dry-run**；加 `--apply` 才写副本。重名处理用 `--on-exists unique|error|overwrite`。

> 注意：完整版 CLI 默认会改格式标识 fourcc（`--no-fourcc` 关闭，没有 `--fourcc` 开关）；
> 界面上的对应勾选框默认**不勾**。

## 颜色矩阵与两层「头」

矩阵与 fourcc 都在文件里，但**不是同一层**，这是最容易混淆的地方：

| 叫法 | 实际位置 | 数量 / 大小 | 作用 |
|---|---|---|---|
| 每帧头（1024 B） | 每个视频样本开头 | 每帧 1024 B，含 21 个 `NRMT` | 每帧元数据：`0x01900012` 矩阵、`0009` 白平衡、`000B` 几何… |
| 格式标识 fourcc | 容器 `stsd` 的 VisualSampleEntry | 每个条目 2 B（`+6/+7`） | 切读取器解码路径：N-RAW ↔ R3D NE（正常画面 ↔ 灰片） |

- **写矩阵** = 改每帧头里的 `0012`（每帧 37 B，逐帧写、逐帧回读）；
- **改格式标识** = 只改容器 fourcc，不碰矩阵；快捷预设也不会自动勾它。

四种矩阵口径：

| 下拉项 | 行为 |
|---|---|
| 不改写 | 完全不动 `0012` |
| 还原 R3D NE | 按源矩阵分支：B（ZR/Z63）→ A；C（Z8/Z9/Z5 II）→ `D = A·B⁻¹·C`；A → 保持 |
| 贴近 Komodo | B → `KOM_ZR_MAT`；C → `KOM_Z9_MAT`（Z8 属外推，界面标 `UNVERIFIED`） |
| 自定义 | 内置五套预设（基准/浓色/淡色/增艳/素彩）、自建预设、37 B hex 或 3×3 编辑器 |

预设保存在 `%APPDATA%\NRAW2NR3D\presets.json`；把 `.R3D`/`.NEV` 放进程序旁的 `matrices/` 可自动当预设。
详见 [MATRIX-GUIDE.md](MATRIX-GUIDE.md)。

## 安全与边界

- **源文件只读**：所有写入都在副本上；同名输出自动加序号，不静默覆盖；
- **逐帧校验**：产物 fourcc 与每帧 `0012` 回读比对，不符即判失败；
- **灰片不是 bug**：格式标识为 `NR3D` 时读取器走 R3D NE 默认曲线（RWG + Log3G10）→ 灰片；
  保持 `NRAW` 并写矩阵则走 Rec709 + BT.1886 → 正常画面；
- **不改 `000B`**：解码/几何字段，改错会破坏 REDline 解码；
- 未在 Z8 素材上单独实测 Komodo 矩阵（与 Z9 的 C 矩阵逐字节相同，属外推）；
- 未做 NLE / 视觉观感验收。

## 目录结构

```text
tools/                 # 主程序（GUI/CLI/向导/预设/字段字典）
evidence/              # 可复跑的验证脚本与运行日志
docs/                  # 完整说明与历史（FULL-GUIDE-zh.md）
MATRIX-GUIDE.md        # 颜色矩阵操作说明
DATA-HEADER-GUIDE.md   # 帧头结构 / 字段分层
启动GUI.bat            # 源码启动器
启动_简单版.bat
```

## 开发与构建

```powershell
# 语法检查
python -m py_compile tools\nev2r3d_gui.py tools\nev2r3d_simple.py tools\nev2r3d_matrix.py

# 打包两个免安装 exe（需 PyInstaller）
python -m pip install pyinstaller
python tools\build_exe.py
```

构建脚本会真的启动两个 exe 跑自检，靠落盘结果判成败（exe 是 `--windowed`，没有控制台）。

## 验证

`evidence/` 下是可复跑脚本，均把 `APPDATA` 指向临时目录，不动本机预设库：

```powershell
python evidence\v1.3.1-perf-ui\verify_v131.py --src 样本.NEV   # 41 项：尺寸/预设/补丁写/端到端
python evidence\v1.3.1-perf-ui\ui_smoke.py                     # 37 项：完整版交互
python evidence\v1.3.1-perf-ui\layout_audit.py                 # 布局审计（输出 JSON）
python evidence\v1.3.1-perf-ui\bench_apply.py --src 大样本 --rounds 1
python evidence\v1.3.2-wording\verify_wording.py --src 样本.NEV # 15 项：文案分层
```

> `verify_wording.py` 的最后一组会拿 v1.3.1 源码做逐字节对照；仓库里没有旧版时会打印 SKIP，
> 需要时从 Releases 历史包取 v1.3.1。

## 常见问题

**Q：后缀是 `.R3D`，为什么打开是正常画面而不是灰片？**  
A：后缀只影响文件名；灰片由**格式标识 fourcc** 决定。fourcc 保持 `NRAW` 时读取器走 N-RAW 路径。

**Q：只想换矩阵，不想变灰片？**  
A：用「还原 R3D NE」或「贴近 Komodo」，并且**不要勾**「改格式标识 fourcc」。快捷预设不会自动勾。

**Q：SHA256SUMS 默认没有生成？**  
A：默认关闭，避免每个产物多读一遍全文件。需要时在界面勾选或 CLI 加 `--sha`。

**Q：macOS 能用吗？**  
A：源码可运行（`python3 tools/nev2r3d_gui.py`），但未提供 mac 打包；字体与删除行为已做平台适配。

## 文档与历史

- [MATRIX-GUIDE.md](MATRIX-GUIDE.md) —— 37 B 矩阵结构、四种改法、预设保存与迁移、报错对照
- [DATA-HEADER-GUIDE.md](DATA-HEADER-GUIDE.md) —— 每帧 1024 B 头与 NRMT 字段
- [docs/FULL-GUIDE-zh.md](docs/FULL-GUIDE-zh.md) —— 完整说明、逐版本变更与历史口径
- [docs/reports/z9-nraw2nr3d-firstframe/](docs/reports/z9-nraw2nr3d-firstframe/) —— Z9 三矩阵首帧对比：
  KOM_Z9 对 Komodo 的 ΔE `4.04 → 2.40` 独立复现（色彩分析补充）
- [docs/reports/z8-sdr-three-matrix/](docs/reports/z8-sdr-three-matrix/) —— Z8 SDR 三矩阵对照（−1.5 EV 主口径）：
  路径轴 `0.84`、矩阵 D `1.98`、KOM_Z9 `2.28`，蓝区差异集中在 `3.10`
- [docs/reports/material-firstframe-inventory/](docs/reports/material-firstframe-inventory/) —— 全素材首帧盘点：
  文件名与帧头矩阵逐一核对，改后缀逐像素 `0` 差异
- [docs/reports/ved3894-blue-gradient-four-matrix/](docs/reports/ved3894-blue-gradient-four-matrix/) —— VED3894 蓝渐变图卡
  四矩阵首帧：相邻 S 档 ΔE<1 占比 `12.5% → 0`，深蓝不再糊成一片
- [docs/reports/nraw-ref-frame-matrix/](docs/reports/nraw-ref-frame-matrix/) —— N-RAW 帧头矩阵（`0012`）：
  换矩阵让蓝像素 ΔE 移动 `6.90`，机内 N-Log 比 N-RAW 更蓝

版本记录见 [CHANGELOG.md](CHANGELOG.md)。

## 致谢

- 感谢 Bilibili UP 主 **摄影师游烨** 提供 24 色卡拍摄素材
  （[Bilibili 空间](https://space.bilibili.com/382607735)），用于颜色矩阵拟合与 ΔE 对比。
- 感谢 **Xinmiao Zhao** 在 N-RAW / R3D 容器与元数据问题上的交流与启发
  （[NikonFirmwarePatch](https://github.com/XinmiaoZhao/NikonFirmwarePatch)）。

## 许可

本项目采用 [GNU General Public License v3.0](LICENSE)（SPDX: `GPL-3.0`）。
可自由使用、修改、分发；分发衍生作品时须同样以 GPL-3.0 开源。
GPL-3.0 允许商业使用，不限制他人收费分发。

## 免责声明

本工具只改写你自己素材的容器元数据，不包含任何相机固件或厂商代码；改造后的文件请自行确认授权与使用范围。
