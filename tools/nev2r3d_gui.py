# -*- coding: utf-8 -*-
"""nev2r3d_gui.py — NEV→R3D 批量工具（GUI + CLI）

功能：
  1) 批量改后缀（.R3D/.NEV/自定义）
  2) 批量 fourcc NRAW→NR3D
  3) 批量矩阵（auto: D=A·B⁻¹·M_src；A；D；自定义 hex）
  4) 批量方向（视频轨 tkhd 36 B 矩阵：0/90/180/270；可同步 Exif 0x01100112）
  5) 批量自定义 NRMT 字段（000B/0011/0012/0009/0200523D，body hex）

安全：源只读；默认 dry-run；--apply 才写副本；逐帧回读校验。
"""
import argparse, hashlib, io, json, os, queue, shutil, struct, sys, threading
import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk, filedialog, messagebox

# 拖拽：tkinterdnd2 是可选依赖。没装就只是不能拖，其余功能一点不受影响。
try:
    from tkinterdnd2 import TkinterDnD, DND_FILES
    HAVE_DND = True
except Exception:
    TkinterDnD = None
    DND_FILES = None
    HAVE_DND = False

DROP_EXTS = (".nev", ".nef", ".r3d", ".nrd")

try:
    from PIL import Image, ImageTk
    HAVE_PIL = True
except Exception:
    HAVE_PIL = False

try:
    import nev2r3d_matrix as base
except Exception:  # 允许从任意 cwd 运行
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import nev2r3d_matrix as base

try:
    import nr_fields
except Exception:  # 同上
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import nr_fields

try:
    import nr_presets
except Exception:  # 同上
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import nr_presets

# 视频轨 tkhd 36 B 矩阵（4 形态，来自 ZR 固件 4×0x24 表）
ORIENTS = {
    "0": bytes.fromhex("000100000000000000000000" "000000000001000000000000" "000000000000000040000000"),
    "90": bytes.fromhex("00000000ffff000000000000" "000100000000000000000000" "000000000000000040000000"),
    "180": bytes.fromhex("ffff00000000000000000000" "00000000ffff000000000000" "000000000000000040000000"),
    "270": bytes.fromhex("000000000001000000000000" "ffff00000000000000000000" "000000000000000040000000"),
}
EXIF_ORIENT = {"0": 1, "90": 6, "180": 3, "270": 8}

CUSTOM = {0x0190000B: 5, 0x01900011: 7, 0x01900012: 37, 0x01900009: 9, 0x0200523D: 65}
VERSION = "1.3.3"
IS_MAC = sys.platform == "darwin"

# 颜色矩阵口径：直接吃 base 里的表，GUI 不再自己维护一份
# 四项 = 两维的合法组合：【改不改】×【拟合谁】，没有 auto/a/d 那种重复与歧义
MATRIX_MODES = base.MATRIX_MODES
MATRIX_LABEL = {code: label for code, label in MATRIX_MODES}
MATRIX_CODE = {label: code for code, label in MATRIX_MODES}

# 写完后给日志/报告用的人话名（只有自定义分支需要，自动分支由 resolve_target 给 human）
MATRIX_HUMAN = {
    "none": "不改写",
    "unknown": "未识别",
}

# 视频样本条目 fourcc -> 人类可读格式名（与 R3D SDK IdentifyFile 同口径）
FOURCC_NAME = {
    b"NRAW": "N-RAW (.NEV)",
    b"NR3D": "R3D NE (.R3D)",
    b"r3d1": "RED R3D",
}
# 非视频条目，只为把自检信息说清楚
FOURCC_OTHER = {
    b"lpcm": "音频 PCM", b"in24": "音频 PCM24", b"mp4a": "音频 AAC",
    b"tmcd": "时间码轨", b"text": "文本轨",
}


def fit_window_size(sw, sh, max_w, max_h, ratio=0.92, min_w=900, min_h=500):
    """按屏幕可用区算窗口尺寸：永远不超出屏幕，也保留可用的下限。

    单独成函数是为了可断言：1366×768 / 1024×600 这类屏幕曾经因为写死的
    minsize(1280,800) 让窗口比屏幕还高，底部整块控件露不出来。
    """
    w = min(max_w, int(sw * ratio))
    h = min(max_h, int(sh * 0.86))
    w = max(min_w, min(w, sw - 24))
    h = max(min_h, min(h, sh - 70))
    return w, h


def make_root():
    """有 tkinterdnd2 就用它那个 Tk（支持拖拽），否则退回普通 Tk。"""
    if HAVE_DND:
        try:
            return TkinterDnD.Tk()
        except Exception:
            pass
    return tk.Tk()


def collect_dropped(data, root_widget):
    """把拖进来的字符串拆成路径列表，并过滤出素材文件。

    返回 (files, dirs)：文件按扩展名过滤；目录留给调用方决定要不要展开。
    """
    try:
        items = root_widget.tk.splitlist(data)
    except Exception:
        items = [data]
    files, dirs = [], []
    for it in items:
        p = str(it).strip().strip("{}")
        if not p:
            continue
        if os.path.isdir(p):
            dirs.append(p)
        elif os.path.splitext(p)[1].lower() in DROP_EXTS:
            files.append(p)
    return files, dirs


def enable_drop(widget, on_files, on_dirs=None):
    """让某个控件接收文件拖拽；返回是否成功（没装库就 False）。"""
    if not HAVE_DND:
        return False
    try:
        widget.drop_target_register(DND_FILES)
        widget.dnd_bind("<<Drop>>", lambda e: on_files(e))
        return True
    except Exception:
        return False


def _ensure_std_streams():
    """打包成 --windowed 的 exe 后 sys.stdout / sys.stderr 是 None，
    任何 print() 都会抛 AttributeError，直接把程序打死。这里兜一下。
    """
    import io
    if sys.stdout is None:
        sys.stdout = io.StringIO()
    if sys.stderr is None:
        sys.stderr = io.StringIO()


def probe_container(path):
    """读容器，返回视频样本条目的 fourcc 列表。

    这是 R3D SDK `IdentifyFile()` 的等价实现：产物到底是什么格式，
    由文件自己说了算，不看扩展名、不看界面开关。
    """
    size = os.path.getsize(path)
    out = []
    with open(path, "rb") as f:
        boxes = []
        base.walk(f, 0, size, boxes)
        for typ, off, sz, hdr in boxes:
            if typ != b"stsd":
                continue
            f.seek(off + hdr + 4)
            cnt = struct.unpack(">I", f.read(4))[0]
            eoff = off + hdr + 8
            for _ in range(cnt):
                f.seek(eoff)
                eh = f.read(8)
                if len(eh) < 8:
                    break
                esize, etyp = struct.unpack(">I4s", eh)
                if esize < 8:
                    break
                out.append(etyp)
                eoff += esize
    return out


def probe_identity(path):
    """一次 box walk 同时给出 (fourcc 列表, 人话格式名)。

    产物自检原先分别调 fourcc_state() 与 identity_text()，同一个文件要走两遍
    完整 box 树。这里合并成一次，调用方不要再分头扫。
    """
    try:
        fcc = probe_container(path)
    except Exception as e:
        return [], f"无法读取（{e}）"
    if not fcc:
        return [], "未找到视频样本条目"
    video = [c for c in fcc if c in FOURCC_NAME]
    others = [c for c in fcc if c not in FOURCC_NAME]
    if video:
        txt = " + ".join(f"{FOURCC_NAME[c]} [{c.decode('latin1')}]" for c in video)
    else:
        txt = " + ".join(f"未知 [{c.decode('latin1')}]" for c in others) or "无"
    if others:
        txt += "（含 " + "/".join(FOURCC_OTHER.get(c, c.decode('latin1')) for c in others) + "）"
    return fcc, txt


def identity_text(path):
    """'N-RAW (.NEV)' / 'R3D NE (.R3D)' / 未知；非视频轨只作附注。"""
    return probe_identity(path)[1]


def fourcc_state(path):
    """返回 'NRAW' / 'NR3D' / None，用于一致性检查。"""
    fcc, _txt = probe_identity(path)
    return fcc[0].decode("latin1") if fcc else None


def consistency_issue(ext, do_fourcc, actual_fourcc):
    """扩展名与内部 fourcc 不一致时给出说明文本（这是提示，不是错误）。"""
    ext = (ext or "").lower()
    if actual_fourcc is None:
        return None
    if ext == ".r3d" and actual_fourcc == "NRAW":
        return ("后缀 .R3D、内部仍是 N-RAW（fourcc=NRAW）。读取器按 fourcc 走 N-RAW 路径"
                "（等价 SDK IdentifyFile=3），扩展名只影响文件名。若这就是你要的，忽略即可。")
    if ext == ".nev" and actual_fourcc == "NR3D":
        return ("后缀 .NEV、内部是 R3D NE（fourcc=NR3D）。读取器会按 R3D NE 路径走"
                "（IdentifyFile=4）。若这就是你要的，忽略即可。")
    return None

# 主题 token（取自 html-component-library palettes.json：bai / hei / taotu day/night）
THEMES = {
    "bai": dict(bg="#f7f8f9", subtle="#eef1f3", surface="#ffffff", sunken="#e8ecef",
                text="#1b2128", muted="#525d68", faint="#727e89",
                accent="#8fa1b0", accent_hi="#7a8d9e", strong="#31404e", soft="#e6ecf1",
                on="#ffffff", border="#dde3e8", border_hi="#bcc7d0",
                success="#16704a", danger="#b3261e", info="#1a5fb4"),
    "hei": dict(bg="#121417", subtle="#181b1f", surface="#1a1e23", sunken="#0d0f12",
                text="#e7eaee", muted="#a6b0ba", faint="#79838d",
                accent="#8b98a6", accent_hi="#a2aeba", strong="#d5dee7", soft="#262e37",
                on="#14181c", border="#2a3038", border_hi="#3d4650",
                success="#58c98f", danger="#ff8f86", info="#7cb7ff"),
    "taotu": dict(bg="#faf6f2", subtle="#f3ece6", surface="#ffffff", sunken="#ece1d8",
                  text="#241a15", muted="#5e5048", faint="#82736a",
                  accent="#cf8f6d", accent_hi="#c07b56", strong="#94492b", soft="#f3e3d8",
                  on="#ffffff", border="#e8dcd3", border_hi="#cfb9aa",
                  success="#1f7349", danger="#b3261e", info="#1a5fb4"),
    "taotu_night": dict(bg="#17110e", subtle="#1d1612", surface="#211813", sunken="#110c0a",
                        text="#f2e7e0", muted="#c2ada0", faint="#94827a",
                        accent="#d99f7c", accent_hi="#e5b394", strong="#efb795", soft="#33241c",
                        on="#1a110d", border="#382a22", border_hi="#513c31",
                        success="#63d399", danger="#ff9d92", info="#8cc4ff"),
}
THEME_LABELS = [("taotu", "暖色"), ("taotu_night", "暖夜"), ("bai", "素白"), ("hei", "墨黑")]
T = dict(THEMES["taotu"])
CUR_THEME = ["taotu"]


class Marquee(tk.Label):
    """定宽跑马灯：文字超出就循环滚动，短文本直接显示。"""

    def __init__(self, master, px=470, gap="    ·    ", **kw):
        kw.setdefault("anchor", "w")
        super().__init__(master, **kw)
        self._px = px
        self._gap = gap
        self._full = ""
        self._off = 0
        self._job = None
        self.configure(text="")
        # 销毁时取消定时器：否则 after 回调会在窗口没了以后才触发，
        # Tcl 会往 stderr 刷 "invalid command name ..._tick"
        self.bind("<Destroy>", self._on_destroy, add="+")

    def _on_destroy(self, _e=None):
        if self._job:
            try:
                self.after_cancel(self._job)
            except Exception:
                pass
            self._job = None

    def _font(self):
        try:
            return tkfont.Font(font=self.cget("font"))
        except Exception:
            return tkfont.Font()

    def set_text(self, text, fg=None):
        self._full = text or ""
        self._off = 0
        if fg:
            try:
                self.configure(fg=fg)
            except Exception:
                pass
        self._restart()

    def _window(self, off):
        f = self._font()
        px = max(80, self._px)
        s = self._full + self._gap
        n = len(s)
        i = off % n
        out, acc = [], 0
        while acc < px and len(out) < n:
            ch = s[i % n]
            out.append(ch)
            acc += f.measure(ch)
            i += 1
        return "".join(out)

    def _tick(self):
        self._job = None
        if not self._full:
            return
        f = self._font()
        if f.measure(self._full) <= self._px:
            self.configure(text=self._full)
            return
        self.configure(text=self._window(self._off))
        self._off = (self._off + 1) % (len(self._full) + len(self._gap))
        self._job = self.after(95, self._tick)

    def _restart(self):
        if self._job:
            try:
                self.after_cancel(self._job)
            except Exception:
                pass
            self._job = None
        self._job = self.after(40, self._tick)


def set_theme(name):
    if name not in THEMES:
        return
    CUR_THEME[0] = name
    T.clear()
    T.update(THEMES[name])
    T["log_bg"] = T["text"] if name in ("taotu", "bai") else T["sunken"]
    T["log_fg"] = T["bg"] if name in ("taotu", "bai") else T["text"]


set_theme("taotu")



def _children(f, start, end):
    out = []
    off = start
    while off + 8 <= end:
        r = base.read_box(f, off, end)
        if r is None:
            break
        size, typ, hdr = r
        out.append((typ, off, size, hdr))
        off += size
    return out


def find_video_tkhd(f, size):
    """返回视频轨 tkhd 的 (matrix_off, version)，找不到返回 None。"""
    for typ, off, sz, hdr in _children(f, 0, size):
        if typ != b"moov":
            continue
        for t2, o2, s2, h2 in _children(f, off + hdr, off + sz):
            if t2 != b"trak":
                continue
            kids = _children(f, o2 + h2, o2 + s2)
            handler = None
            tkhd = None
            for t3, o3, s3, h3 in kids:
                if t3 == b"tkhd":
                    tkhd = (o3, s3, h3)
                if t3 == b"mdia":
                    for t4, o4, s4, h4 in _children(f, o3 + h3, o3 + s3):
                        if t4 == b"hdlr":
                            f.seek(o4 + h4 + 8)
                            handler = f.read(4)
            if handler == b"vide" and tkhd:
                o3, s3, h3 = tkhd
                f.seek(o3 + h3)
                ver = f.read(4)[0]
                mat = o3 + h3 + (52 if ver == 1 else 40)
                return mat, ver
    return None


def tkhd_angle(f, size):
    mt = find_video_tkhd(f, size)
    if not mt:
        return None
    f.seek(mt[0])
    mat = f.read(36)
    for k, v in ORIENTS.items():
        if mat == v:
            return k
    return "custom"


def find_embedded_jpeg(path, max_scan=8 << 20):
    """在文件头扫描内嵌 JPEG，返回 (面积, PIL Image, 字节数) 最大的可用者。"""
    if not HAVE_PIL:
        return None
    with open(path, "rb") as fp:
        data = fp.read(max_scan)
    best = None
    i = 0
    while True:
        i = data.find(b"\xff\xd8\xff", i)
        if i < 0:
            break
        j = data.find(b"\xff\xd9", i + 3)
        if j < 0:
            break
        blob = data[i:j + 2]
        try:
            im = Image.open(io.BytesIO(blob))
            im.load()
            area = im.width * im.height
            if best is None or area > best[0]:
                best = (area, im.copy(), len(blob))
        except Exception:
            pass
        i = j + 2
    return best


def wheel_units(event, lines_per_notch=3):
    """滚轮增量换算：Windows 是 ±120/格，macOS 是 ±1（触控板更细）。"""
    d = getattr(event, "delta", 0) or 0
    if IS_MAC:
        step = int(d) if abs(d) >= 1 else (1 if d > 0 else -1)
        return -step if step else 0
    n = int(d / 120)
    if n == 0:
        n = 1 if d > 0 else -1
    return -n * lines_per_notch

def recycle_path(path):
    """移入回收站（可恢复）；失败返回 False。Windows=回收站，macOS=废纸篓。"""
    if IS_MAC:
        # Finder 删除 = 进废纸篓，可恢复；不走 shutil（那是永久删除）
        try:
            import subprocess
            esc = path.replace("\\", "\\\\").replace('"', '\\"')
            script = f'tell application "Finder" to delete POSIX file "{esc}"'
            r = subprocess.run(["osascript", "-e", script],
                               capture_output=True, timeout=30)
            return r.returncode == 0
        except Exception:
            return False
    try:
        import ctypes
        from ctypes import wintypes

        class SHFILEOPSTRUCTW(ctypes.Structure):
            _fields_ = [("hwnd", wintypes.HWND), ("wFunc", wintypes.UINT), ("pFrom", wintypes.LPCWSTR),
                        ("pTo", wintypes.LPCWSTR), ("fFlags", ctypes.c_uint16),
                        ("fAnyOperationsAborted", wintypes.BOOL), ("hNameMappings", ctypes.c_void_p),
                        ("lpszProgressTitle", wintypes.LPCWSTR)]

        FO_DELETE = 3
        FOF_ALLOWUNDO, FOF_NOCONFIRMATION, FOF_SILENT, FOF_NOERRORUI = 0x40, 0x10, 0x4, 0x400
        op = SHFILEOPSTRUCTW()
        op.wFunc = FO_DELETE
        op.pFrom = path + "\0"
        op.pTo = None
        op.fFlags = FOF_ALLOWUNDO | FOF_NOCONFIRMATION | FOF_SILENT | FOF_NOERRORUI
        rc = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
        return rc == 0
    except Exception:
        return False


def tag_offsets(f, offs, tag, body_len):
    """逐帧找 tag，返回 body 绝对偏移列表（校验长度）。"""
    out = []
    for off in offs:
        f.seek(off)
        hdr = f.read(1024)
        q = 0
        while True:
            q = hdr.find(b"NRMT", q)
            if q < 8:
                break
            sz = struct.unpack(">I", hdr[q-4:q])[0]
            if not (12 <= sz <= 700):
                q += 4
                continue
            if struct.unpack(">I", hdr[q+4:q+8])[0] == tag:
                if sz - 12 != body_len:
                    raise RuntimeError(f"tag {tag:#x} body {sz-12} != {body_len}")
                out.append(off + q + 8)
                break
            q += 4
    return out


def read_0012(f, offs):
    f.seek(offs[0])
    hdr = f.read(1024)
    r = base.find_0012(hdr)
    if r is None or r[1] != 37:
        return None
    return hdr[r[0]:r[0] + 37]


def fit_body(f, offs, mode):
    """按拟合模式 + 当前文件帧 0 的 0012，返回 (37B body, label, human)。

    只看两件事：模式（拟合谁）+ 源矩阵档位（B/C/A）。
    label  机器可读，形如 "komodo/C"；human 说人话，不暴露 A/B/C/D。
    源不认识时返回 (None, 原因, 原因)，由调用方决定报错文案。
    """
    cur = read_0012(f, offs)
    if cur is None:
        return None, "no0012", "这个文件没有 0x01900012 字段"
    M = [[struct.unpack(">f", cur[1+4*(i*3+j):5+4*(i*3+j)])[0] for j in range(3)]
         for i in range(3)]
    k = base.src_kind(M)
    if k is None:
        return None, "unknown", "源矩阵不认识 —— 只能用自定义"
    t = base.FIT_TARGETS[mode]
    return base.ser_mat(t["mats"][k]), f"{mode}/{k}", f"{t['title']} —— {t['notes'][k]}"


# 源矩阵档位缓存：状态栏回显每次点击/换模式都要重算一遍，
# 同一个文件反复 open+walk 会把界面拖卡（多选上百个时尤其明显）。
# 键带 mtime/size，文件被替换后自动失效。
_SRC_KIND_CACHE = {}


def _cached_src_kind(path):
    """返回 'A'/'B'/'C'；源矩阵不认识返回 None；读不了返回 False。

    区分「不认识」和「读不了」是为了状态栏不说错话：文件被删/占用时
    应提示读不到帧头，而不是「源矩阵不认识，只能用自定义」。
    """
    try:
        st = os.stat(path)
        key = (os.path.abspath(path), st.st_mtime_ns, st.st_size)
    except Exception:
        key = (os.path.abspath(path), 0, 0)
    if key in _SRC_KIND_CACHE:
        return _SRC_KIND_CACHE[key]
    try:
        k = base.src_kind(path)
    except Exception:
        k = False
    if len(_SRC_KIND_CACHE) > 4000:
        _SRC_KIND_CACHE.clear()
    _SRC_KIND_CACHE[key] = k
    return k


def predict_matrix(path, mode, preset=None):
    """预测某素材在给定模式下会写入什么（只读帧 0 头，不写盘）。

    返回 (short, human)。读不到就返回 (None, 原因)，调用方负责降级显示，不要抛。
    custom 模式给 preset（预设字典）才有意义；不给就是「还没选预设」。
    """
    if mode == "none":
        return "none", "不改写"
    if mode == "custom":
        if not preset:
            return "custom", "自定义 —— 还没选预设"
        nm = preset.get("name") or "未命名"
        note = preset.get("note") or ("内置预设" if preset.get("builtin") else "自定义预设")
        return "custom", f"自定义 —— {nm}（{note}）"
    try:
        k = _cached_src_kind(path)
    except Exception as e:
        return None, f"读不到帧头（{type(e).__name__}）"
    if k is False:
        return None, "读不到帧头（文件不可读或已被移动）"
    if k is None:
        return "?", "源矩阵不认识 —— 只能用自定义"
    t = base.FIT_TARGETS[mode]
    return k, f"{t['title']} —— {t['notes'][k]}"


# 预设下拉的「手动填」哨兵项：选它才显示 37B hex 行（与预设互斥，不是优先级）
MANUAL_PRESET = "（手动填 37B hex…）"

_BRANCH_SHORT = {
    "B": "ZR/Z63 那套",
    "C": "Z8/Z9/Z5II 那套",
    "A": "R3D 原生（A）",
    "none": "不改写",
    "custom": "自定义",
    "?": "未识别",
}


class Opts:
    def __init__(self):
        self.ext = ".R3D"
        self.do_fourcc = True
        self.matrix_mode = "r3dne"     # none/r3dne/komodo/custom
        self.matrix_hex = ""
        self.matrix_preset = ""        # custom 模式下用哪个预设（id 或名称）
        self.matrix_body = ""          # 预设的 37B body hex；有它就不必再按名字查库
                                       # （目录里临时读到的矩阵不在库里，只能这样带）
        self.orient = "keep"           # keep/0/90/180/270
        self.sync_exif = False
        self.custom = {}               # tag(int) -> bytes
        self.overwrite = False
        self.rename = "{stem}"          # {stem} {ext}
        self.prefix = ""
        self.name_suffix = ""
        self.maker45 = None            # (a,b,W,H) 前两位/几何
        self.sha_list = False
        self.delete_originals = False
        self.on_exists = "unique"      # unique: 重名加 -1/-2…；error: 报错；overwrite 由 overwrite 控制
        self.cancel = False


def plan_maker45(f, offs, vals):
    """在 MakerNote 0x02000001 里找到 0x0045（type3,count4），改 4×u16（小端）。"""
    changes = []
    for off in offs:
        f.seek(off)
        hdr = f.read(1024)
        q = 0
        body = None
        blen = 0
        while True:
            q = hdr.find(b"NRMT", q)
            if q < 8:
                break
            sz = struct.unpack(">I", hdr[q-4:q])[0]
            if not (12 <= sz <= 700):
                q += 4
                continue
            if struct.unpack(">I", hdr[q+4:q+8])[0] == 0x02000001:
                body, blen = q + 8, sz - 12
                break
            q += 4
        if body is None:
            raise RuntimeError("MakerNote 0x02000001 not found")
        p = body + 3  # 00 'II' + entries
        end = body + blen
        found = False
        while p + 8 <= end:
            eid = struct.unpack("<H", hdr[p:p+2])[0]
            etype = struct.unpack("<H", hdr[p+2:p+4])[0]
            cnt = struct.unpack("<I", hdr[p+4:p+8])[0]
            tsize = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 7: 1, 9: 4, 10: 8}.get(etype, 1)
            size = tsize * cnt
            if eid == 0x0045 and etype == 3 and cnt == 4:
                for i, v in enumerate(vals):
                    if v is None:
                        continue
                    for j in range(2):
                        idx = p + 8 + 2 * i + j
                        nb = (v >> (8 * j)) & 0xFF
                        if hdr[idx] != nb:
                            changes.append((off + idx, nb))
                found = True
                break
            p += 8 + size
        if not found:
            raise RuntimeError("MakerNote 0x0045 (type3,count4) not found")
    return changes


def plan_file(src, opts):
    size = os.path.getsize(src)
    changes = []
    with open(src, "rb") as f:
        offs, ss, cnt = base.sample_offsets(f)
        fcc = base.stsd_nraw_entries(f, size)
        rec = {"src": src, "frames": cnt, "sample_size": ss, "nraw_entries": len(fcc)}
        if opts.do_fourcc and fcc:
            changes += [(e + 6, ord("3")) for e in fcc]
            changes += [(e + 7, ord("D")) for e in fcc]
        if opts.matrix_mode != "none":
            if opts.matrix_mode == "custom":
                name = opts.matrix_preset
                if opts.matrix_body:
                    hexstr = opts.matrix_body
                elif name:
                    it = nr_presets.find(name)
                    if it is None:
                        raise RuntimeError(f"找不到预设「{name}」")
                    hexstr = it["body"]
                else:
                    hexstr = opts.matrix_hex
                body = bytes.fromhex(hexstr or "")
                if len(body) != 37 or body[0] != 0:
                    raise RuntimeError("矩阵必须是 37 B 且以 00 开头的 hex")
                label = f"custom/{name}" if name else "custom"
                human = f"自定义 —— {name}" if name else "自定义 hex"
            else:
                body, label, human = fit_body(f, offs, opts.matrix_mode)
                if body is None:
                    raise RuntimeError(f"{human}")
            for o in tag_offsets(f, offs, 0x01900012, 37):
                f.seek(o)
                old = f.read(37)
                changes += [(o + i, body[i]) for i in range(37) if old[i] != body[i]]
            rec["matrix_label"] = label
            rec["matrix_name"] = MATRIX_HUMAN.get(label, human)
            rec["matrix_body"] = body.hex()
        if opts.orient != "keep":
            mt = find_video_tkhd(f, size)
            if not mt:
                raise RuntimeError("找不到视频轨 tkhd")
            moff, ver = mt
            mat = ORIENTS[opts.orient]
            f.seek(moff)
            old = f.read(36)
            changes += [(moff + i, mat[i]) for i in range(36) if old[i] != mat[i]]
            rec["tkhd_matrix"] = opts.orient
            if opts.sync_exif:
                val = EXIF_ORIENT[opts.orient]
                for o in tag_offsets(f, offs, 0x01100112, 3):
                    body = b"\x00" + struct.pack(">H", val)
                    f.seek(o)
                    old = f.read(3)
                    changes += [(o + i, body[i]) for i in range(3) if old[i] != body[i]]
                rec["exif_orient"] = val
        for tag, body in opts.custom.items():
            for o in tag_offsets(f, offs, tag, len(body)):
                f.seek(o)
                old = f.read(len(body))
                changes += [(o + i, body[i]) for i in range(len(body)) if old[i] != body[i]]
            rec[f"custom_{tag:#x}"] = body.hex()
        if opts.maker45:
            changes += plan_maker45(f, offs, opts.maker45)
            rec["maker45"] = list(opts.maker45)
    rec["changes"] = len(changes)
    rec["plan"] = changes
    return rec


def unique_path(dst):
    """重名时加 -1/-2…，永不静默覆盖、也永不因为重名把结果丢掉。"""
    if not os.path.exists(dst):
        return dst
    root, ext = os.path.splitext(dst)
    for i in range(1, 1000):
        cand = f"{root}-{i}{ext}"
        if not os.path.exists(cand):
            return cand
    raise RuntimeError(f"重名过多，无法生成唯一文件名：{dst}")


def matrix_tag(src, opts):
    """给输出文件名用的矩阵短标签（安全字符，不含 / \\ : * ? " < > |）。"""
    if opts.matrix_mode == "none":
        return "原矩阵"
    if opts.matrix_mode == "custom":
        nm = (getattr(opts, "matrix_preset", "") or "").strip()
        if nm:
            tag = nm
        elif getattr(opts, "matrix_body", "") or (opts.matrix_hex or "").strip():
            tag = "自定义hex"
        else:
            tag = "自定义"
    else:
        # 文件名里的标签要短，别把「还原 R3D NE」整句塞进去
        tag = {"r3dne": "R3DNE", "komodo": "Komodo"}.get(
            opts.matrix_mode, opts.matrix_mode)
    # 去掉文件名里不能用的字符，压掉多余空格
    for ch in '/\\:*?"<>|':
        tag = tag.replace(ch, "")
    tag = "_".join(tag.split())
    return tag[:40] or "矩阵"


def fill_name_tpl(tpl, stem, mtag):
    """按模板生成文件名主体。

    用 str.replace 而不是 str.format：format 遇到用户写的未知占位符会抛 KeyError，
    一个笔误就让整批转换失败，不值当。这里未知占位原样保留，随后清掉非法字符。
    """
    out = (tpl or "{stem}").replace("{stem}", stem).replace("{matrix}", mtag)
    for ch in '/\\:*?"<>|':
        out = out.replace(ch, "")
    out = out.strip()
    return out or stem


def apply_file(src, out_dir, opts, progress=None):
    size = os.path.getsize(src)
    stem = os.path.splitext(os.path.basename(src))[0]
    ext = opts.ext if opts.ext.startswith(".") else "." + opts.ext
    nb = fill_name_tpl(opts.rename or "{stem}", stem, matrix_tag(src, opts))
    dst = os.path.join(out_dir, f"{opts.prefix}{nb}{opts.name_suffix}{ext}")
    if os.path.abspath(dst) == os.path.abspath(src):
        raise RuntimeError("输出与源相同，拒绝")
    renamed_from = None
    if os.path.exists(dst) and not opts.overwrite:
        if getattr(opts, "on_exists", "unique") == "unique":
            renamed_from = dst
            dst = unique_path(dst)
        else:
            raise RuntimeError(f"输出已存在：{os.path.basename(dst)}（未勾选覆盖）")
    rec = plan_file(src, opts)
    shutil.copyfile(src, dst)
    with open(dst, "r+b") as f:
        # 逐字节 seek/write 每帧要 37 次系统调用；按连续块合并后每帧 1 次。
        base.apply_patches(f, rec["plan"])
    # 校验：fourcc + 各目标字段
    with open(dst, "rb") as f:
        size2 = os.path.getsize(dst)
        offs, ss, cnt = base.sample_offsets(f)
        fcc = base.stsd_nraw_entries(f, size2)
        bad = 0
        if opts.do_fourcc and fcc:
            bad += len(fcc)
        if opts.matrix_mode != "none":
            body = bytes.fromhex(rec["matrix_body"])
            for o in tag_offsets(f, offs, 0x01900012, 37):
                f.seek(o)
                if f.read(37) != body:
                    bad += 1
        if opts.orient != "keep":
            mt = find_video_tkhd(f, size2)
            if not mt:
                bad += 1
            else:
                f.seek(mt[0])
                if f.read(36) != ORIENTS[opts.orient]:
                    bad += 1
            if opts.sync_exif:
                for o in tag_offsets(f, offs, 0x01100112, 3):
                    f.seek(o)
                    if struct.unpack(">H", f.read(3)[1:3])[0] != EXIF_ORIENT[opts.orient]:
                        bad += 1
        for tag, body in opts.custom.items():
            for o in tag_offsets(f, offs, tag, len(body)):
                f.seek(o)
                if f.read(len(body)) != body:
                    bad += 1
        if opts.maker45:
            if plan_maker45(f, offs, opts.maker45):
                bad += 1
    rec["dst"] = dst
    if renamed_from:
        rec["renamed_from"] = os.path.basename(renamed_from)
    # 产物自检：不看开关，直接读文件自述的格式（等价 SDK IdentifyFile）
    # 一次 box walk 同时拿 fourcc 与格式说明（原先要走两遍）
    _fcc_out, _ident = probe_identity(dst)
    actual = _fcc_out[0].decode("latin1") if _fcc_out else None
    rec["fourcc_out"] = actual
    rec["identity"] = _ident
    expect = "NR3D" if opts.do_fourcc else "NRAW"
    if actual and actual != expect:
        bad += 1
    warn = consistency_issue(ext, opts.do_fourcc, actual)
    rec["warning"] = warn
    rec["verify_bad"] = bad
    # SHA 默认不算：只有要导出 SHA256SUMS 时才读一遍全文件。
    # 原来无条件 hashlib.sha256(open(dst).read()) —— 大素材白烧一次全文件 IO，
    # 还把整个产物读进内存（GB 级会换页/OOM）。现在按开关走，且用 4MB 分块恒定内存。
    if getattr(opts, "sha_list", False):
        _h = hashlib.sha256()
        with open(dst, "rb") as _f:
            for _chunk in iter(lambda: _f.read(4 << 20), b""):
                _h.update(_chunk)
        rec["sha256_dst"] = _h.hexdigest()
    else:
        rec["sha256_dst"] = ""
    if bad:
        raise RuntimeError(f"校验失败 bad={bad}（期望 {expect}，实际 {actual}）: {dst}")
    if progress:
        progress()
    return rec


F_UI = "PingFang SC" if sys.platform == "darwin" else "Segoe UI"
F_MONO = "Menlo" if sys.platform == "darwin" else "Consolas"


def resolve_fonts(root):
    """优先 HarmonyOS Sans SC；等宽优先 Cascadia Mono。"""
    global F_UI, F_MONO
    try:
        fam = set(tkfont.families(root))
    except Exception:
        return
    ui_chain = (("PingFang SC", "Hiragino Sans GB", "Heiti SC", "Helvetica Neue", "Arial Unicode MS")
                if IS_MAC else
                ("HarmonyOS Sans SC", "Microsoft YaHei UI", "Microsoft YaHei", "Segoe UI"))
    mono_chain = (("SF Mono", "Menlo", "Monaco") if IS_MAC
                  else ("Cascadia Mono", "Consolas"))
    for c in ui_chain:
        if c in fam:
            F_UI = c
            break
    for c in mono_chain:
        if c in fam:
            F_MONO = c
            break
    # 兜底：目标字体不存在时退回 Tk 默认族，避免整窗字体错乱
    if F_UI not in fam:
        try:
            F_UI = tkfont.nametofont("TkDefaultFont", root=root).actual("family")
        except Exception:
            pass
    if F_MONO not in fam:
        try:
            F_MONO = tkfont.nametofont("TkFixedFont", root=root).actual("family")
        except Exception:
            pass


# ---------------- GUI ----------------
class App:
    def __init__(self, root):
        self.root = root
        root.title("NEV → R3D 批量工具（NRAW2NR3D）")
        self.files = []
        self.q = queue.Queue()
        resolve_fonts(root)
        self._style()
        self._build_v3()
        self._setup_dnd()
        self._poll_job = self.root.after(120, self._poll)
        self.root.bind("<Destroy>", self._on_root_destroy, add="+")

    def _on_root_destroy(self, e=None):
        """窗口销毁前撤掉轮询定时器，避免退出时刷 Tcl 报错。"""
        if e is not None and getattr(e, "widget", None) is not self.root:
            return
        try:
            self.root.after_cancel(self._poll_job)
        except Exception:
            pass

    def _style(self):
        root = self.root
        root.configure(bg=T["bg"])
        root.title("NRAW → NR3D 批量工具")
        if not getattr(self, "_style_geo", False):
            # 默认最多 1600×1200；但不允许大过屏幕可用区（1366×768 笔记本上
            # 旧的固定 minsize(1280,800) 会让窗口比屏幕还高，底部日志被切掉）。
            sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
            w, h = fit_window_size(sw, sh, 1600, 1200)
            x = max(0, (sw - w) // 2)
            y = max(0, min((sh - h) // 3, sh - h - 48))
            root.geometry(f"{w}x{h}+{x}+{y}")
            root.minsize(min(1120, w), min(680, h))
            self._style_geo = True
        # 统一命名字体：没有显式指定字体的控件也跟主字体走
        for name, fam, sz in (("TkDefaultFont", F_UI, 10), ("TkTextFont", F_UI, 10),
                              ("TkMenuFont", F_UI, 10), ("TkHeadingFont", F_UI, 10, ),
                              ("TkFixedFont", F_MONO, 10)):
            try:
                tkfont.nametofont(name, root=root).configure(family=fam, size=sz)
            except Exception:
                pass

        # 统一 ttk 控件的字体与内边距（不改主题，避免观感突变）
        st = ttk.Style(root)
        base = 10
        st.configure("TButton", font=(F_UI, base), padding=(12, 6))
        st.configure("TCombobox", font=(F_UI, base), padding=(6, 4))
        st.configure("TEntry", font=(F_UI, base), padding=(6, 6))
        st.configure("TCheckbutton", font=(F_UI, base), padding=(2, 2))
        st.configure("Accent.TButton", font=(F_UI, base, "bold"), padding=(16, 7))
        st.configure("TScrollbar", arrowsize=14)

        # 选中色统一成主题色 —— 不配的话 Windows 会甩一个系统蓝（#0078D7）出来，
        # 点一下输入框再失焦尤其中，看着像「莫名其妙被选中」。
        for _pat in ("*Entry", "*Text", "*Listbox", "*TCombobox*Listbox"):
            root.option_add(_pat + ".selectBackground", T["strong"])
            root.option_add(_pat + ".selectForeground", T["on"])
            root.option_add(_pat + ".inactiveselectbackground", T["soft"])
        root.option_add("*Entry.background", T["surface"])
        root.option_add("*Entry.foreground", T["text"])
        root.option_add("*Entry.insertBackground", T["text"])
        root.option_add("*TCombobox*Listbox.background", T["surface"])
        root.option_add("*TCombobox*Listbox.foreground", T["text"])
        # 点过的输入框别再留一块「已选中」的底色
        root.option_add("*Entry.exportselection", False)
        root.option_add("*Text.exportselection", False)
        st = ttk.Style(root)
        try:
            st.theme_use("clam")
        except Exception:
            pass
        f = (F_UI, 11)
        st.configure(".", background=T["bg"], foreground=T["text"], font=f)
        st.configure("TFrame", background=T["bg"])
        st.configure("Title.TLabel", background=T["bg"], foreground=T["text"], font=(F_UI, 19, "bold"))
        st.configure("Sub.TLabel", background=T["bg"], foreground=T["muted"], font=(F_UI, 10))
        st.configure("TButton", background=T["surface"], foreground=T["text"], bordercolor=T["border"],
                     lightcolor=T["surface"], darkcolor=T["surface"], padding=(10, 5), relief="flat",
                     focuscolor=T["surface"])   # 焦点框与底色同色 = 点完不留蓝边
        st.map("TButton", background=[("active", T["subtle"])],
               bordercolor=[("active", T["border_hi"])],
               focuscolor=[("focus", T["surface"])])
        for _sty in ("TEntry", "TCombobox"):
            st.configure(_sty, selectbackground=T["strong"], selectforeground=T["on"],
                         fieldbackground=T["surface"], background=T["surface"],
                         insertcolor=T["text"])
        st.map("TEntry", fieldbackground=[("readonly", T["subtle"])])
        st.map("TCombobox", fieldbackground=[("readonly", T["surface"])],
               selectbackground=[("readonly", T["surface"])],
               selectforeground=[("readonly", T["text"])])
        st.configure("Accent.TButton", background=T["strong"], foreground="#ffffff", bordercolor=T["strong"])
        st.map("Accent.TButton", background=[("active", T["accent_hi"])], bordercolor=[("active", T["accent_hi"])])
        # 注意：以上/以下所有 configure 必须放在 theme_use("clam") 之后，
        # 否则主题切换会把整张样式表重置掉（Mini/Ghost 会退回默认扁平按钮）。
        st.configure("Ghost.TButton", font=(F_UI, base), padding=(9, 4),
                     background=T["surface"], foreground=T["text"], relief="flat", borderwidth=0)
        st.map("Ghost.TButton", background=[("active", T["subtle"])])
        # 小号实心按钮：行内的「另存为 / 管理 / 3×3 手填」，必须看得出能点
        st.configure("Mini.TButton", font=(F_UI, 9), padding=(9, 4),
                     background=T["subtle"], foreground=T["text"],
                     bordercolor=T["border_hi"], lightcolor=T["surface"],
                     darkcolor=T["border"], relief="raised", borderwidth=1)
        st.map("Mini.TButton",
               background=[("active", T["soft"]), ("pressed", T["soft"])],
               bordercolor=[("active", T["strong"]), ("pressed", T["strong"])],
               relief=[("pressed", "sunken")])
        st.configure("Ghost.TButton", background=T["surface"], foreground=T["muted"], bordercolor=T["surface"])
        st.map("Ghost.TButton", background=[("active", T["subtle"])])
        st.configure("TCheckbutton", background=T["surface"], foreground=T["text"], font=f)
        st.map("TCheckbutton", background=[("active", T["surface"])])
        st.configure("TCombobox", fieldbackground=T["surface"], background=T["surface"],
                     bordercolor=T["border"], arrowcolor=T["text"], padding=4)
        st.map("TCombobox", fieldbackground=[("readonly", T["surface"])])
        st.configure("TEntry", fieldbackground=T["surface"], bordercolor=T["border"], padding=4)
        st.configure("TProgressbar", troughcolor=T["sunken"], background=T["strong"], bordercolor=T["sunken"])

    def switch_theme(self, name):
        """原地热切换：只改颜色，不销毁控件（保留几何/选择/滚动/焦点）。"""
        if name == CUR_THEME[0]:
            return
        old = dict(T)
        set_theme(name)
        new = dict(T)
        bg_keys = ["bg", "surface", "subtle", "sunken", "strong", "soft",
                   "border", "border_hi", "danger", "success", "info"]
        fg_keys = ["text", "muted", "faint", "on", "strong", "danger", "success", "info"]
        bmap = {old[k].lower(): new.get(k, old[k]) for k in bg_keys if old.get(k)}
        fmap = {old[k].lower(): new.get(k, old[k]) for k in fg_keys if old.get(k)}

        def walk(w):
            for opt in ("bg", "highlightbackground", "highlightcolor", "activebackground",
                        "selectcolor", "troughcolor"):
                try:
                    c = w.cget(opt)
                except Exception:
                    continue
                if isinstance(c, str) and c.lower() in bmap:
                    try:
                        w.configure(**{opt: bmap[c.lower()]})
                    except Exception:
                        pass
            for opt in ("fg", "activeforeground", "insertbackground"):
                try:
                    c = w.cget(opt)
                except Exception:
                    continue
                if isinstance(c, str) and c.lower() in fmap:
                    try:
                        w.configure(**{opt: fmap[c.lower()]})
                    except Exception:
                        pass
            for ch in w.winfo_children():
                walk(ch)

        walk(self.root)
        self.root.configure(bg=T["bg"])
        try:
            self.log.configure(bg=T["log_bg"], fg=T["log_fg"], insertbackground=T["log_fg"])
        except Exception:
            pass
        self._style()
        for b, key in getattr(self, "_theme_btns", []):
            act = CUR_THEME[0] == key
            b.configure(bg=T["strong"] if act else T["surface"],
                        fg=T["on"] if act else T["text"],
                        activebackground=T["soft"], activeforeground=T["text"],
                        highlightbackground=T["border"])
        if hasattr(self, "orient_hint"):
            self.set_orient(self.orient.get())
        self._paint_selection()

    def _build_v3(self):
        root = self.root
        root.columnconfigure(0, weight=1)
        # 两行都给权重：窗口变矮时正文与日志一起让位，而不是把日志整块挤出屏幕
        root.rowconfigure(1, weight=3)
        root.rowconfigure(3, weight=2)

        hdr = tk.Frame(root, bg=T["bg"])
        hdr.grid(row=0, column=0, sticky="ew", padx=18, pady=(14, 6))
        tk.Frame(hdr, bg=T["strong"], width=4).pack(side="left", fill="y", padx=(0, 12))
        tt = tk.Frame(hdr, bg=T["bg"]); tt.pack(side="left", fill="x", expand=True)
        tk.Label(tt, text="NRAW → NR3D 批量工具", bg=T["bg"], fg=T["text"],
                 font=(F_UI, 19, "bold")).pack(anchor="w")
        tk.Label(tt, text=f"ZR Ver.01.01 格式标识改写 · 源只读 · 逐帧校验 · 同域口径 · v{VERSION}",
                 bg=T["bg"], fg=T["muted"], font=(F_UI, 10)).pack(anchor="w")
        tb = tk.Frame(hdr, bg=T["bg"]); tb.pack(side="right")
        self._theme_btns = []
        for key, label in THEME_LABELS:
            act = CUR_THEME[0] == key
            b = tk.Button(tb, text=label, command=lambda k=key: self.switch_theme(k),
                          bg=T["strong"] if act else T["surface"], fg=T["on"] if act else T["text"],
                          activebackground=T["soft"], activeforeground=T["text"],
                          relief="flat", bd=0, padx=10, pady=4, font=(F_UI, 10),
                          highlightthickness=1, highlightbackground=T["border"])
            b.pack(side="left", padx=3)
            self._theme_btns.append((b, key))

        body = tk.Frame(root, bg=T["bg"])
        body.grid(row=1, column=0, sticky="nsew", padx=14)
        body.columnconfigure(0, weight=5)
        body.columnconfigure(1, weight=6)
        body.rowconfigure(0, weight=1)

        def card(parent, title, row, col, sticky="nsew", scroll=False):
            cf = tk.Frame(parent, bg=T["surface"], highlightbackground=T["border"], highlightthickness=1)
            cf.grid(row=row, column=col, sticky=sticky, padx=4, pady=4)
            h = tk.Frame(cf, bg=T["surface"]); h.pack(fill="x", padx=14, pady=(10, 0))
            tk.Label(h, text=title, bg=T["surface"], fg=T["text"],
                     font=(F_UI, 11, "bold")).pack(side="left")
            tk.Frame(cf, bg=T["border"], height=1).pack(fill="x", padx=14, pady=(7, 8))
            if not scroll:
                bf = tk.Frame(cf, bg=T["surface"])
                bf.pack(fill="both", expand=True, padx=14, pady=(0, 10))
                return bf

            # 可滚动内容区：内容超出时才出现滚动条，绝不裁掉控件
            holder = tk.Frame(cf, bg=T["surface"])
            holder.pack(fill="both", expand=True, padx=(14, 6), pady=(0, 10))
            cv = tk.Canvas(holder, bg=T["surface"], highlightthickness=0, bd=0)
            sb = ttk.Scrollbar(holder, orient="vertical", command=cv.yview)
            cv.configure(yscrollcommand=sb.set)
            cv.pack(side="left", fill="both", expand=True)
            bf = tk.Frame(cv, bg=T["surface"])
            win = cv.create_window((0, 0), window=bf, anchor="nw")

            def _sync(_e=None):
                cv.configure(scrollregion=cv.bbox("all"))
                need = bf.winfo_reqheight() > cv.winfo_height() + 1
                if need and not sb.winfo_ismapped():
                    sb.pack(side="right", fill="y")
                elif not need and sb.winfo_ismapped():
                    sb.pack_forget()
                    cv.yview_moveto(0)

            def _on_cv(e):
                cv.itemconfigure(win, width=e.width)
                _sync()

            bf.bind("<Configure>", _sync)
            cv.bind("<Configure>", _on_cv)

            def _wheel(e):
                if bf.winfo_reqheight() > cv.winfo_height() + 1:
                    cv.yview_scroll(wheel_units(e), "units")

            for w in (cv, bf):
                w.bind("<Enter>", lambda e, c=cv: c.bind_all("<MouseWheel>", _wheel))
                w.bind("<Leave>", lambda e: cv.unbind_all("<MouseWheel>"))
            return bf

        def chk(parent, text, var):
            return tk.Checkbutton(parent, text=text, variable=var, bg=T["surface"], fg=T["text"],
                                  activebackground=T["surface"], activeforeground=T["text"],
                                  selectcolor=T["surface"], highlightthickness=0, bd=0,
                                  font=(F_UI, 10))

        # 左：素材图库
        L = card(body, "素材（输入只读）", 0, 0)
        L.rowconfigure(1, weight=1); L.columnconfigure(0, weight=1)
        tb1 = tk.Frame(L, bg=T["surface"]); tb1.grid(row=0, column=0, sticky="ew")
        ttk.Button(tb1, text="添加文件", command=self.add_files).pack(side="left")
        ttk.Button(tb1, text="添加文件夹", command=self.add_dir).pack(side="left", padx=6)
        ttk.Button(tb1, text="清空", style="Ghost.TButton", command=self.clear).pack(side="right")
        ttk.Button(tb1, text="取消选择", style="Ghost.TButton", command=self.clear_selection).pack(side="right", padx=4)
        ttk.Button(tb1, text="全选", command=self.select_all).pack(side="right", padx=2)
        gw = tk.Frame(L, bg=T["surface"]); gw.grid(row=1, column=0, sticky="nsew", pady=8)
        gw.rowconfigure(0, weight=1); gw.columnconfigure(0, weight=1)
        self.gal_canvas = tk.Canvas(gw, bg=T["surface"], highlightthickness=0)
        self.gal_scroll = ttk.Scrollbar(gw, orient="vertical", command=self.gal_canvas.yview)
        self.gal_canvas.configure(yscrollcommand=self.gal_scroll.set)
        self.gal_canvas.grid(row=0, column=0, sticky="nsew")
        self.gal_scroll.grid(row=0, column=1, sticky="ns")
        self.gal_inner = tk.Frame(self.gal_canvas, bg=T["surface"])
        self.gal_canvas.create_window((0, 0), window=self.gal_inner, anchor="nw")
        self.gal_inner.bind("<Configure>", lambda e: self.gal_canvas.configure(scrollregion=self.gal_canvas.bbox("all")))
        self.gal_canvas.bind("<MouseWheel>",
                            lambda e: self.gal_canvas.yview_scroll(wheel_units(e), "units"))
        self._thumbs = {}
        self._sel = None
        self._cards = []
        self._selected = set()
        self._anchor = None
        self.preview_label = tk.Label(L, text="选择素材预览", bg=T["subtle"], fg=T["faint"],
                                      width=40, height=7, font=(F_UI, 10))
        self.preview_label.grid(row=2, column=0, sticky="ew", pady=(0, 6))
        orow = tk.Frame(L, bg=T["surface"]); orow.grid(row=3, column=0, sticky="ew")
        tk.Label(orow, text="输出目录", bg=T["surface"], fg=T["muted"], font=(F_UI, 10)).pack(side="left")
        self.outdir = tk.StringVar()
        ttk.Entry(orow, textvariable=self.outdir).pack(side="left", fill="x", expand=True, padx=8)
        ttk.Button(orow, text="选择", command=self.pick_out).pack(side="left")
        self.preview_info = tk.Label(L, text="", bg=T["surface"], fg=T["faint"], font=(F_UI, 9))
        self.preview_info.grid(row=4, column=0, sticky="w", pady=(2, 0))

        # 右：转换设置
        R = card(body, "转换设置", 0, 1, scroll=True)

        def sec(text, top=10):
            f = tk.Frame(R, bg=T["surface"]); f.pack(fill="x", pady=(top, 3))
            tk.Frame(f, bg=T["strong"], width=3, height=12).pack(side="left", padx=(0, 6))
            tk.Label(f, text=text, bg=T["surface"], fg=T["text"],
                     font=(F_UI, 10, "bold")).pack(side="left")

        sec("输出", 2)
        r1 = tk.Frame(R, bg=T["surface"]); r1.pack(fill="x", pady=1)
        tk.Label(r1, text="后缀", bg=T["surface"], fg=T["muted"], font=(F_UI, 10)).pack(side="left")
        self.ext = tk.StringVar(value=".R3D")
        ttk.Combobox(r1, textvariable=self.ext, values=[".R3D", ".NEV"], width=8, state="readonly").pack(side="left", padx=4)
        self.overwrite = tk.BooleanVar(value=False)
        chk(r1, "覆盖已存在", self.overwrite).pack(side="left", padx=(16, 6))
        # 格式标识单独一行：这一行原先和「后缀 / 覆盖已存在」挤在一起，
        # 窄窗口下三样都按需求宽度抢位置，最后连勾选框文字都被裁掉。
        # 默认不勾：勾了会让读取器走 R3D NE 路径、打开是灰片，
        # 这对大多数人不是想要的默认行为，得他自己选。
        # 文案里写清「格式标识 fourcc」而不是笼统的「数据头」：颜色矩阵
        # 0x01900012 在每帧 1024 B 头里，与这个开关不是同一层东西。
        r1a = tk.Frame(R, bg=T["surface"]); r1a.pack(fill="x", pady=(2, 0))
        self.do_fourcc = tk.BooleanVar(value=False)
        chk(r1a, "改格式标识 fourcc 为 NR3D（打开是灰片；不影响矩阵）",
            self.do_fourcc).pack(side="left", padx=2)
        r1b = tk.Frame(R, bg=T["surface"]); r1b.pack(fill="x", pady=(2, 0))
        tk.Label(r1b, text="快捷预设", bg=T["surface"], fg=T["faint"], font=(F_UI, 9)).pack(side="left", padx=(0, 4))
        ttk.Button(r1b, text="仅改后缀", style="Mini.TButton", command=lambda: self.preset("ext")).pack(side="left", padx=2)
        ttk.Button(r1b, text="还原 R3D NE", style="Mini.TButton", command=lambda: self.preset("r3dne")).pack(side="left", padx=2)
        ttk.Button(r1b, text="贴近 Komodo", style="Mini.TButton", command=lambda: self.preset("komodo")).pack(side="left", padx=2)
        self.consist_lbl = tk.Label(R, text="", bg=T["surface"], fg=T["faint"], font=(F_UI, 9),
                                    justify="left", wraplength=560, height=3)
        self.consist_lbl.pack(anchor="w", pady=(2, 0))
        self.ext.trace_add("write", lambda *a: self._update_consistency())
        self.do_fourcc.trace_add("write", lambda *a: self._update_consistency())
        # 提示行宽度跟随列宽，窄窗口下也不横向溢出
        def _fit_wrap(_e=None):
            try:
                w = self.consist_lbl.master.winfo_width() - 30
                if w > 160:
                    self.consist_lbl.configure(wraplength=w)
            except Exception:
                pass
        self.root.bind("<Configure>", _fit_wrap, add="+")

        sec("颜色矩阵")
        r2 = tk.Frame(R, bg=T["surface"]); r2.pack(fill="x", pady=1)
        self._matrix_row = r2
        tk.Label(r2, text="矩阵", bg=T["surface"], fg=T["muted"], font=(F_UI, 10)).pack(side="left")
        self.mmode = tk.StringVar(value=MATRIX_LABEL["r3dne"])
        # fill + expand：让下拉吃掉行内剩余宽度，长选项不至于被裁成「空白框」
        ttk.Combobox(r2, textvariable=self.mmode, values=[l for _c, l in MATRIX_MODES],
                     width=24, state="readonly").pack(side="left", padx=4,
                                                     fill="x", expand=True)
        # 换矩阵口径 →「会拟合成谁」那行必须立刻跟着变（此处 mmode 已存在）
        self.mmode.trace_add("write", lambda *a: (self._sync_custom_ui(),
                                                  self._update_consistency()))

        # 只有选「自定义」时才出现：预设选择 + 手动 hex
        # 两行用 grid 排，左侧标签统一宽度 → 输入框左边缘对齐
        self._custom_row = tk.Frame(R, bg=T["surface"])
        self._custom_shown = False
        g = self._custom_row
        LABW = 11

        tk.Label(g, text="预设", bg=T["surface"], fg=T["muted"],
                 font=(F_UI, 10), width=LABW, anchor="w").grid(
            row=0, column=0, sticky="w", pady=(3, 2))
        self.preset_var = tk.StringVar()
        self._preset_box = ttk.Combobox(g, textvariable=self.preset_var,
                                        values=[], width=24, state="readonly")
        self._preset_box.grid(row=0, column=1, sticky="w", padx=(0, 6))
        self._preset_box.bind("<<ComboboxSelected>>",
                              lambda *a: self._update_consistency())
        # 换预设也要刷新「会写什么」，不能只靠点选事件
        self.preset_var.trace_add(
            "write", lambda *a: (self._sync_hex_row(), self._update_consistency()))
        ttk.Button(g, text="另存为…", style="Mini.TButton", width=10,
                   command=self.save_preset_as).grid(row=0, column=2, padx=(0, 6), sticky="w")
        ttk.Button(g, text="管理…", style="Mini.TButton", width=10,
                   command=self.manage_presets).grid(row=0, column=3, sticky="w")

        # 手动 hex 行：与「预设」互斥 —— 只有下拉里选「（手动填…）」才出现
        self._hex_row = tk.Frame(R, bg=T["surface"])
        self._hex_shown = False
        h = self._hex_row
        self.mhex = tk.StringVar()
        tk.Label(h, text="37B hex", bg=T["surface"], fg=T["muted"],
                 font=(F_UI, 10), width=LABW, anchor="w").grid(
            row=0, column=0, sticky="w", pady=(3, 3))
        ttk.Entry(h, textvariable=self.mhex, width=24).grid(
            row=0, column=1, sticky="w", padx=(0, 6))
        ttk.Button(h, text="3×3 手填…", style="Mini.TButton", width=10,
                   command=self.toggle_matrix_editor).grid(
            row=0, column=2, padx=(0, 6), sticky="w")
        tk.Label(h, text="37 字节、以 00 开头；或点左边从九宫格生成",
                 bg=T["surface"], fg=T["faint"], font=(F_UI, 9)).grid(
            row=0, column=3, sticky="w")
        self.mhex.trace_add("write", lambda *a: self._update_consistency())

        # ---- 内嵌九宫格（默认收起，点「3×3 手填…」在原地展开）----
        self._grid_box = tk.Frame(R, bg=T["surface"])
        self._grid_shown = False
        self._m9 = [[tk.StringVar(value="0.00000") for _ in range(3)] for _ in range(3)]
        self._m9_sum = []
        tk.Label(self._grid_box, text="填 9 个数（行主序），改完点「用这套」写进上面的 hex 框；想看效果就点「存为预设…」",
                 bg=T["surface"], fg=T["faint"], font=(F_UI, 9)).pack(anchor="w", pady=(2, 3))
        gg = tk.Frame(self._grid_box, bg=T["surface"])
        gg.pack(anchor="w")
        for _i in range(3):
            for _j in range(3):
                ttk.Entry(gg, textvariable=self._m9[_i][_j], width=10,
                          justify="right").grid(row=_i, column=_j, padx=2, pady=2)
            _lb = tk.Label(gg, text="Σ -", bg=T["surface"], fg=T["faint"], font=(F_UI, 9))
            _lb.grid(row=_i, column=3, padx=(10, 0), sticky="w")
            self._m9_sum.append(_lb)
        _gbar = tk.Frame(self._grid_box, bg=T["surface"]); _gbar.pack(anchor="w", pady=(4, 0))
        ttk.Button(_gbar, text="从文件读…", style="Mini.TButton",
                   command=self._grid_from_file).pack(side="left")
        ttk.Button(_gbar, text="用这套", style="Mini.TButton",
                   command=self._grid_use).pack(side="left", padx=6)
        ttk.Button(_gbar, text="存为预设…", style="Mini.TButton",
                   command=self._grid_save).pack(side="left")
        ttk.Button(_gbar, text="收起", style="Mini.TButton",
                   command=self.toggle_matrix_editor).pack(side="left", padx=6)
        self._m9_hint = tk.Label(self._grid_box, text="", bg=T["surface"],
                                 fg=T["faint"], font=(F_UI, 9))
        self._m9_hint.pack(anchor="w")
        for _i in range(3):
            for _j in range(3):
                self._m9[_i][_j].trace_add("write", lambda *a: self._grid_refresh())

        # ---- 内嵌「存为预设」输入行（替代弹两次对话框）----
        self._save_row = tk.Frame(R, bg=T["surface"])
        self._save_shown = False
        self._save_get_body = None
        _sr = self._save_row
        _r1 = tk.Frame(_sr, bg=T["surface"]); _r1.pack(anchor="w", pady=(3, 0))
        tk.Label(_r1, text="存为预设", bg=T["surface"], fg=T["muted"],
                 font=(F_UI, 10), width=11, anchor="w").pack(side="left")
        tk.Label(_r1, text="名称", bg=T["surface"], fg=T["muted"],
                 font=(F_UI, 10)).pack(side="left")
        self._save_name = tk.StringVar()
        self._save_name_entry = ttk.Entry(_r1, textvariable=self._save_name, width=18)
        self._save_name_entry.pack(side="left", padx=(4, 10))
        tk.Label(_r1, text="备注", bg=T["surface"], fg=T["muted"],
                 font=(F_UI, 10)).pack(side="left")
        self._save_note = tk.StringVar()
        self._save_note_entry = ttk.Entry(_r1, textvariable=self._save_note, width=18)
        self._save_note_entry.pack(side="left", padx=(4, 10))
        ttk.Button(_r1, text="保存", style="Mini.TButton",
                   command=self.commit_save_row).pack(side="left")
        ttk.Button(_r1, text="取消", style="Mini.TButton",
                   command=self.close_save_row).pack(side="left", padx=6)
        self._save_hint = tk.Label(_sr, text="", bg=T["surface"], fg=T["faint"],
                                   font=(F_UI, 9))
        self._save_hint.pack(anchor="w")
        self._save_name.trace_add("write", lambda *a: self._save_hint.config(text=""))

        # 不在这里 pack：显隐完全由 _reflow_custom_rows 按状态决定。
        # 早先这里无条件 pack 过一次，又因为 _sync_custom_ui 在「状态没变化」时
        # 不重排，结果非「自定义」模式下预设行也一直挂在界面上。
        self._dir_presets = []
        self._load_default_matrix_dir()
        self._reload_presets()
        self._sync_custom_ui()

        sec("方向（tkhd）")
        r3 = tk.Frame(R, bg=T["surface"]); r3.pack(fill="x", pady=1)
        tk.Label(r3, text="方向", bg=T["surface"], fg=T["muted"], font=(F_UI, 10)).pack(side="left")
        self.orient = tk.StringVar(value="keep")
        self._obtns = []
        ofr = tk.Frame(r3, bg=T["surface"]); ofr.pack(side="left", padx=4)
        for txt, val in (("不改", "keep"), ("左90", "270"), ("中", "0"), ("右90", "90"), ("180", "180")):
            bt = tk.Button(ofr, text=txt, command=lambda v=val: self.set_orient(v),
                           bg=T["surface"], fg=T["text"], activebackground=T["soft"],
                           relief="flat", bd=0, padx=6, pady=2, font=(F_UI, 10),
                           highlightthickness=1, highlightbackground=T["border"])
            bt.pack(side="left", padx=1)
            self._obtns.append((bt, val))
        self.sync_exif = tk.BooleanVar(value=True)
        chk(r3, "同步 Exif", self.sync_exif).pack(side="left", padx=(10, 4))
        self.orient_hint = tk.Label(R, text="默认不改；改方向会写入 tkhd，导出后画面旋转",
                                    bg=T["surface"], fg=T["faint"], font=(F_UI, 9))
        self.orient_hint.pack(anchor="w", pady=(1, 0))

        sec("命名")
        r4 = tk.Frame(R, bg=T["surface"]); r4.pack(fill="x", pady=1)
        tk.Label(r4, text="前缀", bg=T["surface"], fg=T["muted"], font=(F_UI, 10)).pack(side="left")
        self.prefix = tk.StringVar()
        ttk.Entry(r4, textvariable=self.prefix, width=8).pack(side="left", padx=3)
        tk.Label(r4, text="后缀", bg=T["surface"], fg=T["muted"], font=(F_UI, 10)).pack(side="left")
        self.name_suffix = tk.StringVar()
        ttk.Entry(r4, textvariable=self.name_suffix, width=8).pack(side="left", padx=3)
        tk.Label(r4, text="模板", bg=T["surface"], fg=T["muted"], font=(F_UI, 10)).pack(side="left")
        self.rename_tpl = tk.StringVar(value="{stem}")
        ttk.Entry(r4, textvariable=self.rename_tpl, width=18).pack(side="left", padx=3)
        r4b = tk.Frame(R, bg=T["surface"]); r4b.pack(fill="x")
        tk.Label(r4b, text="可用 {stem} {matrix}；非法字符会自动剔除", bg=T["surface"],
                 fg=T["faint"], font=(F_UI, 9), justify="left").pack(anchor="w", padx=2)

        self._adv_open = False
        advrow = tk.Frame(R, bg=T["surface"]); advrow.pack(fill="x", pady=(10, 0))
        self._adv_btn = ttk.Button(advrow, text="高级选项 ▸", command=self.toggle_adv)
        self._adv_btn.pack(side="left")
        ttk.Button(advrow, text="字段说明", style="Ghost.TButton",
                   command=self.show_fields).pack(side="left", padx=(10, 0))
        adv = tk.Frame(R, bg=T["surface"])
        self._adv_frame = adv
        a1 = tk.Frame(adv, bg=T["surface"]); a1.pack(fill="x", pady=(2, 0))
        self.do45 = tk.BooleanVar(value=False)
        chk(a1, "MakerNote 0x0045", self.do45).pack(side="left")
        ttk.Button(a1, text="?", width=2, style="Ghost.TButton",
                   command=self.show_maker).pack(side="left", padx=(6, 0))
        # 四个数单独一行：与勾选框挤一行时，窄窗口下最后一个输入框会被压没
        a1b = tk.Frame(adv, bg=T["surface"]); a1b.pack(fill="x", pady=(0, 2))
        self.m45 = [tk.StringVar(value=v) for v in ("4", "4", "", "")]
        for i, lab in enumerate(("a", "b", "W", "H")):
            tk.Label(a1b, text=lab, bg=T["surface"], fg=T["muted"],
                     font=(F_UI, 10)).pack(side="left", padx=(6 if i else 0, 0))
            ttk.Entry(a1b, textvariable=self.m45[i], width=5).pack(side="left", padx=2)
        tk.Label(a1b, text="W/H 留空不改", bg=T["surface"], fg=T["faint"],
                 font=(F_UI, 9)).pack(side="left", padx=4)
        a2 = tk.Frame(adv, bg=T["surface"]); a2.pack(fill="x", pady=(2, 4))
        self.delete_orig = tk.BooleanVar(value=False)
        tk.Checkbutton(a2, text="转换后删除原文件（移回收站）", variable=self.delete_orig,
                       bg=T["surface"], fg=T["danger"], activebackground=T["surface"],
                       activeforeground=T["danger"], selectcolor=T["surface"],
                       highlightthickness=0, bd=0, font=(F_UI, 10)).pack(side="left")
        tk.Label(adv, text="自定义字段（body hex，留空不改；点 ? 看含义与格式示例）",
                 bg=T["surface"], fg=T["muted"], font=(F_UI, 9)).pack(anchor="w", pady=(2, 2))
        self.custom_vars = {}
        cg = self._cf_grid = tk.Frame(adv, bg=T["surface"]); cg.pack(fill="x")
        self._cf_cells = []          # [(行 Frame, 需要的列跨度)]
        self._cf_cols = 2
        for tag, ln in CUSTOM.items():
            span = 2 if tag == 0x01900012 else 1      # 37 B 的矩阵独占一行，够长看得清
            fr = tk.Frame(cg, bg=T["surface"])
            tk.Label(fr, text=f"{tag:#08x}", bg=T["surface"], fg=T["muted"],
                     font=(F_MONO, 10), width=11, anchor="w").pack(side="left")
            v = tk.StringVar()
            # 按钮先按 right 打包：空间不足时让输入框让位，而不是把按钮裁掉
            ttk.Button(fr, text="取当前值", style="Ghost.TButton",
                       command=lambda t=tag: self.fill_current(t)).pack(side="right")
            ttk.Button(fr, text="?", width=2, style="Ghost.TButton",
                       command=lambda t=tag: self.show_field(t)).pack(side="right", padx=(0, 2))
            ttk.Entry(fr, textvariable=v, width=16 if span == 2 else 9).pack(
                side="left", padx=2, fill="x", expand=True)
            self.custom_vars[tag] = (v, ln)
            self._cf_cells.append((fr, span))
        cg.columnconfigure(0, weight=1); cg.columnconfigure(1, weight=1)
        self._reflow_custom_fields()
        # 卡片变窄时两列自定义字段会互相挤（按钮被裁掉一截），自动退回一列
        R.bind("<Configure>", self._on_settings_resize, add="+")
        self._paint_orient()
        self._update_consistency()

        # 执行条
        act = tk.Frame(root, bg=T["surface"], highlightbackground=T["border"], highlightthickness=1)
        act.grid(row=2, column=0, sticky="ew", padx=18, pady=(2, 4))
        inner = tk.Frame(act, bg=T["surface"]); inner.pack(fill="x", padx=14, pady=8)
        ttk.Button(inner, text="预览 dry-run", command=self.preview).pack(side="left")
        ttk.Button(inner, text="开始转换", style="Accent.TButton", command=self.run).pack(side="left", padx=8)
        ttk.Button(inner, text="取消", command=lambda: setattr(self, "cancel", True)).pack(side="left")
        self.only_sel = tk.BooleanVar(value=True)
        chk(inner, "仅转换选中", self.only_sel).pack(side="left", padx=8)
        # SHA 默认不算：算它要把每个产物完整读一遍（GB 级素材等于多一半 IO）。
        # 需要清单的人自己勾；勾了仍走 4MB 分块、内存恒定。
        self.sha = tk.BooleanVar(value=False)
        chk(inner, "SHA256SUMS", self.sha).pack(side="left", padx=6)
        self.pb = ttk.Progressbar(inner, mode="determinate"); self.pb.pack(side="left", fill="x", expand=True, padx=12)
        sf = tk.Frame(inner, bg=T["surface"], width=470, height=26)
        sf.pack(side="right", padx=(10, 0)); sf.pack_propagate(False)
        self.status = Marquee(sf, px=466, bg=T["surface"], fg=T["muted"], font=(F_UI, 10))
        self.status.pack(fill="both", expand=True)

        # 日志
        lc = tk.Frame(root, bg=T["surface"], highlightbackground=T["border"], highlightthickness=1)
        lc.grid(row=3, column=0, sticky="nsew", padx=18, pady=(0, 10))
        lh = tk.Frame(lc, bg=T["surface"]); lh.pack(fill="x", padx=14, pady=(8, 4))
        tk.Label(lh, text="日志", bg=T["surface"], fg=T["text"], font=(F_UI, 11, "bold")).pack(side="left")
        lf = tk.Frame(lc, bg=T["log_bg"]); lf.pack(fill="both", expand=True, padx=10, pady=(0, 10))
        self.log = tk.Text(lf, height=8, bg=T["log_bg"], fg=T["log_fg"], insertbackground=T["log_fg"],
                           relief="flat", font=(F_MONO, 10), padx=10, pady=8, wrap="none")
        self.log.tag_config("err", foreground=T["danger"])
        self.log.tag_config("warn", foreground=T["warning"] if T.get("warning") else T["danger"])
        self.log.tag_config("ok", foreground=T["success"])
        sb = ttk.Scrollbar(lf, orient="vertical", command=self.log.yview)
        self.log.configure(yscrollcommand=sb.set)
        self.log.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        # 启动早期攒下的日志（那时控件还没建）现在补写进去
        for _s, _tag in getattr(self, "_pending_log", []):
            try:
                self.log.insert("end", _s + "\n", (_tag,) if _tag else ())
            except Exception:
                pass
        self._pending_log = []

    def _setup_dnd(self):
        """窗口接住拖进来的文件/文件夹。没装 tkinterdnd2 就什么也不做。"""
        if not HAVE_DND:
            return

        def on_drop(e):
            files, dirs = collect_dropped(e.data, self.root)
            added = 0
            for p in files:
                if p not in self.files:
                    self.files.append(p); added += 1
            for d in dirs:
                for base, _sub, names in os.walk(d):
                    for n in names:
                        if os.path.splitext(n)[1].lower() in DROP_EXTS:
                            p = os.path.join(base, n)
                            if p not in self.files:
                                self.files.append(p); added += 1
            if added:
                if not self.outdir.get().strip():
                    self.outdir.set(os.path.join(
                        os.path.dirname(self.files[0]), "NRAW2NR3D"))
                self._selected = set(range(len(self.files)))
                self._sel = 0
                self.refresh_gallery()
                self._log(f"[拖入] 加了 {added} 个素材，共 {len(self.files)} 个")
            elif files or dirs:
                self._log("[拖入] 没有新的可用素材（重复或格式不对）")
            return getattr(e, "action", "copy")

        self._dnd_targets = 0
        for w in (self.root, getattr(self, "gal", None), getattr(self, "gal_inner", None)):
            if w is not None and enable_drop(w, on_drop):
                self._dnd_targets += 1

    def add_files(self):
        for p in filedialog.askopenfilenames(
                title="选择素材",
                filetypes=[("Nikon RAW", "*.NEV *.NEF *.R3D *.NRD"), ("All", "*.*")]):
            if p not in self.files:
                self.files.append(p)
        if self.files and not self.outdir.get().strip():
            self.outdir.set(os.path.join(os.path.dirname(self.files[0]), "NRAW2NR3D"))
        if self.files:
            self._selected = set(range(len(self.files)))
            self._sel = 0
        self.refresh_gallery()

    def add_dir(self):
        d = filedialog.askdirectory(title="选择文件夹")
        if not d:
            return
        for root, _dirs, names in os.walk(d):
            for n in names:
                if n.lower().endswith((".nev", ".nef", ".r3d", ".nrd")):
                    p = os.path.join(root, n)
                    if p not in self.files:
                        self.files.append(p)
        if self.files and not self.outdir.get().strip():
            self.outdir.set(os.path.join(d, "NRAW2NR3D"))
        if self.files:
            self._selected = set(range(len(self.files)))
            self._sel = 0
        self.refresh_gallery()

    def clear(self):
        self.files = []
        self._sel = None
        self._gal_limit = self.GAL_BATCH      # 清空后下次从第一批重新开始
        self.refresh_gallery()

    def pick_out(self):
        d = filedialog.askdirectory(title="输出目录")
        if d: self.outdir.set(d)

    def _thumb(self, path):
        if path in self._thumbs:
            return self._thumbs[path]
        ph = None
        if HAVE_PIL:
            try:
                r = find_embedded_jpeg(path)
            except Exception:
                r = None
            if r:
                _a, im, _n = r
                try:
                    with open(path, "rb") as f:
                        ang = tkhd_angle(f, os.path.getsize(path))
                except Exception:
                    ang = None
                rot = {"90": Image.ROTATE_90, "180": Image.ROTATE_180, "270": Image.ROTATE_270}
                if ang in rot:
                    im = im.transpose(rot[ang])
                im.thumbnail((180, 101))
                ph = ImageTk.PhotoImage(im)
        self._thumbs[path] = ph
        return ph

    GAL_BATCH = 120                 # 一次渲染多少张卡片；剩下的点按钮再加载

    def refresh_gallery(self):
        """只渲染前 N 个成品卡片，剩下的按需加载。

        原先一次性给所有素材建卡片并逐张解码内嵌 JPEG：几百个文件时
        光是 add_dir 就要卡十几秒、占大量内存，而且多数卡片根本不在视野里。
        _cards 只保存「已渲染前缀」，下标仍等于 self.files 下标（按顺序取前缀）。
        """
        for w in self.gal_inner.winfo_children():
            w.destroy()
        self._cards = []
        cols = 2
        limit = min(len(self.files), getattr(self, "_gal_limit", self.GAL_BATCH))
        # 新加入一批素材时至少铺满一批，不要沿用「上一批只有 3 个」的旧上限
        if limit < min(len(self.files), self.GAL_BATCH):
            limit = min(len(self.files), self.GAL_BATCH)
        if limit <= 0:
            limit = min(len(self.files), self.GAL_BATCH)
        self._gal_limit = limit
        for i, p in enumerate(self.files[:limit]):
            card = tk.Frame(self.gal_inner, bg=T["surface"], highlightthickness=1,
                            highlightbackground=T["border"], cursor="hand2")
            card.grid(row=i // cols, column=i % cols, padx=4, pady=4, sticky="n")
            ph = self._thumb(p)
            if ph:
                lb = tk.Label(card, image=ph, bg=T["surface"])
                lb.image = ph
                lb.pack(padx=2, pady=2)
            else:
                tk.Label(card, text="无预览", bg=T["subtle"], fg=T["faint"], width=18, height=5).pack(padx=2, pady=2)
            tk.Label(card, text=os.path.basename(p)[:20], bg=T["surface"], fg=T["text"],
                     font=(F_UI, 9)).pack(padx=2, pady=(0, 3))
            card.bind("<Button-1>", lambda e, i=i: self.card_click(e, i))
            card.bind("<Double-Button-1>", lambda e, i=i: self.show_lightbox(self.files[i]))
            for ch in card.winfo_children():
                ch.bind("<Button-1>", lambda e, i=i: self.card_click(e, i))
                ch.bind("<Double-Button-1>", lambda e, i=i: self.show_lightbox(self.files[i]))
            self._cards.append(card)
        rest = len(self.files) - limit
        if rest > 0:
            row = (limit + cols - 1) // cols
            more = ttk.Button(
                self.gal_inner,
                text=f"再显示 {min(self.GAL_BATCH, rest)} 个（还剩 {rest} 个）…",
                style="Mini.TButton", command=self._gal_more)
            more.grid(row=row, column=0, columnspan=cols, sticky="w", padx=6, pady=6)
        self._selected = {i for i in self._selected if i < len(self.files)}
        if self.files and not self._selected:
            self._selected = {0}
            self._sel = 0
        self._paint_selection()

    def _gal_more(self):
        self._gal_limit = getattr(self, "_gal_limit", self.GAL_BATCH) + self.GAL_BATCH
        self.refresh_gallery()

    def card_click(self, e, i):
        ctrl = bool(e.state & 0x0004)
        shift = bool(e.state & 0x0001)
        if ctrl:
            if i in self._selected:
                self._selected.discard(i)
            else:
                self._selected.add(i)
            self._anchor = i
        elif shift and self._anchor is not None:
            lo, hi = sorted((self._anchor, i))
            self._selected = set(range(lo, hi + 1))
        else:
            self._selected = {i}
            self._anchor = i
        self._sel = i
        self._paint_selection()
        self.show_preview()

    def _popup(self, top, w=None, h=None):
        """把次级窗口摆到父窗口正中。

        不显式给位置时，Tk 会把它丢在屏幕左上/系统默认点，看着像「随便弹」。
        父窗口还没上屏（自检模式）就退化成屏幕居中。
        """
        try:
            top.transient(self.root)
        except Exception:
            pass
        top.update_idletasks()
        if w is None:
            w = top.winfo_reqwidth()
        if h is None:
            h = top.winfo_reqheight()
        w, h = max(120, int(w)), max(80, int(h))
        sw, sh = top.winfo_screenwidth(), top.winfo_screenheight()
        try:
            pw, ph = self.root.winfo_width(), self.root.winfo_height()
            px, py = self.root.winfo_rootx(), self.root.winfo_rooty()
        except Exception:
            pw = ph = 0
            px = py = 0
        if pw > 200 and ph > 200:
            x, y = px + (pw - w) // 2, py + (ph - h) // 2
        else:
            x, y = (sw - w) // 2, (sh - h) // 3
        x = max(10, min(x, sw - w - 10))
        y = max(10, min(y, sh - h - 48))
        top.geometry(f"{w}x{h}+{x}+{y}")

    def _paint_selection(self):
        for k, c in enumerate(self._cards):
            on = k in self._selected
            c.configure(highlightbackground=T["strong"] if on else T["border"],
                        highlightthickness=2 if on else 1)
        # 选中的素材集合变了 →「拟合成谁」那行也要跟着变
        self._update_consistency()

    def select_all(self):
        self._selected = set(range(len(self.files)))
        if self.files:
            self._sel = 0
        self._paint_selection()

    def clear_selection(self):
        self._selected = set()
        self._sel = None
        self._paint_selection()

    def select_card(self, i):
        self._sel = i
        self._selected = {i}
        self._anchor = i
        self._paint_selection()
        self.show_preview()

    def show_preview(self):
        if self._sel is None or self._sel >= len(self.files):
            return
        path = self.files[self._sel]
        self._update_consistency()
        try:
            with open(path, "rb") as f:
                ang = tkhd_angle(f, os.path.getsize(path))
        except Exception:
            ang = None
        info = f"格式：{identity_text(path)} · 方向：{ang or '未知'}"
        if not hasattr(self, "preview_label"):
            try:
                self.preview_info.config(text=f"{info} · 双击素材看大图")
            except Exception:
                pass
            return
        if not HAVE_PIL:
            self.preview_label.config(text="未安装 Pillow，无法预览", image="")
            self.preview_info.config(text=info)
            return
        try:
            r = find_embedded_jpeg(path)
        except Exception:
            r = None
        if not r:
            self.preview_label.config(text="无内嵌预览", image="")
            self.preview_info.config(text=info)
            return
        _area, im, nbytes = r
        rot = {"90": Image.ROTATE_90, "180": Image.ROTATE_180, "270": Image.ROTATE_270}
        if ang in rot:
            im = im.transpose(rot[ang])
        im.thumbnail((340, 210))
        self._photo = ImageTk.PhotoImage(im)
        self.preview_label.config(image=self._photo, text="", width=im.width, height=im.height)
        self.preview_info.config(text=f"{info} · {im.width}×{im.height} · 内嵌 {nbytes//1024} KB · 双击看大图")

    def show_lightbox(self, path):
        if not HAVE_PIL:
            return
        r = find_embedded_jpeg(path)
        if not r:
            return
        _a, im, _n = r
        try:
            with open(path, "rb") as f:
                ang = tkhd_angle(f, os.path.getsize(path))
        except Exception:
            ang = None
        rot = {"90": Image.ROTATE_90, "180": Image.ROTATE_180, "270": Image.ROTATE_270}
        if ang in rot:
            im = im.transpose(rot[ang])
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        im.thumbnail((int(sw * 0.9), int(sh * 0.85)))
        top = tk.Toplevel(self.root)
        top.title(os.path.basename(path))
        top.configure(bg="#000000")
        ph = ImageTk.PhotoImage(im)
        lb = tk.Label(top, image=ph, bg="#000000")
        lb.image = ph
        lb.pack()
        tk.Label(top, text=f"{os.path.basename(path)} · 方向 {ang or '?'} · Esc 关闭",
                 bg="#000000", fg="#e7eaee", font=(F_UI, 10)).pack(pady=6)
        top.bind("<Escape>", lambda e: top.destroy())
        top.attributes("-topmost", True)
        top.lift()
        top.focus_force()
        top.after(300, lambda: top.attributes("-topmost", False))

    def toggle_adv(self):
        self._adv_open = not getattr(self, "_adv_open", False)
        if self._adv_open:
            self._adv_frame.pack(fill="x", pady=(4, 0))
            self._adv_btn.config(text="高级选项 ▾")
        else:
            self._adv_frame.pack_forget()
            self._adv_btn.config(text="高级选项 ▸")

    def _reflow_custom_fields(self):
        """按当前卡片宽度重排自定义字段：宽时两列，窄时一列。

        两列在窄窗口下会让每个格子里的「?」「取当前值」被裁掉一截；
        一列虽然高一点，但设置区本来就能滚动。
        """
        cols = getattr(self, "_cf_cols", 2)
        r = c = 0
        for fr, span in getattr(self, "_cf_cells", []):
            sp = 2 if (span == 2 or cols == 1) else 1
            if sp == 2 and c != 0:
                r, c = r + 1, 0
            try:
                fr.grid(row=r, column=c, columnspan=sp, sticky="ew",
                        padx=(0, 8), pady=3)
            except Exception:
                pass
            if sp == 2:
                r, c = r + 1, 0
            else:
                c += 1
                if c >= cols:
                    r, c = r + 1, 0
        try:
            # 不用到的列必须把权重清零，否则一列布局时网格仍把一半宽度分给空列，
            # 结果输入框被挤到只剩十几像素。
            for i in (0, 1):
                self._cf_grid.columnconfigure(i, weight=1 if i < cols else 0)
        except Exception:
            pass

    def _on_settings_resize(self, e=None):
        try:
            w = e.width if e is not None else self._cf_grid.master.winfo_width()
        except Exception:
            return
        if w < 200:
            return
        cols = 2 if w >= 720 else 1
        if cols != getattr(self, "_cf_cols", 2):
            self._cf_cols = cols
            self._reflow_custom_fields()

    def preset(self, kind):
        """快捷预设只动「这次真正该动」的项，不改用户的格式标识勾选。

        后缀 / fourcc / 矩阵 是三个正交轴。早先「还原 R3D NE」「贴近 Komodo」
        会把「改格式标识为 NR3D」一并勾上 —— 用户只是想要矩阵，却得到灰片。
        现在两条拟合预设一律不碰 do_fourcc，保持用户当前勾选。
        """
        b = (self.ext.get(), self.do_fourcc.get(), self.mmode.get())
        labels = {"ext": "仅改后缀", "r3dne": "还原 R3D NE",
                  "komodo": "贴近 Komodo", "o90": "方向 90°"}
        if kind == "ext":
            self.ext.set(".R3D"); self.do_fourcc.set(False); self.mmode.set(MATRIX_LABEL["none"]); self.set_orient("keep")
        elif kind == "r3dne":
            self.ext.set(".R3D"); self.mmode.set(MATRIX_LABEL["r3dne"]); self.set_orient("keep")
        elif kind == "komodo":
            self.ext.set(".R3D"); self.mmode.set(MATRIX_LABEL["komodo"]); self.set_orient("keep")
        elif kind == "o90":
            self.set_orient("90"); self.sync_exif.set(True)
        a = (self.ext.get(), self.do_fourcc.get(), self.mmode.get())
        self._log(f"[预设] {labels.get(kind, kind)}：后缀 {b[0]}→{a[0]}，"
                  f"fourcc {b[1]}→{a[1]}，矩阵 {b[2]}→{a[2]}（之后可随意改，以控件为准）")
        self._update_consistency()

    # ---------------- 预设库 ----------------
    def _load_default_matrix_dir(self):
        """自动读程序旁的 matrices/：把里面的 R3D/NEV 各当一套矩阵。

        读不到就当没有，不吵用户；这是「丢文件进去就能用」那条路。
        """
        d = os.path.normpath(nr_presets.default_matrix_dir())
        if not os.path.isdir(d):
            return
        try:
            ps, probs = nr_presets.scan_matrices(d)
        except Exception as e:
            self._log(f"[!] 扫描矩阵目录失败（{type(e).__name__}）"); return
        self._dir_presets = ps
        if ps:
            self._log(f"[矩阵] 从 {d} 自动读到 {len(ps)} 套")
        for m in probs[:5]:
            self._log(f"[!] {m}")

    def scan_dir_into_presets(self, path=None):
        """手动扫一个文件夹，结果同样只进内存（要长期留就另存为预设）。"""
        if path is None:
            path = filedialog.askdirectory(title="选择装着 R3D / NEV 的文件夹")
            if not path:
                return
        ps, probs = nr_presets.scan_matrices(path)
        self._dir_presets = ps
        self._reload_presets()
        msg = f"从 {os.path.basename(path) or path} 读到 {len(ps)} 套矩阵"
        if probs:
            msg += "\n\n跳过：\n" + "\n".join(probs[:8])
        if not ps:
            msg += "\n\n（目录里没有可读的 .R3D / .NEV，或都没有 0x01900012 字段）"
        messagebox.showinfo("扫描矩阵文件", msg)
        self._log(f"[矩阵] 扫描 {path}：{len(ps)} 套")

    def _reload_presets(self):
        """从磁盘重新读预设并刷新下拉；坏文件只告警，不打断使用。"""
        try:
            items, warn = nr_presets.all_presets()
        except Exception as e:
            items, warn = [], f"预设读不出来（{type(e).__name__}）"
        # 目录矩阵排在库后面；与库重名时加后缀，免得两个「DSC_3792」分不清
        lib_names = {it["name"] for it in items}
        for d in getattr(self, "_dir_presets", []):
            nm = d["name"] if d["name"] not in lib_names else d["name"] + "（目录）"
            items.append({**d, "name": nm})
        self._presets = items
        names = [it["name"] for it in items] + [MANUAL_PRESET]
        self._preset_box["values"] = names
        cur = (self.preset_var.get() or "").strip()
        if cur in names:
            pass                                  # 保持选择（含手动项）
        elif items:
            self.preset_var.set(items[0]["name"])
        else:
            self.preset_var.set(MANUAL_PRESET)    # 库里空空，直接给手动填
        if warn:
            self._log(f"[!] {warn}")
        return warn

    def _selected_preset(self):
        nm = (self.preset_var.get() or "").strip()
        if not nm or nm == MANUAL_PRESET:
            return None
        for it in getattr(self, "_presets", []):
            if nm in (it["name"], it["id"]):
                return it
        return nr_presets.find(nm)

    def _sync_custom_ui(self):
        """只有「自定义」才展开预设/hex 这一块，其它模式收起。

        用显式布尔记录状态，不用 winfo_ismapped()：窗口还没上屏时它恒为 0，
        会导致反复 pack（控件被重复排进容器）。
        """
        try:
            mode = MATRIX_CODE.get(self.mmode.get(), self.mmode.get())
            want = (mode == "custom")
            if want != self._custom_shown:
                self._custom_shown = want
                if not want:
                    # 收起主块时，附属块一起收，免得留下孤岛
                    self._hex_shown = self._grid_shown = self._save_shown = False
            # 无条件重排：状态没变也要重排一次，否则上一次漏 pack/漏 forget 会一直留在界面上
            self._reflow_custom_rows()
            self._sync_hex_row()
        except Exception:
            pass

    def _reflow_custom_rows(self):
        """按当前显隐状态重排 custom 区的四块，保证顺序固定、锚点不悬空。

        单独 pack/pack_forget 会因为「参考块已被收走」而插错位置，所以统一在这里排。
        """
        try:
            order = [self._custom_row]
            if self._hex_shown:
                order.append(self._hex_row)
            if self._grid_shown:
                order.append(self._grid_box)
            if self._save_shown:
                order.append(self._save_row)
            for w in (self._custom_row, self._hex_row, self._grid_box, self._save_row):
                w.pack_forget()
            if not self._custom_shown:
                return
            prev = self._matrix_row
            for w in order:
                w.pack(fill="x", pady=(2, 0 if w is self._custom_row else 4), after=prev)
                prev = w
        except Exception:
            pass

    def _sync_hex_row(self):
        """hex 行只在「自定义 + 下拉选了手动填」时出现。

        预设和 hex 是两条互斥的路，不是「谁优先」——同时摆着只会让人不知道该信哪个。
        """
        try:
            manual = ((self.preset_var.get() or "").strip() == MANUAL_PRESET)
            want = self._custom_shown and manual
            if want != self._hex_shown:
                self._hex_shown = want
                if not want:
                    # hex 收起后九宫格不再有锚点，一起收
                    self._grid_shown = self._save_shown = False
                self._reflow_custom_rows()
        except Exception:
            pass

    # ---- 3×3 矩阵编辑器 ----
    @staticmethod
    def _body_to_mat(body_hex):
        b = bytes.fromhex(body_hex)
        return [[struct.unpack(">f", b[1 + 4 * (i * 3 + j):5 + 4 * (i * 3 + j)])[0]
                 for j in range(3)] for i in range(3)]

    @staticmethod
    def _mat_to_body(M):
        return (b"\x00" + struct.pack(">9f", *(M[i][j] for i in range(3)
                                              for j in range(3)))).hex()

    def _load_grid(self, body_hex):
        """把一条 37B body 灌进九宫格。"""
        try:
            M = self._body_to_mat(body_hex)
        except Exception:
            M = self._body_to_mat(self._mat_to_body(base.A_MAT))
        for i in range(3):
            for j in range(3):
                self._m9[i][j].set(f"{M[i][j]:.5f}")
        self._grid_refresh()

    def _grid_read(self):
        """读九宫格成 3x3；有非数字就返回 None。"""
        try:
            return [[float((self._m9[i][j].get() or "").strip()) for j in range(3)]
                    for i in range(3)]
        except Exception:
            return None

    def _grid_refresh(self):
        M = self._grid_read()
        if M is None:
            self._m9_hint.config(text="有格子不是数字", fg=T["danger"])
            return None
        bad = []
        for i in range(3):
            tot = sum(M[i])
            ok = abs(tot - 1.0) < 1e-3
            self._m9_sum[i].config(text=f"Σ {tot:.4f}", fg=T["success"] if ok else T["danger"])
            if not ok:
                bad.append(i + 1)
        self._m9_hint.config(
            text=("行和不为 1：" + "、".join(f"第{b}行" for b in bad) + "（可保存，但中性灰会偏）")
                 if bad else "行和都接近 1，可以保存",
            fg=T["danger"] if bad else T["muted"])
        return M

    def toggle_matrix_editor(self):
        """在原地展开／收起九宫格，不弹新窗口。"""
        if self._grid_shown:
            self._grid_shown = False
            self._save_shown = False
            self._reflow_custom_rows()
            return
        it = self._selected_preset()
        body = (it["body"] if it else
                (self.mhex.get().strip() or self._mat_to_body(base.A_MAT)))
        self._load_grid(body)
        self._grid_shown = True
        self._reflow_custom_rows()

    def _grid_from_file(self):
        p = filedialog.askopenfilename(
            title="从文件读 0x01900012 矩阵",
            filetypes=[("R3D / N-RAW", "*.R3D *.NEV *.r3d *.nev"), ("所有文件", "*.*")])
        if not p:
            return
        try:
            M = base._src_matrix(p)
        except Exception as e:
            messagebox.showerror("读不出来", f"{type(e).__name__}: {e}", parent=self.root)
            return
        for i in range(3):
            for j in range(3):
                self._m9[i][j].set(f"{M[i][j]:.5f}")
        self._grid_refresh()
        self._m9_hint.config(text=f"已从 {os.path.basename(p)} 读入", fg=T["info"])

    def _grid_use(self):
        M = self._grid_refresh()
        if M is None:
            return
        self.preset_var.set(MANUAL_PRESET)
        self.mhex.set(self._mat_to_body(M))
        self._log(f"[矩阵] 已按 3×3 填入 hex（{self.mhex.get()[:16]}…）")
        self._update_consistency()

    def _grid_save(self):
        M = self._grid_refresh()
        if M is None:
            return
        self.open_save_row(lambda: self._mat_to_body(M))

    # ---- 内嵌的「存为预设」输入行（替代两次 simpledialog）----
    def open_save_row(self, get_body):
        """展开一行「名称 + 备注 + 保存」，不弹窗。get_body 是取 body hex 的回调。"""
        self._save_get_body = get_body
        if not (self._save_name.get() or "").strip():
            # 预填一个能直接用的建议名，省得每次都从空白开始想
            it = self._selected_preset()
            cand = f"{it['name']} 副本" if it else "我的矩阵"
            i = 2
            existing = {x["name"] for x in getattr(self, "_presets", [])}
            base_cand = cand
            while cand in existing:
                cand = f"{base_cand}{i}"
                i += 1
            self._save_name.set(cand)
        if self._save_shown:
            self._save_name_entry.focus_set()
            return
        self._save_shown = True
        self._reflow_custom_rows()
        try:
            self._save_name_entry.focus_set()
        except Exception:
            pass

    def close_save_row(self):
        if self._save_shown:
            self._save_shown = False
            self._reflow_custom_rows()

    def commit_save_row(self):
        name = (self._save_name.get() or "").strip()
        note = (self._save_note.get() or "").strip()
        body = None
        try:
            body = self._save_get_body()
        except Exception:
            body = None
        if not name:
            self._save_hint.config(text="先给这套色彩起个名字", fg=T["danger"]); return
        if not body:
            self._save_hint.config(text="没有可保存的矩阵", fg=T["danger"]); return
        it, err = nr_presets.add(name, body, note)
        if err:
            self._save_hint.config(text=err, fg=T["danger"]); return
        self._reload_presets()
        self.preset_var.set(it["name"])
        self._save_name.set("")
        self._save_note.set("")
        self.close_save_row()
        self._log(f"[预设] 已保存「{it['name']}」")
        self._update_consistency()

    def save_preset_as(self):
        """把当前 hex（没填就取选中预设的）另存 —— 走内嵌输入行。"""
        body = (self.mhex.get() or "").strip()
        if not body:
            it = self._selected_preset()
            body = it["body"] if it else ""
        if not body:
            messagebox.showinfo("另存为预设",
                                "先点「3×3 手填…」生成一套，或选一个已有预设再多存一份。",
                                parent=self.root)
            return
        self.open_save_row(lambda: body)


    def manage_presets(self):
        """预设管理：看路径、删自己的、导入、导出。"""
        top = tk.Toplevel(self.root)
        top.title("预设管理")
        top.configure(bg=T["surface"])
        self._popup(top, 760, 460)
        tk.Label(top, text=f"存放位置：{nr_presets.store_path()}",
                 bg=T["surface"], fg=T["faint"], font=(F_UI, 9),
                 wraplength=720, justify="left").pack(anchor="w", padx=10, pady=(8, 2))
        tk.Label(top, text="内置预设只读；你自己的可以删。选中一条看右侧详情。",
                 bg=T["surface"], fg=T["faint"], font=(F_UI, 9)).pack(anchor="w", padx=10)

        mid = tk.Frame(top, bg=T["surface"]); mid.pack(fill="both", expand=True, padx=10, pady=6)
        lb = tk.Listbox(mid, bg=T["surface"], fg=T["text"], font=(F_UI, 10),
                        selectbackground=T["strong"], selectforeground=T["on"],
                        highlightthickness=1, highlightbackground=T["border"], width=34)
        lb.pack(side="left", fill="both")
        det = tk.Text(mid, bg=T["subtle"], fg=T["text"], font=(F_MONO, 9), wrap="word",
                      highlightthickness=1, highlightbackground=T["border"])
        det.pack(side="left", fill="both", expand=True, padx=(8, 0))

        def redraw(keep=None):
            self._reload_presets()
            lb.delete(0, "end")
            for it in getattr(self, "_presets", []):
                tag = "内置" if it.get("builtin") else "自建"
                lb.insert("end", f"[{tag}] {it['name']}")
            if keep is not None and 0 <= keep < lb.size():
                lb.selection_set(keep); lb.see(keep)

        def show(_e=None):
            s = lb.curselection()
            det.delete("1.0", "end")
            if not s:
                return
            it = self._presets[s[0]]
            det.insert("end", f"名称：{it['name']}\n")
            det.insert("end", f"类型：{'内置（只读）' if it.get('builtin') else '自定义'}\n")
            det.insert("end", f"备注：{it.get('note') or '—'}\n")
            det.insert("end", f"建立：{it.get('created') or '—'}\n")
            det.insert("end", f"id：{it['id']}\n\n")
            det.insert("end", "矩阵 body（37 B）：\n")
            det.insert("end", it["body"] + "\n")
            try:
                M = [[struct.unpack(">f", bytes.fromhex(it["body"])[1+4*(i*3+j):5+4*(i*3+j)])[0]
                      for j in range(3)] for i in range(3)]
                det.insert("end", "\n展开成 3×3（行和）：\n")
                for r in M:
                    det.insert("end", "  " + "  ".join(f"{x: .5f}" for x in r)
                               + f"   Σ={sum(r):.5f}\n")
            except Exception:
                pass

        lb.bind("<<ListboxSelect>>", show)

        def do_del():
            s = lb.curselection()
            if not s:
                return
            it = self._presets[s[0]]
            if it.get("builtin"):
                messagebox.showinfo("预设管理", "内置预设不能删。")
                return
            if not messagebox.askyesno("预设管理", f"删除预设「{it['name']}」？不可撤销。"):
                return
            ok, err = nr_presets.delete(it["id"])
            if err:
                messagebox.showwarning("预设管理", err)
            redraw(); det.delete("1.0", "end")
            self._log(f"[预设] 已删除「{it['name']}」")
            self._update_consistency()

        def do_import():
            p = filedialog.askopenfilename(title="导入预设", filetypes=[("JSON", "*.json")])
            if not p:
                return
            try:
                r = nr_presets.import_from(p)
            except Exception as e:
                messagebox.showerror("导入失败", str(e)); return
            redraw()
            messagebox.showinfo("导入完成",
                                f"新增 {r['added']}，更新 {r['updated']}，"
                                f"跳过 {r['skipped']}，无效 {r['rejected']}")
            self._log(f"[预设] 导入：新增{r['added']} 更新{r['updated']} 跳过{r['skipped']}")
            self._update_consistency()

        def do_export():
            p = filedialog.asksaveasfilename(title="导出预设", defaultextension=".json",
                                             filetypes=[("JSON", "*.json")],
                                             initialfile="nraw2nr3d_presets.json")
            if not p:
                return
            try:
                n = nr_presets.export_to(p)
            except Exception as e:
                messagebox.showerror("导出失败", str(e)); return
            messagebox.showinfo("导出完成", f"已导出 {n} 条到\n{p}")

        bar = tk.Frame(top, bg=T["surface"]); bar.pack(fill="x", padx=10, pady=(0, 10))
        ttk.Button(bar, text="删除选中", command=do_del).pack(side="left")
        ttk.Button(bar, text="扫描文件夹…",
                   command=lambda: (top.destroy(), self.scan_dir_into_presets())
                   ).pack(side="left", padx=6)
        ttk.Button(bar, text="导入…", command=do_import).pack(side="left", padx=6)
        ttk.Button(bar, text="导出…", command=do_export).pack(side="left")
        ttk.Button(bar, text="刷新", command=lambda: redraw()).pack(side="left", padx=6)
        ttk.Button(bar, text="关闭", command=top.destroy).pack(side="right")

        redraw()

    def _predict_line(self, mode):
        """第二行：这套设置 + 当前选中的素材，实际会写入哪套。

        单文件直接给结论；多选时若分属不同源矩阵则明确写「混合」，
        不拿第一个文件的结果冒充全部。自定义模式额外带上预设名。
        """
        preset = self._selected_preset() if mode == "custom" else None
        if mode == "custom":
            # 自定义不看源矩阵，没选素材也能立刻说清要写什么
            sel_n = len([i for i in (self._selected or set()) if 0 <= i < len(self.files)])
            _, h = predict_matrix(None, "custom", preset)
            scope = f"（{sel_n} 个）" if sel_n > 1 else ""
            return f"→ 将写入{scope}：{h}"
        if not self.files:
            if mode in ("r3dne", "komodo"):
                return "选中素材后这里会显示实际写入哪套矩阵"
            return ""
        sel = [self.files[i] for i in sorted(self._selected or set())
               if 0 <= i < len(self.files)]
        if not sel:
            sel = [self.files[self._sel]] if self._sel is not None else []
        if not sel:
            return ""
        # 多选上百个时逐个 open 会把界面卡住；缓存让重复点击变便宜，
        # 首次也只抽查前 64 个，结论仍然写明是抽查。
        probe = sel[:64]
        labels, shorts = [], []
        for p in probe:
            s, h = predict_matrix(p, mode)
            shorts.append(s)
            if h not in labels:
                labels.append(h)
        tail = f"，抽查前 {len(probe)} 个" if len(sel) > len(probe) else ""
        if len(labels) == 1:
            scope = f"（{len(sel)} 个{tail}）" if len(sel) > 1 else ""
            return f"→ 将写入{scope}：{labels[0]}"
        # 多选且源不同：完整说明会撑爆三行，这里只报分支归属
        kinds = []
        for s in shorts:
            k = _BRANCH_SHORT.get(s, s)
            if k not in kinds:
                kinds.append(k)
        return (f"→ 混合源（{len(sel)} 个{tail}）：{' + '.join(kinds)}，"
                "各自按自己机型拟合")

    def _update_consistency(self):
        """实时显示「这套设置会产出什么格式」+「实际写入哪套矩阵」。

        加一层状态签名：同一组设置被重复触发（点卡片时 _paint_selection 与
        show_preview 各调一次）就不重算，避免无意义的帧头读取。
        """
        try:
            ext = (self.ext.get() or "").lower()
            fc = "NR3D" if self.do_fourcc.get() else "NRAW"
            expect = ("R3D NE 格式（fourcc=NR3D）" if fc == "NR3D"
                      else "N-RAW 格式（fourcc=NRAW）")
            mode = MATRIX_CODE.get(self.mmode.get(), self.mmode.get())
            _sig = (ext, fc, mode, (self.preset_var.get() or "") if mode == "custom" else "",
                    tuple(sorted(self._selected or set())), self._sel)
            if _sig == getattr(self, "_consist_sig", None):
                return
            self._consist_sig = _sig
            # 常态就报「会产出什么」。不勾改头时「.R3D 后缀 + N-RAW 头」是正常用法，
            # 不该拿一条长警告把这一行顶掉。
            line1 = (f"预期产物：{expect}　·　扩展名 {ext or '未设'}　·　"
                     f"矩阵 {self.mmode.get()}")
            color = T["success"]
            line2 = self._predict_line(mode)
            msg = consistency_issue(ext, self.do_fourcc.get(), fc)
            if msg and self.do_fourcc.get():
                # 只有「勾了改头却给了不相称的后缀」才值得提醒
                line2 = "⚠ " + msg + (("　" + line2) if line2 else "")
            self.consist_lbl.config(text=line1 + (("\n" + line2) if line2 else ""),
                                    fg=color)
        except Exception:
            pass

    def show_fields(self):
        """字段含义表：来源为 R3D SDK 官方键 + 本项目同域实测。"""
        top = tk.Toplevel(self.root)
        top.title("字段说明（R3D SDK 9.3 + 同域实测）")
        top.configure(bg=T["bg"])
        self._popup(top, 820, 680)
        tk.Label(top, text="NRMT / MakerNote 字段含义", bg=T["bg"], fg=T["text"],
                 font=(F_UI, 13, "bold")).pack(anchor="w", padx=14, pady=(12, 2))
        tk.Label(top, text="等级：[A] 读取器实测消费　[B] 结构/官方元数据　[C] 语义未定　[负] 实测不消费",
                 bg=T["bg"], fg=T["muted"], font=(F_UI, 10)).pack(anchor="w", padx=14, pady=(0, 2))
        # 这一句专治「矩阵不是数据头吗」：两者确实都在文件里，但不是同一层。
        tk.Label(top, text="层级：「格式标识 fourcc」在容器 stsd 里（2 B，决定解码路径）；"
                           "下面这些 NRMT 字段（含 0x01900012 颜色矩阵）在每帧 1024 B 头里。",
                 bg=T["bg"], fg=T["faint"], font=(F_UI, 9),
                 justify="left", wraplength=780).pack(anchor="w", padx=14, pady=(0, 8))
        wrap = tk.Frame(top, bg=T["surface"]); wrap.pack(fill="both", expand=True, padx=14, pady=(0, 14))
        txt = tk.Text(wrap, bg=T["surface"], fg=T["text"], font=(F_MONO, 10),
                      relief="flat", padx=12, pady=10, wrap="word",
                      insertbackground=T["text"])
        sb = ttk.Scrollbar(wrap, orient="vertical", command=txt.yview)
        txt.configure(yscrollcommand=sb.set)
        txt.pack(side="left", fill="both", expand=True); sb.pack(side="right", fill="y")
        txt.insert("1.0", nr_fields.table_text())
        txt.configure(state="disabled")

    def _text_window(self, title, text, w=780, h=580):
        top = tk.Toplevel(self.root)
        top.title(title)
        top.configure(bg=T["bg"])
        self._popup(top, w, h)
        hdr = tk.Frame(top, bg=T["bg"]); hdr.pack(fill="x", padx=14, pady=(12, 6))
        tk.Label(hdr, text=title, bg=T["bg"], fg=T["text"],
                 font=(F_UI, 13, "bold")).pack(side="left")
        ttk.Button(hdr, text="关闭", style="Ghost.TButton", command=top.destroy).pack(side="right")
        wrap = tk.Frame(top, bg=T["surface"]); wrap.pack(fill="both", expand=True, padx=14, pady=(0, 14))
        txt = tk.Text(wrap, bg=T["surface"], fg=T["text"], font=(F_MONO, 10),
                      relief="flat", padx=12, pady=10, wrap="word", insertbackground=T["text"])
        sb = ttk.Scrollbar(wrap, orient="vertical", command=txt.yview)
        txt.configure(yscrollcommand=sb.set)
        txt.pack(side="left", fill="both", expand=True); sb.pack(side="right", fill="y")
        txt.insert("1.0", text)
        txt.configure(state="disabled")
        top.transient(self.root)
        return top

    def read_tag_body(self, tag):
        """从当前选中的素材读该 NRMT 的 body（不含末尾 4 B 之外的东西）。"""
        if self._sel is None or self._sel >= len(self.files):
            return None, "未选中素材"
        path = self.files[self._sel]
        try:
            with open(path, "rb") as f:
                offs, _ss, _cnt = base.sample_offsets(f)
                f.seek(offs[0])
                hdr = f.read(1024)
        except Exception as e:
            return None, f"读取失败：{e}"
        q = hdr.find(b"NRMT")
        while q >= 8:
            sz = struct.unpack(">I", hdr[q - 4:q])[0]
            t = struct.unpack(">I", hdr[q + 4:q + 8])[0]
            if t == tag:
                return hdr[q + 8:q + sz - 4], None
            q = hdr.find(b"NRMT", q + 4)
        return None, "该素材没有这个字段"

    def fill_current(self, tag):
        body, err = self.read_tag_body(tag)
        if body is None:
            self._log(f"[!] {tag:#010x}：{err}")
            return
        v, ln = self.custom_vars[tag]
        if len(body) != ln:
            self._log(f"[!] {tag:#010x} 实际 {len(body)}B，与预期 {ln}B 不符，已按预期截取")
            body = body[:ln]
        v.set(body.hex())
        self._log(f"[取当前值] {tag:#010x} = {body.hex()}")

    def show_field(self, tag):
        body, err = self.read_tag_body(tag)
        cur = body.hex() if body is not None else f"（{err}）"
        ln = CUSTOM.get(tag, 0)
        txt = (nr_fields.describe_field(tag)
               + "\n\n" + "-" * 46 + "\n"
               + f"当前素材里的值（{os.path.basename(self.files[self._sel]) if body is not None else '—'}）：\n"
               + f"  {cur}\n\n"
               + "填法：把要写的完整载荷贴进输入框（不加空格），长度必须正好 "
               + f"{ln} 字节；留空 = 不改这个字段。\n")
        self._text_window(f"{tag:#010x} 字段说明", txt, 780, 560)

    def show_maker(self):
        txt = ("MakerNote 0x02000001 → 子项 0x0045\n"
               "\n"
               "内容：4 个 u16 —— a, b, W, H（几何声明）\n"
               "等级：\n  [负 不消费]  实测改成任何值，解码输出 bit-identical\n"
               "影响：改前两位不影响画面；别把它当几何旋钮\n"
               "\n"
               "填法：四个十进制数，用逗号分隔；W / H 留空 = 不改。\n"
               "  例  6,4              只改前两位（a=6, b=4）\n"
               "  例  6,4,6048,3402    连几何声明一起写\n"
               "  例  4,4,,             只改 a/b，W/H 保持原样\n"
               "\n"
               "注意：这是**声明**，不是实际几何；实际分辨率由 0x01100100/101 决定。\n")
        self._text_window("MakerNote 0x0045 说明", txt, 720, 520)

    def set_orient(self, v):
        self.orient.set(v)
        self._paint_orient()
        labels = {"keep": "不改", "270": "左90", "0": "中", "90": "右90", "180": "180"}
        try:
            if v == "keep":
                self.orient_hint.config(text="默认不改；改方向会写入 tkhd，导出后画面旋转", fg=T["faint"])
            else:
                self.orient_hint.config(text=f"已选 {labels.get(v, v)}：将写入 tkhd，导出画面会旋转", fg=T["danger"])
        except Exception:
            pass

    def _paint_orient(self):
        cur = self.orient.get()
        for b, v in self._obtns:
            if v == cur:
                b.config(bg=T["strong"], fg=T["on"], highlightbackground=T["strong"])
            else:
                b.config(bg=T["surface"], fg=T["text"], highlightbackground=T["border"])

    def _resolved_mode(self):
        """下拉显示文字 -> 内部码。认不出就回落 r3dne 并记一条日志。

        绝不把空串/未知名往下传：那会让转换在 fit_body 里 KeyError，
        用户看到的是「跑到一半失败」，而不是「设置不对」。
        """
        raw = (self.mmode.get() or "").strip()
        code = MATRIX_CODE.get(raw, raw)
        if code not in dict(MATRIX_MODES):
            self._log(f"[!] 矩阵口径未识别（{raw!r}），已回落到「还原 R3D NE」")
            self.mmode.set(MATRIX_LABEL["r3dne"])
            return "r3dne"
        return code

    def opts(self):
        o = Opts()
        o.ext = self.ext.get().strip() or ".R3D"
        o.do_fourcc = self.do_fourcc.get()
        o.matrix_mode = self._resolved_mode()
        o.matrix_hex = self.mhex.get().strip()
        # 预设与 hex 互斥：下拉选「手动填」才走 hex，选具体预设就只认预设
        pv = ((self.preset_var.get() or "").strip()
              if o.matrix_mode == "custom" else "")
        manual = (pv == MANUAL_PRESET)
        o.matrix_preset = "" if manual else pv
        # 自定义：开跑前就把配置问题拦住，别等每个文件各自报错
        if o.matrix_mode == "custom":
            if manual or not pv:
                if not o.matrix_hex:
                    raise RuntimeError("选了「自定义 · 手动填」，但 hex 是空的。\n"
                                       "点「3×3 手填…」生成一套，或直接粘 37 字节 hex。")
                try:
                    body = bytes.fromhex(o.matrix_hex)
                except ValueError:
                    raise RuntimeError("hex 里有非十六进制字符，请检查。")
                if len(body) != 37 or body[0] != 0:
                    raise RuntimeError(f"hex 必须是 37 字节且以 00 开头（现在是 {len(body)} 字节）。")
            else:
                it = self._selected_preset()
                if it is None:
                    raise RuntimeError(f"选了「自定义」，但预设「{pv}」找不到"
                                       "（可能已被删除）。请重新选一个。")
                o.matrix_body = it["body"]
        o.orient = self.orient.get()
        o.sync_exif = self.sync_exif.get()
        o.overwrite = self.overwrite.get()
        o.rename = self.rename_tpl.get().strip() or "{stem}"
        o.prefix = self.prefix.get()
        o.name_suffix = self.name_suffix.get()
        o.sha_list = self.sha.get()
        o.delete_originals = self.delete_orig.get()
        if self.do45.get():
            a = int(self.m45[0].get() or 0); b = int(self.m45[1].get() or 0)
            w = int(self.m45[2].get()) if self.m45[2].get().strip() else None
            h = int(self.m45[3].get()) if self.m45[3].get().strip() else None
            o.maker45 = (a, b, w, h)
        for tag, (v, ln) in self.custom_vars.items():
            s = v.get().strip()
            if s:
                b = bytes.fromhex(s)
                if len(b) != ln:
                    raise RuntimeError(f"{tag:#x} 需要 {ln}B，收到 {len(b)}B")
                o.custom[tag] = b
        return o

    def _log(self, s, tag=None):
        if tag is None:
            if s.startswith("[ERR]"):
                tag = "err"
            elif s.lstrip().startswith("[!]"):
                tag = "warn"
            elif s.startswith("[ok]"):
                tag = "ok"
        try:
            self.log.insert("end", s + "\n", (tag,) if tag else ())
            self.log.see("end")
        except Exception:
            # 日志控件还没建好（启动早期会走到这里）：先攒着，建好后补写
            pending = getattr(self, "_pending_log", None)
            if pending is None:
                pending = self._pending_log = []
            pending.append((s, tag))
            print(s)
        try:
            self.status.set_text(s)
        except Exception:
            pass

    def preview(self):
        try:
            o = self.opts()
            self._log("== DRY-RUN ==")
            for src in self.files:
                try:
                    r = plan_file(src, o)
                    self._log(f"{os.path.basename(src)}: 源格式={identity_text(src)} "
                              f"frames={r['frames']} fourcc={'改' if o.do_fourcc else '不改'} "
                              f"matrix={r.get('matrix_name', r.get('matrix_label','-'))} "
                              f"orient={r.get('tkhd_matrix','-')} changes={r['changes']}")
                except Exception as e:
                    self._log(f"[ERR] {os.path.basename(src)}: {e}")
        except Exception as e:
            messagebox.showerror("错误", str(e))

    def run(self):
        if not self.files:
            messagebox.showwarning("提示", "先添加素材"); return
        if not self.outdir.get():
            messagebox.showwarning("提示", "先选输出目录"); return
        try:
            o = self.opts()
        except Exception as e:
            messagebox.showerror("参数错误", str(e)); return
        _fc = "NR3D" if o.do_fourcc else "NRAW"
        _warn = consistency_issue(o.ext, o.do_fourcc, _fc)
        if _warn and o.do_fourcc:
            # 真正意外的情况（勾了改头又配错后缀）才拦一下
            if not getattr(self, "_warn_ack", False):
                if not messagebox.askyesno("格式提醒", _warn + "\n\n仍然继续？（本次会话不再提示）"):
                    return
                self._warn_ack = True
        elif _warn:
            # 不勾改头时，「.R3D 后缀 + N-RAW 头」是正常用法，记一条日志即可
            self._log(f"[!] {_warn}")
        srcs = list(self.files)
        if self.only_sel.get():
            srcs = [self.files[i] for i in sorted(self._selected) if i < len(self.files)]
            if not srcs:
                messagebox.showwarning("提示", "勾选了“仅转换选中”，但没有选中素材")
                return
        if o.orient != "keep":
            lab = {"270": "左90", "0": "中", "90": "右90", "180": "180"}.get(o.orient, o.orient)
            if not messagebox.askyesno(
                    "方向提醒",
                    f"将为 {len(srcs)} 个素材写入 tkhd 方向：{lab}。\n导出后画面会旋转，继续？"):
                return
        if o.delete_originals:
            if not messagebox.askyesno(
                    "确认删除原文件",
                    f"转换并逐帧校验成功后，将把 {len(srcs)} 个原文件移入回收站。\n"
                    "程序内不可撤销（可从回收站恢复）。继续？"):
                return
        out = self.outdir.get()
        os.makedirs(out, exist_ok=True)
        self.cancel = False
        self.pb["maximum"] = len(srcs); self.pb["value"] = 0
        # 预检会撞名的输出，别等跑起来才发现
        clash = []
        for s in srcs:
            stem = os.path.splitext(os.path.basename(s))[0]
            nb = fill_name_tpl(o.rename or "{stem}", stem, matrix_tag(s, o))
            tgt = os.path.join(out, f"{o.prefix}{nb}{o.name_suffix}"
                                    f"{o.ext if o.ext.startswith('.') else '.' + o.ext}")
            if os.path.exists(tgt):
                clash.append(os.path.basename(tgt))
        if clash:
            if o.overwrite:
                self._log(f"[!] 将覆盖 {len(clash)} 个已存在输出")
            else:
                self._log(f"[!] {len(clash)} 个输出已存在，将自动加序号 -1/-2…（不覆盖、不丢结果）")
        self._log(f"== APPLY ({len(srcs)} files) -> {out}")

        def work():
            rep = []
            ok = fail = 0
            errs = []
            for i, src in enumerate(srcs, 1):
                if self.cancel:
                    self.q.put(("log", "[取消] 已停止（已完成的不回滚）"))
                    break
                try:
                    r = apply_file(src, out, o, progress=lambda: self.q.put(("p", None)))
                    if r.get("renamed_from"):
                        self.q.put(("log", f"[!] 同名已存在，改存为 {os.path.basename(r['dst'])}"))
                    _sh = r.get("sha256_dst") or ""
                    self.q.put(("log", f"[ok] {os.path.basename(src)} -> {os.path.basename(r['dst'])}"
                                       + (f" sha={_sh[:16]}" if _sh else "")))
                    self.q.put(("log", f"     产物格式：{r.get('identity', '?')}（自检，非开关）"))
                    if r.get("warning"):
                        self.q.put(("log", f"     [!] {r['warning']}"))
                    rep.append({k: v for k, v in r.items() if k != "plan"})
                    ok += 1
                    if o.delete_originals:
                        if recycle_path(src):
                            self.q.put(("log", f"[del] 已移入回收站: {os.path.basename(src)}"))
                        else:
                            self.q.put(("log", f"[del-ERR] {os.path.basename(src)}"))
                except Exception as e:
                    self.q.put(("log", f"[ERR] {os.path.basename(src)}: {e}"))
                    rep.append({"src": src, "error": str(e)})
                    fail += 1
                    errs.append(f"{os.path.basename(src)}: {e}")
            if o.sha_list:
                try:
                    lines = [f"{r['sha256_dst']}  {os.path.basename(r['dst'])}" for r in rep if r.get("sha256_dst")]
                    open(os.path.join(out, "SHA256SUMS"), "w", encoding="utf-8").write("\n".join(lines) + "\n")
                    self.q.put(("log", f"SHA256SUMS: {len(lines)} entries"))
                except Exception as e:
                    self.q.put(("log", f"SHA256SUMS err: {e}"))
            try:
                rp = os.path.join(out, "convert_report.json")
                json.dump(rep, open(rp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
                self.q.put(("log", f"report: {rp}"))
            except Exception as e:
                self.q.put(("log", f"report err: {e}"))
            self.q.put(("done", (ok, fail, errs)))

        threading.Thread(target=work, daemon=True).start()

    def _poll(self):
        try:
            while True:
                kind, msg = self.q.get_nowait()
                if kind == "log":
                    self._log(msg)
                elif kind == "p":
                    self.pb["value"] += 1
                elif kind == "done":
                    ok, fail, errs = (msg if isinstance(msg, tuple) else (0, 0, []))
                    self._log(f"== DONE == 成功 {ok}，失败 {fail}")
                    try:
                        self.status.set_text(f"完成：成功 {ok} / 失败 {fail}",
                                             fg=(T["danger"] if fail else T["success"]))
                    except Exception:
                        pass
                    if fail:
                        messagebox.showerror("有文件转换失败",
                                             f"成功 {ok} 个，失败 {fail} 个：\n\n" + "\n".join(errs[:8]))
                    elif ok == 0:
                        messagebox.showwarning("没有产出", "一个文件也没有转换（检查选择与输出目录）")
                elif kind == "done":
                    self._log("== DONE ==")
        except queue.Empty:
            pass
        try:
            self._poll_job = self.root.after(120, self._poll)
        except Exception:
            pass


def cli(argv):
    ap = argparse.ArgumentParser(description="NEV→R3D 批量工具 CLI")
    ap.add_argument("inputs", nargs="*")
    ap.add_argument("-o", "--out-dir")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--dump-fields", action="store_true", help="打印字段含义表后退出")
    ap.add_argument("--probe", action="store_true", help="只做格式自检（等价 R3D SDK IdentifyFile）")
    ap.add_argument("--ext", default=".R3D")
    ap.add_argument("--no-fourcc", action="store_true")
    ap.add_argument("--matrix", default="r3dne",
                    help="none|r3dne|komodo|custom，或界面上的中文名"
                         "（如「还原 R3D NE」「贴近 Komodo」「自定义」）")
    ap.add_argument("--preset", default="",
                    help="custom 模式用哪套预设（名称或 id）；不给就用 --matrix-hex")
    ap.add_argument("--matrix-hex", default="")
    ap.add_argument("--orient", default="keep", choices=["keep", "0", "90", "180", "270"])
    ap.add_argument("--sync-exif", action="store_true")
    ap.add_argument("--overwrite", action="store_true")
    ap.add_argument("--on-exists", choices=["unique", "error", "overwrite"], default="unique",
                    help="重名处理：unique 加序号（默认）/ error 报错 / overwrite 覆盖")
    ap.add_argument("--rename", default="{stem}", help="命名模板，支持 {stem}")
    ap.add_argument("--prefix", default="", help="文件名前缀")
    ap.add_argument("--name-suffix", default="", help="文件名后缀（扩展名前）")
    ap.add_argument("--sha", action="store_true", help="生成 SHA256SUMS")
    ap.add_argument("--maker45", default="", help="a,b[,W,H]；W/H 省略=不改")
    ap.add_argument("--delete-originals", action="store_true", help="校验成功后把源移入回收站（需 --apply）")
    ap.add_argument("--custom", action="append", default=[], help="TAG=HEX，如 0x0190000B=0006060404")
    a = ap.parse_args(argv)
    if a.dump_fields:
        print(nr_fields.table_text())
        return 0
    if a.probe:
        if not a.inputs:
            ap.error("--probe 需要至少一个文件")
        rc = 0
        for p in a.inputs:
            try:
                fc = fourcc_state(p)
                print(f"{os.path.basename(p)}: {identity_text(p)}"
                      + ("" if fc else "  [!] 未能识别视频条目"))
            except Exception as e:
                print(f"[ERR] {p}: {e}"); rc = 2
        return rc
    if not a.inputs:
        ap.error("需要输入文件（或用 --dump-fields / --probe）")
    if not a.out_dir:
        ap.error("缺少 -o/--out-dir")
    if a.delete_originals and not a.apply:
        ap.error("--delete-originals 需要 --apply")
    o = Opts(); o.ext = a.ext; o.do_fourcc = not a.no_fourcc
    mm = (a.matrix or "").strip()
    mm = MATRIX_CODE.get(mm, mm)
    if mm not in MATRIX_LABEL:
        ap.error(f"--matrix 不认识：{a.matrix}（可选 {'|'.join(m for m, _ in MATRIX_MODES)}）")
    if mm == "custom" and not (a.preset or a.matrix_hex):
        ap.error("custom 模式需要 --preset 或 --matrix-hex")
    if a.preset and mm != "custom":
        ap.error("--preset 只在 --matrix custom 下有效")
    o.matrix_mode = mm; o.matrix_hex = a.matrix_hex
    o.matrix_preset = a.preset if mm == "custom" else ""
    o.orient = a.orient; o.sync_exif = a.sync_exif; o.overwrite = a.overwrite
    o.on_exists = "overwrite" if a.overwrite else a.on_exists
    o.rename = a.rename; o.sha_list = a.sha
    o.prefix = a.prefix; o.name_suffix = a.name_suffix
    if a.maker45:
        parts = [s.strip() for s in a.maker45.split(",")]
        if len(parts) < 2:
            ap.error("--maker45 需要 a,b[,W,H]")
        a0, b0 = int(parts[0]), int(parts[1])
        w0 = int(parts[2]) if len(parts) > 2 and parts[2] else None
        h0 = int(parts[3]) if len(parts) > 3 and parts[3] else None
        o.maker45 = (a0, b0, w0, h0)
    for s in a.custom:
        tag_s, hexs = s.split("=", 1)
        tag = int(tag_s, 16)
        if tag not in CUSTOM:
            ap.error(f"不支持的自定义 tag {tag_s}")
        b = bytes.fromhex(hexs)
        if len(b) != CUSTOM[tag]:
            ap.error(f"{tag_s} 需要 {CUSTOM[tag]}B")
        o.custom[tag] = b
    files = []
    for p in a.inputs:
        if os.path.isdir(p):
            for root, _d, names in os.walk(p):
                files += [os.path.join(root, n) for n in names
                          if n.lower().endswith((".nev", ".nef", ".r3d", ".nrd"))]
        else:
            files.append(p)
    os.makedirs(a.out_dir, exist_ok=True)
    ok = bad = 0
    outs = []
    for src in sorted(set(files)):
        try:
            if a.apply:
                r = apply_file(src, a.out_dir, o)
                _sh = r.get("sha256_dst") or ""
                print("[ok]", os.path.basename(src), "->", os.path.basename(r["dst"]),
                      ("sha=" + _sh[:16]) if _sh else "")
                print("     产物格式:", r.get("identity", "?"))
                if r.get("warning"):
                    print("     [!]", r["warning"])
                if a.delete_originals:
                    print("[del]", os.path.basename(src), "OK" if recycle_path(src) else "FAILED")
                outs.append(r); ok += 1
            else:
                r = plan_file(src, o)
                print("[plan]", os.path.basename(src), "frames=", r["frames"],
                      "matrix=", r.get("matrix_name", r.get("matrix_label", "-")),
                      "orient=", r.get("tkhd_matrix", "-"), "changes=", r["changes"])
                ok += 1
        except Exception as e:
            print("[ERR]", src, e); bad += 1
    if a.apply and a.sha:
        lines = [f"{r['sha256_dst']}  {os.path.basename(r['dst'])}" for r in outs]
        open(os.path.join(a.out_dir, "SHA256SUMS"), "w", encoding="utf-8").write("\n".join(lines) + "\n")
        print("SHA256SUMS:", len(lines), "entries")
    print(f"SUMMARY ok={ok} bad={bad}")
    return 0 if bad == 0 else 2


if __name__ == "__main__":
    _ensure_std_streams()
    if len(sys.argv) > 1:
        sys.exit(cli(sys.argv[1:]))
    if os.environ.get("NEV2R3D_SELFTEST") == "1":
        # 启动自检：建完整 UI 但不上屏，用于发布包冒烟（不弹窗、不写盘）
        _r = make_root(); _r.withdraw()
        _app = App(_r)
        _r.update_idletasks()
        print(f"SELFTEST OK v{VERSION} theme={CUR_THEME[0]} "
              f"fields={len(nr_fields.NRMT)} fourcc_switch={_app.do_fourcc.get()} dnd={HAVE_DND}")
        # 可选：给出素材时，真选中 + 真切矩阵口径，回读状态栏控件里的实际文案
        _src = os.environ.get("NEV2R3D_SELFTEST_SRC")
        if _src and os.path.isfile(_src):
            _app.files = [_src]
            _app._selected = {0}
            _app._sel = 0
            for _m in ("r3dne", "komodo", "none", "custom"):
                _app.mmode.set(MATRIX_LABEL[_m])
                _r.update_idletasks()
                _txt = _app.consist_lbl.cget("text").replace("\n", " ⏎ ")
                print(f"SELFTEST-LABEL[{_m}] {_txt}")
        # 打包成 exe 后没有控制台，用环境变量把结论落盘，供构建脚本核验
        _outp = os.environ.get("NEV2R3D_SELFTEST_OUT")
        if _outp:
            try:
                with open(_outp, "w", encoding="utf-8") as _f:
                    _f.write(f"SELFTEST OK v{VERSION} theme={CUR_THEME[0]} "
                             f"fields={len(nr_fields.NRMT)} dnd={HAVE_DND}\n")
            except Exception:
                pass
        _r.after(200, _r.destroy)
        _r.mainloop()
        sys.exit(0)
    root = make_root()
    App(root)
    root.mainloop()
