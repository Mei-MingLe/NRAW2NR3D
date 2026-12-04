# NRAW2NR3D

Nikon N-RAW（`.NEV`）到 R3D NE（`NR3D`）的容器转换工具。仅改写文件头，不重编码、不处理像素数据，源文件保持只读。

`v1.3.3` · Windows 10/11 · GPL-3.0

![同一帧的四种矩阵结果](docs/reports/z8-sdr-three-matrix/images/FIG_4up_m15.jpg)

同一帧、同一曝光条件下的四种结果。左上为原片，右上仅更换容器格式，下排为更换颜色矩阵后的画面。路径轴 ΔE00 为 0.84，矩阵轴约 2。

## 原理

N-RAW 与 R3D NE 的容器结构基本一致。影响画面的元数据有两处：

- **每帧头 37 字节**：一个 3×3 颜色矩阵，决定传感器数据到 RGB 的映射关系。
- **容器 `stsd` 中的 fourcc**：2 字节，决定读取器采用 N-RAW 还是 R3D NE 的解码路径。

工具仅修改上述两处，以及方向矩阵（`tkhd`）与输出文件名。像素数据不参与处理，处理耗时不随文件体积增长。

## 关于灰片

fourcc 改为 `NR3D` 后，读取器按 R3D NE 的默认曲线（RWG + Log3G10）解码，画面呈灰片。这是预期行为，不是异常。

需要正常画面时，保持 fourcc 为 `NRAW`，仅写入矩阵。

## 颜色矩阵

| 口径 | 行为 |
|---|---|
| 不改写 | 不修改每帧 `0x01900012` |
| 还原 R3D NE | 按源矩阵分支：B → A，C → `D = A·B⁻¹·C` |
| 贴近 Komodo | B → `KOM_ZR`，C → `KOM_Z9`（Z8 属外推，标记 `UNVERIFIED`） |
| 自定义 | 内置预设、自建预设、37 字节 hex 或 3×3 编辑器 |

![蓝渐变图卡的四种矩阵结果](docs/reports/ved3894-blue-gradient-four-matrix/images/FIG_4up.jpg)

同一张蓝渐变图卡。原厂矩阵将深蓝压缩为单一片区，更换矩阵后相邻档位可分辨。

## 功能

- fourcc 改写与每帧矩阵写入，逐帧回读校验
- 方向矩阵与 Exif 同步，支持竖拍素材
- 输出命名模板（`{stem}` / `{matrix}`），同名自动加序号，不覆盖
- 源文件只读，产物写入副本
- 图形界面（完整版 / 四步向导）与命令行

## 下载

[Releases](https://github.com/Mei-MingLe/NRAW2NR3D/releases/tag/NRAW2NR3D-win-v1.3.3) 提供免安装 exe，无需 Python 环境：

| 资产 | 说明 |
|---|---|
| `NEV2R3D-full-1.3.3.exe` | 完整版，含矩阵、方向、字段、命名 |
| `NEV2R3D-helper-1.3.3.exe` | 四步向导，适合首次使用 |
| `20261201_NRAW2NR3D_v1.3.3.zip` | 源码与文档 |

## 使用

1. 启动 exe，拖入 `.NEV` 素材。
2. 选择矩阵口径与输出目录。
3. 开始转换。产物默认位于源文件同级的 `NRAW2NR3D/`。

源码运行需 Python 3.9+：

```powershell
.\启动GUI.bat        # 完整版
.\启动_简单版.bat    # 四步向导
```

## 命令行

```powershell
# 写入矩阵，保持 fourcc 不变（正常画面）
python tools\nev2r3d_gui.py IN.NEV -o OUT --apply --matrix r3dne

# 贴近 Komodo 色彩
python tools\nev2r3d_matrix.py IN.NEV -o OUT --apply --matrix-mode komodo
```

默认 dry-run，加 `--apply` 后写入副本。

## 文档

- [MATRIX-GUIDE.md](MATRIX-GUIDE.md)：37 字节矩阵结构、预设管理与迁移
- [DATA-HEADER-GUIDE.md](DATA-HEADER-GUIDE.md)：每帧 1024 字节头与 `NRMT` 字段
- [docs/FULL-GUIDE-zh.md](docs/FULL-GUIDE-zh.md)：完整说明与版本历史
- [docs/reports/](docs/reports/)：五份色彩分析报告（Z8 SDR 三矩阵、Z9 首帧、全素材盘点、蓝渐变、帧头矩阵）

## 开发

源码入口为 `tools/nev2r3d_gui.py`。验证脚本位于 `evidence/`，均为可复跑脚本；打包使用 `python tools/build_exe.py`。

## 致谢

- Bilibili UP 主 **摄影师游烨** 提供 24 色卡拍摄素材
- **Xinmiao Zhao** 就 N-RAW / R3D 容器与元数据问题提供交流

## 许可

[GNU GPL v3.0](LICENSE)。允许使用、修改与分发；分发衍生作品时须以相同许可开源。

本工具仅改写用户自有素材的容器元数据，不包含相机固件或厂商代码。
