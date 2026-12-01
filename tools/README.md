# tools/nev2r3d.py — NEV → R3D 容器头批量改写器

把 Nikon ZR（及同封装箱库机型）的 `.NEV`（N-RAW）文件复制一份，并把**视频样本条目**的
fourcc 从 `NRAW` 改成 `NR3D`，另存为 `.R3D` 形式。

## 依据（ZR C1.10 静态 + 真实样片对照）

- 真实 `.NEV` 与 `.R3D` 的 **`ftyp` 同为 `niko`**（major/minor/compatible 一致）⇒ **不需要改品牌**。
- 唯一容器差异：86 B VisualSampleEntry 的 fourcc `NRAW`(`4E 52 41 57`) → `NR3D`(`4E 52 33 44`)，
  **只差 `+0x06/+0x07` 两字节**（`41 57`→`33 44`）。盒子尺寸不变 ⇒ 不需要重算任何偏移/长度。
- 实测（`Nraw/DSC_2624.NEV`，60,634,112 B）：改后全文件**恰好 2 B 不同**（`0x1B7`、`0x1B8`），
  `ftyp` 不变，重解析条目已为 `NR3D`，文件长度不变。

## 用法

```bash
# dry-run：只列计划（默认，不写任何文件）
python tools/nev2r3d.py "D:\Tool\破解\CEVA\Nraw"

# 批量改写副本到输出目录
python tools/nev2r3d.py "D:\Tool\破解\CEVA\Nraw" -o "D:\out" --apply

# 递归 + 机器可读报告
python tools/nev2r3d.py "D:\Tool\破解\CEVA\Nraw" -o "D:\out" --apply --recursive --report report.json
```

- 输入：`.NEV` 文件或目录（目录默认只扫一层，`--recursive` 递归）。
- 输出：`<out-dir>/<同名>.R3D`；已存在默认跳过（`--overwrite` 覆盖）。
- 默认 **dry-run**；只有 `--apply` 才写文件，且必须给 `-o/--out-dir`。
- **绝不修改源文件**（源只读打开，先复制再打补丁）。

## 校验（脚本内建）

1. 逐字节比较源/副本：差异集合必须**恰好等于**计划的那 2 B/条目；
2. 重新解析副本：条目 fourcc 必须是 `NR3D` 且不再有 `NRAW`；
3. 打印源/副本 sha256，失败记 `verify-failed` 并跳过（不影响整批）。

## 边界（C1.10 口径，不用 C1.11）

- **只改容器头，不改样本载荷**。按用户裁定「N-RAW 与 R3D NE 编码器一致」，码流同源、应可解码；
  容器层唯一差异就是条目 fourcc 这 2 B。
- C1.10 静态面：容器按上游样本尺寸原样写入，ARM 侧**无** per-sample 1024 B 构造点
  （`[A 负]`：10 个交付/编码窗口字面 1024=0、容器库 5 处均非长度、累计字节=数量×`rec+8`）。
  样本字节内部结构静态不可判（`[U]`），但这只是静态面边界，**不构成**「头改不够」的证据；
  **不引用 ZR C1.11 原生运行文档**（本任务无 C1.11 明文，不作证据）。
- 未改动 `udta`/`meta` 载荷。
- 只处理 `NRAW`→`NR3D` 单向；`.NEV` 之外的文件不自动纳入（避免误扫）。

## 边界

- 只读/复制用户自己的素材；改造后的文件请自行确认授权与使用范围，不要分发。
- 不执行固件、不联网、不依赖第三方 reader。

---

# GUI v1.1.0（2026-11-23）：解耦 + 产物自检 + 字段字典

## 修的问题：扩展名 / fourcc / 矩阵 被预设捆在一起

**症状**：点了「Z8 适配 R3D」之后取消勾选 fourcc，产物仍然像是「强制走了 NR3D」。

**实测结论**：核心逻辑本来是对的 —— `do_fourcc=False` 时文件里确实是 `NRAW`
（用 R3D SDK 9.3 `IdentifyFile()` 独立复核：返回 `3 = NEV N-RAW`）。
真正的问题是三件事一起造成的观感：

1. 预设把 `.R3D` 后缀 + fourcc + 矩阵一次性改掉，**改动不透明**；
2. 取消 fourcc 后**后缀仍是 `.R3D`**，产出一个「叫 R3D 的 N-RAW」自相矛盾文件；
3. 界面上的开关状态与产物真实格式之间**没有任何反馈**，只能靠信。

## 改法

- **三个轴各自独立**：后缀 / fourcc / 矩阵 各由一个控件控制，分属不同预设项；
  预设只做一次性写入，**任何后续手动改动都不回写、不覆盖**，运行时以控件当前值为准。
- **一致性实时提示**：勾选状态变化立刻重算，`.R3D` + `NRAW` 这类组合直接红字报警，
  并给出两条出路（勾 fourcc / 改回 `.NEV`）。开始转换前再确认一次。
- **产物自检（不看开关）**：转换后重新解析产物的 `stsd` 条目，报告它**自己声明的**格式，
  写进日志与 `convert_report.json`（字段 `fourcc_out` / `identity`）。
  口径与 R3D SDK 的 `IdentifyFile()` 一致：`NRAW=3`、`NR3D=4`。
- **校验加硬**：期望 `NR3D` 却读到 `NRAW`（或反之）直接判 `bad`，不再「开关勾了就算成功」。

## 新增字段字典 `nr_fields.py`

把 R3D SDK 9.3 学到的东西固化进工具，不再散落在 markdown 里：

- 每个 NRMT tag 的**官方 RMD_\* 键名**、**谁消费**（同域实测）、**改了什么后果**、**风险等级**；
- 等级口径：`[A]` 读取器实测消费 / `[B]` 结构或官方元数据 / `[C]` 语义未定 / `[负]` 实测不消费；
- MakerNote `0x02000001` 下的 `0x0045`、`0x003D` 单独列出（两者都**不消费**）。

三种读法：GUI「字段说明」按钮、`python tools/nev2r3d_gui.py --dump-fields`、`import nr_fields`。

## 新增 CLI

```bash
# 只做格式自检（等价 SDK IdentifyFile，不发一个字节）
python tools/nev2r3d_gui.py --probe a.NEV b.R3D

# 打印字段含义表
python tools/nev2r3d_gui.py --dump-fields
```

## 其它

- 删除三段死代码（旧版 `_build` / `_build_v2` / `_snap` / `_restore`，共 288 行，从未被调用）。
- 预览区显示源文件真实格式；`--apply` 日志增加「产物格式」与矛盾警告。
- 源文件仍为只读，所有写入都在副本上；备份见 `nev2r3d_gui.py.bak`。

---

# 变更追加（v1.1.1 → v1.1.8）

## v1.1.1 修「转换静默失败」

- 同名输出不再报错中止：未勾选「覆盖已存在」时自动加序号 `-1/-2…`（此前会抛
  「输出已存在」，整次转换在写盘之前就失败，一个字节没写，看起来像矩阵没生效）。
- 结束必给结论：成功/失败计数 + 失败弹窗列文件名与原因 + 状态栏变色。
- 日志分色：`[ERR]` 红 / `[!]` 橙 / `[ok]` 绿。
- 扩展名与 fourcc 不一致降级为「信息」——「只改后缀 + 矩阵、fourcc 保持 NRAW」是合法用法。
- CLI 新增 `--on-exists unique|error|overwrite`（默认 `unique`）。

## v1.1.2 高级字段可自查

- 每个可写字段旁加「?」：含义 / 官方 `RMD_*` 键 / 消费性 / 风险等级 / 字节格式 / 实测示例。
- 「取当前值」：直接读选中素材里该字段的真实载荷填进输入框。
- MakerNote `0x0045` 独立说明：`a,b,W,H` 十进制，W/H 留空=不改。

## v1.1.3 矩阵命名说人话

- 下拉改为：不写 / 自动按源机型 / `A = R3D NE（ZR 原生）` /
  `D = A·B⁻¹·C（Z8 / Z5 II 校准）` / 自定义 37 B hex。
- 日志与 dry-run 显示人话名，`--matrix` 也接受中文名。
- 字段说明新增「字母对应谁的矩阵」：A=R3D NE(ZR)、B=N-RAW(ZR,Z6III)、C=N-RAW(Z8,Z5II)、D=A·B⁻¹·C。

## v1.1.4 接入 Z5 II

- 实测 **NIKON Z5_2** 的 `0012` 与 Z8 **逐字节相同** → 共用 C 矩阵，`D` 路径直接适用，**不需要新矩阵**。
- 注意：`A_MAT/B_MAT/C_MAT` 是 6 位小数近似，用于 `_allclose(2e-4)` 识别；
  要逐字节复刻必须从实物提取。

## v1.1.5 窗口与排版

- 默认窗口 1600×1200（屏幕 92%/90% 上限收），启动居中。
- 日志面板加高；「字段说明」按钮不再飘在最右侧。

## v1.1.6 / v1.1.7 字体与控件（1.1.6 为内部迭代，随 1.1.7 一起发布）

- 主字体 `HarmonyOS Sans SC`（回退 微软雅黑 UI / Segoe UI）；`TkDefaultFont/TkTextFont/TkFixedFont` 一并改写。
- 字号整体 +1 档；ttk 控件统一 padding，输入框加高。
- `0x01900012`（37 B）独占一行。
- **状态栏跑马灯**：超宽自动循环滚动，短文本静止。

## v1.1.8 布局稳定

- 提示行固定 2 行、日志区固定高度 → 勾选开关 / 展开高级，其它控件不再位移。
- 设置区改为独立滚动容器：内容超出才出现滚动条，控件不再被裁掉。
- 最小窗口 1280×800；提示行 `wraplength` 随列宽自适应。

## 自检入口

```bash
python tools/nev2r3d_gui.py --probe a.NEV b.R3D   # 只认格式，不写盘
python tools/nev2r3d_gui.py --dump-fields         # 打印字段表（含格式与示例）
NEV2R3D_SELFTEST=1 python tools/nev2r3d_gui.py    # 建 UI 不上屏，打包冒烟用
```

---

# 简单版（向导）v1.0.0 — 2026-11-24

`nev2r3d_simple.py`：四步点完就出结果，不出现 fourcc / 矩阵 / hex / NRMT。

## 为什么另做一个

完整版把「后缀 / 数据头 / 矩阵 / 方向 / 字段」全摊开，懂的人好用，不懂的人第一步就卡住。
向导版问一件事：**你要灰片、正常画面、还是自定义色彩倾向。**

## 四个做法（都改后缀为 .R3D）

| 做法 | 数据头 | 打开画面 | 用的场景 |
|---|---|---|---|
| 改成 NR3D 数据头 | `NRAW` → `NR3D` | **灰片**（RWG+Log3G10，要套 LUT） | 剪辑软件必须认 R3D 时 |
| 自动拟合色彩（默认） | 保持 `NRAW` | **正常画面**（Rec709+BT.1886） | 就想直接剪、不想调色 |
| 贴近 Komodo 机型色彩 | 保持 `NRAW` | **正常画面**，色彩贴近 Komodo 直出 | 要交付时 |
| 用自定义预设 | 保持 `NRAW` | **正常画面**，按所选预设的倾向 | 和完整版共用预设库；存一次两边都能用 |

> 口径更正：写进去的是 **NR3D 数据头**，不是「R3D NE 原生文件」。
> 灰片不是 bug，是读取器按 NR3D 走 R3D NE 默认曲线 —— 实测 SDK `GetDefaultImageProcessingSettings`
> 对 R3D NE 返回 RWG+Log3G10，对 N-RAW 返回 Rec709+BT.1886。

## 自封装（免安装 exe）

`build_exe.py` 用 PyInstaller 出单文件 exe，目标机不需要 Python：

```bash
py -3 tools/build_exe.py              # -> DELIVERABLES/_exe/NEV转R3D小助手.exe (12 MB)
py -3 tools/build_exe.py --only full  # -> NEV转R3D完整版.exe (30 MB, 含 Pillow)
```

打包脚本内建验收：跑真素材 → 转换 → 回读产物 fourcc，必须 `convert=(1, 0)`。

## 向导自检 / 回归

```bash
NEV2R3D_SIMPLE_SELFTEST=1 py -3 tools/nev2r3d_simple.py
# 三件套跑一次真转换（exe 没控制台时用它验收）
NEV2R3D_SIMPLE_SELFTEST=1 \
NEV2R3D_SIMPLE_SELFTEST_OUT=mark.txt \
NEV2R3D_SIMPLE_SELFTEST_CONVERT="src.NEV|out目录|color" py -3 tools/nev2r3d_simple.py
```

## 与完整版的关系

核心逻辑**同一份**（`core.apply_file / plan_file / identity_text / Opts`），向导只做 UI 编排。
所以「完整版能转的，向导也能转」，不存在两套行为漂移。

---

# 变更追加（v1.3.1 · 性能 / 界面 / 快捷预设）

## 性能

- `nev2r3d_matrix.apply_patches(f, patches)`：把 `[(偏移, 新字节)]` 按连续区间合并成块写。
  每帧 37 B 原先 37 次 `seek/write`，现在 1 次；GUI 与 CLI 两条写入路径都改走它。
- `nev2r3d_gui.probe_identity(path)`：一次 box walk 同时返回 `(fourcc 列表, 人话格式名)`；
  `identity_text` / `fourcc_state` 都变成它的薄封装，产物自检不再扫两遍。
- 图库 `refresh_gallery` 只渲染前 `GAL_BATCH=120` 张卡，余量由「再显示 …」按钮继续加载；
  批量添加文件夹不再一次性解码全部内嵌 JPEG。
- `_cached_src_kind` 按 `(路径, mtime_ns, size)` 缓存源矩阵档位；状态栏回显多选时只抽查前 64 个。
- `_update_consistency` 增加状态签名：同一组设置被重复触发时不重算。
- GUI 的 `SHA256SUMS` 勾选框默认改为**不勾**（与 v1.3.0 已声明的「哈希默认不算」一致）。

实测（2.9 GB / 393 帧）：`apply_file` 2.733 s → 1.816 s（不算 SHA）；4.833 s → 4.186 s（算 SHA）。

## 界面

- `nev2r3d_simple.Wizard` 正文改为 Canvas 滚动容器：内容超出就出滚动条，换步回到顶部；
  所有说明/卡片文字按容器宽度设置 `wraplength`。
- 窗口尺寸统一走 `nev2r3d_gui.fit_window_size(sw, sh, max_w, max_h, ...)`：
  不超出屏幕可用区，避免 1366×768 / 1024×600 上窗口高过屏幕。完整版去掉 `minsize(1280,800)`。
- 完整版输出区拆成三行（后缀/覆盖、数据头、快捷预设）；MakerNote 参数拆两行；
  自定义字段在窄卡片下自动从两列退回一列。
- 退出时取消跑马灯与轮询的 after 定时器。

## 口径

- `preset("r3dne")` / `preset("komodo")` **不再修改** `do_fourcc`：只改后缀与矩阵。
  格式标识是否改成 NR3D 只由用户那个勾选框决定。

## 验证

- `evidence/v1.3.1-perf-ui/verify_v131.py`（41 项）、`ui_smoke.py`（37 项）、
  `verify_komodo_regression.py`（79 项），合计 157 项 0 失败；
- `layout_audit.py` + `layout_audit.json`：两套界面 × 六档尺寸 × 四步，0 处裁切；
- `bench_apply.py` + 日志：2.9 GB 样本旧/新两版对照。

---

# 变更追加（v1.3.2 · 文案分层）

- 勾选框改为「改格式标识 fourcc 为 NR3D（打开是灰片；不影响矩阵）」；
- 状态栏预期产物改为「R3D NE / N-RAW 格式（fourcc=…）」；
- 小助手做法卡「改成 NR3D 数据头」→「改成 NR3D 格式」，另两张卡「不改数据头」→「不改格式标识」，
  `friendly_ident()` 把 R3D NE 显示为「NR3D 格式（灰片）」；
- 「字段说明」窗顶部新增层级说明：fourcc 在容器 stsd（2 B），NRMT 字段（含 `0x01900012`
  矩阵）在每帧 1024 B 头；
- `nev2r3d_gui.VERSION = 1.3.2`、`nev2r3d_simple.VERSION = 1.1.1`；
- **字节逻辑零改动**：本版产物与 v1.3.1 逐字节相同，只改文案与文档。
