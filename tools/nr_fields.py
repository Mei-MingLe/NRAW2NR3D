# -*- coding: utf-8 -*-
"""nr_fields.py — N-RAW / R3D NE 字段字典（本工具唯一的「字段含义」来源）

数据来源（可复核，不靠猜）：
  1) RED R3D SDK 9.3.0 头文件 R3DSDKMetadata.h —— 官方 RMD_* 键名与语义；
  2) 本项目的同域单变量实验（t67/t72/t75/t76 与 2026-11-23 重分析）——
     字段「谁消费 / 改了什么后果」；
  3) N-RAW vs R3D NE 头部结构（每帧 1024 B，21×NRMT 同集同序）。

等级口径：
  【A】读取器实测消费（同域）；
  【B】文件结构/官方元数据（不是画面旋钮）；
  【C】语义未定（不要当结论用）；
  【负】实测不消费。
"""

# ---------------------------------------------------------------------------
# 官方元数据键（R3DSDKMetadata.h）：给字段做「官方名」对照用
# key -> (中文说明, 取值示例/单位)
# ---------------------------------------------------------------------------
OFFICIAL = {
    "redcode":                ("REDCODE 格式字符串", "N-RAW / R3D NE"),
    "sensor_name":            ("传感器名", "NIKON"),
    "camera_model":           ("机型", "NIKON Z 8 / NIKON ZR"),
    "camera_firmware_version": ("机身固件版本", "NIKON Z 8 Ver.04.06"),
    "image_width":            ("图像宽（可见）", "px"),
    "image_height":           ("图像高（可见）", "px"),
    "framerate":              ("帧率", "fps，由 numerator/denominator 算出"),
    "record_framerate":       ("录制帧率", "fps，升格时与 framerate 不同"),
    "iso":                    ("ISO", "整数；AE 素材按相对方式处理"),
    "exposure_time":          ("曝光时间", "秒的倒数形式"),
    "shutter_degrees":        ("快门角度", "度，由曝光时间与帧率算出"),
    "white_balance_kelvin":   ("白平衡色温", "K；AWB 素材取第一帧"),
    "white_balance_tint":     ("白平衡色调", "绿/品红偏移"),
    "exposure_compensation":  ("曝光补偿", "档"),
    "exposure_adjust":        ("曝光微调（IPP2）", "档"),
    "pixel_aspect_ratio":     ("像素宽高比", "1.0 = 方形像素；变形宽银幕后接"),
    "audio_format":           ("音频格式", "0=整数，1=浮点"),
    "sample_size":            ("音频位深", "bit"),
    "samplerate":             ("采样率", "Hz"),
    "channel_mask":           ("声道掩码", "位掩码"),
    "lens_name":              ("镜头名", "NIKKOR Z 24-120mm f/4 S"),
    "lens_brand":             ("镜头品牌", "NIKON"),
    "lens_mount":             ("卡口", "Nikon"),
    "lens_focal_length":      ("焦距", "mm"),
    "lens_focus_distance":    ("对焦距离", "mm；0xFFFFFFFF = 无穷远"),
    "lens_aperture":          ("光圈", "值×10，0xFFFF = 全闭"),
    "lens_aperture_label":    ("光圈的显示串", "f/4"),
    "lens_aperture_units":    ("光圈单位", "0=f 值，1=T 值"),
    "lens_distortion_correction": ("畸变矫正可用性", "0=不可用 1=可用且默认开 2=可用且默认关"),
    "lens_serial_number":     ("镜头序列号", ""),
    "clip_default_color_version": ("片段默认色彩版本", "3 = IPP2；Nikon 素材恒 3"),
    "start_absolute_timecode": ("起始绝对时间码", "HH:MM:SS:FF"),
    "start_edge_timecode":    ("起始边缘时间码", "HH:MM:SS:FF；缺省 01:00:00:00"),
    "flip_horizontal":        ("水平翻转标记", "0/1"),
    "flip_vertical":          ("垂直翻转标记", "0/1"),
}

# ---------------------------------------------------------------------------
# NRMT 字段表：tag -> 说明
#   official: 对应官方 RMD_* 键（无则 None，说明它是 SDK 内部字段）
#   consume : 谁消费（同域实测）
#   effect  : 改它会怎样
#   level   : 等级
#   risk    : safe / caution / danger
# ---------------------------------------------------------------------------
NRMT = {
    0x01100100: dict(name="coded 宽", official="image_width", consume="解码器/容器",
                     effect="改错会让解码几何错位或失败", level="B", risk="danger"),
    0x01100101: dict(name="coded 高", official="image_height", consume="解码器/容器",
                     effect="同上", level="B", risk="danger"),
    0x01100102: dict(name="常量 14", official=None, consume="未观察到画面影响",
                     effect="语义未定，**不要**当位深证据", level="C", risk="caution"),
    0x01100112: dict(name="Exif 方向", official=None, consume="读取器（方向）",
                     effect="1/3/6/8 对应 0/180/90/270，需与 tkhd 同步", level="A", risk="caution"),
    0x0110829A: dict(name="曝光时间（s）", official="exposure_time", consume="元数据",
                     effect="只读，改了不改画面", level="B", risk="safe"),
    0x0110829D: dict(name="帧率", official="framerate", consume="元数据",
                     effect="只读", level="B", risk="safe"),
    0x0110920A: dict(name="录制帧率", official="record_framerate", consume="元数据",
                     effect="只读", level="B", risk="safe"),
    0x01108832: dict(name="ISO", official="iso", consume="解码器（增益曲线）",
                     effect="与 0011/NCDT 可能自相矛盾，改前先核对", level="A", risk="caution"),
    0x01109204: dict(name="常量 0", official=None, consume="未观察到画面影响",
                     effect="语义未定", level="C", risk="safe"),
    0x0110A302: dict(name="两格式同常量", official=None, consume="未观察到画面影响",
                     effect="语义未定", level="C", risk="safe"),
    0x01900005: dict(name="空间/几何分段（4×s32 Q20）", official=None, consume="仅 N-RAW 路径",
                     effect="近全幅空间重映射（~99% 像素变，亮度均值不变）；R3D 路径 bit-identical",
                     level="A", risk="danger"),
    0x01900006: dict(name="tone / 高光（5×f32）", official=None, consume="仅 N-RAW 路径",
                     effect="高光与色调（~93% 像素变，暗部基本不动）", level="A", risk="danger"),
    0x01900008: dict(name="噪声/抖动（2×f32）", official=None, consume="仅 N-RAW 路径",
                     effect="噪声纹理（~96% 像素变，与画面相关性≈0）", level="A", risk="danger"),
    0x01900009: dict(name="白平衡 R/B 增益（2×f32）", official=None, consume="两格式都消费",
                     effect="全幅乘性 R/B 增益，G 反向补偿；两格式恒 1.572266/1.259766",
                     level="A", risk="danger"),
    0x0190000B: dict(name="解码/几何描述符（4×u8）", official=None, consume="两格式都消费",
                     effect="R3D=4,4,4,4 / N-RAW=6,6,4,4；改成对方值→常量场或几何变", level="A",
                     risk="danger"),
    0x01900011: dict(name="全局增益（f32 位型）", official=None, consume="两格式都消费",
                     effect="纯乘性增亮/变暗，随 ISO/色调取不同值；**不是**曲线或中灰标定",
                     level="A", risk="danger"),
    0x01900012: dict(name="相机颜色矩阵（00 + 9×f32）", official=None, consume="两格式都消费",
                     effect="3×3 全局色变换（中性轴同，G/B 串色不同）；写 A 或 D，别写 Q",
                     level="A", risk="caution"),
    0x0190000D: dict(name="常量 15", official=None, consume="未观察到画面影响",
                     effect="语义未定", level="C", risk="safe"),
    0x01900010: dict(name="白平衡 Kelvin", official="white_balance_kelvin", consume="元数据/解码",
                     effect="与 0009 的增益应一致（5260K 案例）", level="A", risk="caution"),
    0x0200523D: dict(name="未消费载荷（65 B）", official=None, consume="**不消费**（bit-identical）",
                     effect="与 0005 分段共变，置零/换体都不改画面", level="负", risk="safe"),
}

# MakerNote（0x02000001）里的子项
MAKER = {
    0x0045: dict(name="几何声明 a,b,W,H（4×u16）", consume="**不消费**（bit-identical）",
                 effect="改前两位不影响画面，别当几何旋钮", level="负", risk="safe"),
    0x003D: dict(name="黑电平声明（1008×4）", consume="Resolve 不消费（改 0/2016 输出不变）",
                 effect="两格式一致，无格式差", level="负", risk="safe"),
}


def level_tag(level):
    return {"A": "[A 消费]", "B": "[B 结构]", "C": "[C 未定]", "负": "[负 不消费]"}.get(level, "[?]")


def describe_nrmt(tag):
    d = NRMT.get(tag)
    if not d:
        return f"{tag:#010x}  未收录（自行确认后再改）"
    off = d.get("official")
    off_s = f"官方键 {off}" if off else "无官方键（SDK 内部字段）"
    return (f"{tag:#010x}  {d['name']}\n"
            f"    {off_s}\n"
            f"    {level_tag(d['level'])}  {d['consume']}\n"
            f"    影响：{d['effect']}")


# ---------------------------------------------------------------------------
# 可编辑字段的格式说明与样例（与 GUI「高级选项」5 个输入框一一对应）
#   样例取自 Z8 N-RAW 样本 VED_3894.NEV 帧 0 的实测值
# ---------------------------------------------------------------------------
EDITABLE = {
    0x0190000B: (5, "00 + 4×u8", "0006060404",
                 "R3D NE 写 0004040404，N-RAW 是 0006060404。改错会让解码塌成常量场。"),
    0x01900011: (7, "00 + 6 B 位型", "000fc128c2f0ce",
                 "全局增益，随 ISO/色调变。不是曲线，别拿它当中灰标定。"),
    0x01900012: (37, "00 + 9×f32（大端）",
                 "003f16c6293ec6d3cfbcdbdf7f3e5cb1113f86a41fbe88e9053c243b3ebe3b8eff3fa18fa8",
                 "相机颜色矩阵。A = 003f14d5fa…；Z8(C) 源写 D = A·B⁻¹·C = 003f11096f…"),
    0x01900009: (9, "00 + 2×f32（R/B 增益）", "00400740003fa580",
                 "白平衡 R/B 增益，两格式恒同值；改它 = 整体偏色。"),
    0x0200523D: (65, "65 B 载荷（非 00 开头）", "（本样本无此字段）",
                 "实测不消费（bit-identical），改它没有画面效果。"),
}

RISK_ZH = {"safe": "低", "caution": "中", "danger": "高"}

# ---------------------------------------------------------------------------
# 颜色矩阵：A/B/C/D 到底是谁的（写在界面与说明里，避免只记字母）
#   真值在 nev2r3d_matrix.py 的 A_MAT / B_MAT / C_MAT
# ---------------------------------------------------------------------------
MATRICES = [
    ("A", "R3D NE 原生矩阵", "ZR 拍 R3D NE 时写进 0012 的矩阵；转 R3D 的目标值"),
    ("B", "N-RAW 矩阵（ZR / Z6III）", "ZR 与 Z6III 的 N-RAW 共用同一组 B"),
    ("C", "N-RAW 矩阵（Z8 / Z5 II）", "Z8 与 Z5 II 的 N-RAW 用同一组 C（2026-11-23 实测逐字节相同）"),
    ("D", "A·B⁻¹·C（Z8 / Z5 II 校准）", "把 C 折算到 R3D 基准上；数值接近 A，但不等同"),
]


def describe_field(tag):
    """「?」按钮用：含义 + 格式 + 实测示例，纯文本。"""
    d = NRMT.get(tag)
    if not d:
        return f"{tag:#010x}  未收录（自行确认后再改）"
    off = d.get("official")
    out = [f"{tag:#010x}  {d['name']}",
           f"官方键：{off}" if off else "官方键：无（SDK 内部字段）",
           f"等级：{level_tag(d['level'])}　消费：{d['consume']}",
           f"风险：{RISK_ZH.get(d['risk'], d['risk'])}",
           f"影响：{d['effect']}"]
    ed = EDITABLE.get(tag)
    if ed:
        ln, struct_desc, sample, note = ed
        out += ["", f"格式：{ln} 字节 = {struct_desc}",
                "      填 16 进制字符串，不加空格，长度必须正好 " + str(ln),
                f"示例：{sample}", f"说明：{note}"]
    return "\n".join(out)


def table_text():
    """给 GUI 弹窗用的纯文本表。"""
    lines = ["NRMT 字段表（每帧 1024 B 头的 21 个 NRMT 之一）",
             "「示例」取自 Z8 N-RAW 样本 VED_3894.NEV 帧 0 的实测值", ""]
    for tag in sorted(NRMT):
        lines.append(describe_nrmt(tag))
        ed = EDITABLE.get(tag)
        if ed:
            ln, struct_desc, sample, note = ed
            lines.append(f"    可编辑：{ln} B = {struct_desc}")
            lines.append(f"    示例：{sample}")
        lines.append("")
    lines.append("MakerNote 0x02000001 子项")
    for tag in sorted(MAKER):
        d = MAKER[tag]
        lines.append(f"  {tag:#06x}  {d['name']}")
        lines.append(f"      {level_tag(d['level'])}  {d['consume']}")
        lines.append(f"      影响：{d['effect']}")
        lines.append("")
    lines.append("MakerNote 0x0045 填法：a,b,W,H 四个十进制；W/H 留空 = 不改。")
    lines.append("  例：6,4 = 只改前两位；6,4,6048,3402 = 连几何一起写。")
    lines.append("")
    lines.append("颜色矩阵：字母对应谁的矩阵")
    for code, name, note in MATRICES:
        lines.append(f"  {code}  {name}")
        lines.append(f"      {note}")
    lines.append("")
    lines.append("官方键对照（R3DSDKMetadata.h，可在 SDK 解码器里直接读到）")
    for k in sorted(OFFICIAL):
        zh, ex = OFFICIAL[k]
        lines.append(f"  {k:26s} {zh}" + (f"（{ex}）" if ex else ""))
    return "\n".join(lines)


if __name__ == "__main__":
    print(table_text())
