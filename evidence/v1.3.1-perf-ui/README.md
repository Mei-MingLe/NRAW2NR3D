# evidence/v1.3.1-perf-ui · 性能 / 界面 / 快捷预设验证

## 作用

证明 v1.3.1 的三件事**不是只改了注释**：大素材转换确实更快、两套界面在任何常见尺寸下都不裁控件、
两个快捷预设不再顺手勾上「改数据头为 NR3D」。

## 内容

| 文件 | 说明 | 断言/结果 |
|---|---|---|
| `verify_v131.py` | 主验证：版本 / 尺寸算法 / 快捷预设 / 补丁块写 / 单次 box walk / 图库懒加载 / 小助手滚动 / 端到端 / SHA | 41 项 |
| `verify_v131.log` | 2026-12-01 本机运行输出 | 41 PASS / 0 FAIL |
| `ui_smoke.py` | 完整版交互冒烟（沿用 v1.3.0 脚本，在 v1.3.1 上复跑） | 37 PASS / 0 FAIL |
| `ui_smoke.log` | 同上运行输出 | 37 PASS / 0 FAIL |
| `verify_komodo_regression.py` | v1.3.0 颜色矩阵口径回归（四模式 / 预设库 / CLI / GUI） | 79 PASS / 0 FAIL |
| `verify_komodo_regression.log` | 同上运行输出 | 79 PASS / 0 FAIL |
| `bench_apply.py` / `bench_worker.py` | 旧版 v1.3.0 与新版 v1.3.1 的 `apply_file` 对照 | 见下 |
| `bench_apply_big.log` | 2.9 GB / 393 帧样本实测 | 见下 |
| `layout_audit.py` | 建立两套界面（离屏），在六档尺寸 × 四步下统计被裁控件 | 0 处 |
| `layout_audit.json` | 审计原始输出（每档的 geo / req / canvas / 滚动条 / 裁切项） | 0 处 |
| `layout_audit.log` | 审计运行摘要 | 0 处 |

合计 **157 项断言，0 失败**（41 + 37 + 79）。

## 性能实测（2.9 GB / 393 帧，`probe.R3D`）

| 场景 | v1.3.0 | v1.3.1 | 变化 |
|---|---|---|---|
| 写矩阵、`sha_list=False` | 2.733 s | 1.816 s | −33.6% |
| 写矩阵、`sha_list=True` | 4.833 s | 4.186 s | −13.4% |
| **GUI 默认路径**（v1.3.0 默认勾 SHA / v1.3.1 默认不勾） | 4.833 s | **1.816 s** | **−62.4%** |

单轮计时；同机同盘。绝对秒数受磁盘缓存影响，**只看两版的比例**。

## 布局审计覆盖

尺寸：`1280x800` / `1120x680` / `880x640` / `760x560` / `1366x700` / `1024x600`；
完整版额外覆盖「高级选项展开」状态，小助手覆盖全部 4 步。
判据：控件 `winfo_width() < winfo_reqwidth()-2` 且不是已设 `wraplength` 的换行标签，计为裁切。
结果：**0 处**；小助手在内容高于可视区时按预期出现滚动条。

> 窗口是映射到桌面外的坐标（`-3000-3000`）测量的，不弹到用户面前、不抢焦点；
> 脚本测完自行 `destroy()`，没有 mainloop、没有常驻进程。

## 复跑

需要一个含 `0x01900012` 的真实样本（`.NEV` / `.R3D` 均可）：

```bash
# 主验证（41 项）
python evidence/v1.3.1-perf-ui/verify_v131.py --src <样本>

# 完整版交互（37 项，需要能建 Tk 的环境）
python evidence/v1.3.1-perf-ui/ui_smoke.py

# v1.3.0 矩阵口径回归（79 项；样本应是 C 源，或先用 plan_matrix 把 0012 改成 C_MAT）
python evidence/v1.3.1-perf-ui/verify_komodo_regression.py --src <C 源样本>

# 旧/新性能对照（可选，需要 v1.3.0 目录在隔壁）
python evidence/v1.3.1-perf-ui/bench_apply.py --src <大样本> --rounds 1

# 布局审计（可选，需要能建 Tk 的环境）
python evidence/v1.3.1-perf-ui/layout_audit.py v1.3.1 > layout_audit.json
python evidence/v1.3.1-perf-ui/layout_audit_summary.py layout_audit.json
```

退出码 `0` = 全部通过；`1` = 有失败项（逐行看 `[FAIL]`）。
所有脚本都会把 `APPDATA` 临时指向临时目录，**不会动你真机上的预设库**。

## 本次运行样本

- `verify_v131.py` / `bench_apply.py`：`DSC_2755.R3D`（15.6 MB，9 帧）与 `probe.R3D`（2.9 GB，393 帧）。
- `verify_komodo_regression.py`：由 `DSC_2755.R3D` 改 `0012 = C_MAT` 得到的构造 C 源（16.4 MB）。
- 样本不在包内（体积原因）；换任意含 `0012` 的样本即可复跑。

## 未覆盖（如实声明）

- **视觉验收**：只测控件几何与字节，不含人对成片的观感判断。
- **NLE 实测**：未在 DaVinci / Premiere 里逐项确认色彩。
- **macOS 真机**：本机 Windows；mac 分支只做了代码级检查。
- **超大分辨率 / 多显示器缩放**：布局审计按逻辑像素测量，未覆盖 125%/150% DPI 缩放下的截图比对。
