# -*- coding: utf-8 -*-
"""nev2r3d_simple.py — 「一步步」向导版（宝宝都能跟着点）

和完整版 nev2r3d_gui.py 的关系：
  · 核心逻辑 100% 复用（plan_file / apply_file / identity_text / Opts），不做第二套实现；
  · 只保留 4 步：① 选素材 → ② 选做法 → ③ 选位置 → ④ 确认开跑；
  · 不出现 fourcc、矩阵、hex、NRMT 这些词，做法只有四个预设，想细调就跳完整版。

安全口径与完整版一致：源文件只读；同名自动加序号（不覆盖）；产物写完回读自检。
"""
import os, sys, queue, threading, subprocess, time

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import tkinter as tk
import tkinter.font as tkfont
from tkinter import filedialog, messagebox, ttk

import nev2r3d_gui as core

# 拖拽复用完整版的实现；没装 tkinterdnd2 时 core.HAVE_DND 为 False，这里跟着降级
HAVE_DND = core.HAVE_DND

VERSION = "1.1.2"
T = core.T                      # 与完整版共用主题 token（同一个 dict，热切换也是它）

MODE_R3D = "r3d"                # 改成 NR3D 格式标识（灰片）
MODE_COLOR = "color"            # 只改色彩（拟合 R3D NE）
MODE_KOMODO = "komodo"          # 只改色彩（拟合 Komodo）
MODE_PRESET = "preset"          # 自定义预设（和完整版共用预设库）

# 给人看的一句话；报告、摘要、确认页都用这张表，别各写一份
MODE_TEXT = {
    MODE_R3D: "改成 NR3D 格式（打开是灰片，要调色）",
    MODE_COLOR: "自动拟合色彩（打开是正常画面，不是灰片）",
    MODE_KOMODO: "贴近 Komodo 色彩（打开是正常画面，不是灰片）",
    MODE_PRESET: "用自定义预设（和完整版共用）",
}

STEPS = ["选素材", "选做法", "存哪", "开始"]


def _ensure_std_streams():
    """打包成 --windowed 的 exe 后 sys.stdout / sys.stderr 是 None，
    任何 print() 都会抛 AttributeError，直接把程序打死。这里兜一下。
    """
    import io
    if sys.stdout is None:
        sys.stdout = io.StringIO()
    if sys.stderr is None:
        sys.stderr = io.StringIO()


def ui(sz, bold=False, mono=False):
    fam = core.F_MONO if mono else core.F_UI
    return (fam, sz, "bold") if bold else (fam, sz)


def friendly_ident(text):
    """核心库给的是 SDK 口径（R3D NE / N-RAW），向导里换成更不容易误解的说法。"""
    text = (text.replace("R3D NE (.R3D)", "NR3D 格式（灰片）")
                .replace("N-RAW (.NEV)", "N-RAW 原始"))
    for tag in (" [NRAW]", " [NR3D]", " [r3d1]"):
        text = text.replace(tag, "")
    return text


def fmt_size(n):
    f = float(n)
    for unit in ("B", "KB", "MB", "GB"):
        if f < 1024 or unit == "GB":
            return (f"{int(f)} B" if unit == "B" else f"{f:.1f} {unit}")
        f /= 1024
    return f"{f:.1f} GB"


def _walk_bind(w, fn):
    w.bind("<Button-1>", fn)
    for ch in w.winfo_children():
        _walk_bind(ch, fn)


class StepBar(tk.Frame):
    """顶部 4 个圆圈 + 文字，当前步骤高亮。"""

    def __init__(self, master, labels, **kw):
        kw.setdefault("bg", T["bg"])
        super().__init__(master, **kw)
        self.items = []
        for i, text in enumerate(labels):
            cell = tk.Frame(self, bg=T["bg"])
            cell.pack(side="left", padx=(0, 26))
            cv = tk.Canvas(cell, width=26, height=26, bg=T["bg"], highlightthickness=0)
            cv.pack(side="left")
            circ = cv.create_oval(1, 1, 25, 25, outline=T["border_hi"], fill=T["surface"], width=1)
            num = cv.create_text(13, 13, text=str(i + 1), fill=T["muted"], font=ui(11, True))
            lb = tk.Label(cell, text=text, bg=T["bg"], fg=T["muted"], font=ui(11))
            lb.pack(side="left", padx=(8, 0))
            self.items.append((cv, circ, num, lb, cell))

    def set_active(self, idx):
        for i, (cv, circ, num, lb, cell) in enumerate(self.items):
            if i < idx:
                cv.itemconfigure(circ, outline=T["accent"], fill=T["soft"])
                cv.itemconfigure(num, fill=T["strong"], text="✓")
                lb.configure(fg=T["muted"])
            elif i == idx:
                cv.itemconfigure(circ, outline=T["strong"], fill=T["strong"])
                cv.itemconfigure(num, fill="#ffffff", text=str(i + 1))
                lb.configure(fg=T["text"])
            else:
                cv.itemconfigure(circ, outline=T["border_hi"], fill=T["surface"])
                cv.itemconfigure(num, fill=T["muted"], text=str(i + 1))
                lb.configure(fg=T["faint"])


class Wizard:
    def __init__(self, root, files=None, outdir=None):
        self.root = root
        self.files = list(files or [])
        self.mode = MODE_COLOR        # 默认：自动拟合色彩（打开不灰片）
        self.preset_var = tk.StringVar(value="")   # 自定义卡选哪套预设
        self.page = 0
        self.phase = "edit"          # edit / running / done
        self.cancel = False
        self.q = queue.Queue()
        self.result = None           # (ok, fail, errs)
        self.cards = {}
        core.resolve_fonts(root)
        self._style()
        self._build()
        self._refresh_files()
        if outdir:
            self.outdir.set(outdir)
            self._out_user_set = True      # 外部指定的输出目录不被自动填充覆盖
        self._goto(0)

    # ---------------- 外壳 ----------------
    def _style(self):
        r = self.root
        r.title("NEV → R3D 小助手（一步步）")
        r.configure(bg=T["bg"])
        sw, sh = r.winfo_screenwidth(), r.winfo_screenheight()
        # 与完整版共用同一套「不超出屏幕」算法；窗口比屏幕还高时，
        # 底部按钮与最后一张卡会永远露不出来。
        w, h = core.fit_window_size(sw, sh, 1080, 860, ratio=0.88,
                                    min_w=760, min_h=500)
        x = max(0, (sw - w) // 2)
        y = max(0, min((sh - h) // 3, sh - h - 48))
        r.geometry(f"{w}x{h}+{x}+{y}")
        r.minsize(min(760, w), min(520, h))
        for name, sz in (("TkDefaultFont", 11), ("TkTextFont", 11), ("TkMenuFont", 11)):
            try:
                tkfont.nametofont(name, root=r).configure(family=core.F_UI, size=sz)
            except Exception:
                pass
        st = ttk.Style(r)
        try:
            st.theme_use("clam")
        except Exception:
            pass
        st.configure("S.Horizontal.TProgressbar", troughcolor=T["subtle"], background=T["strong"],
                     bordercolor=T["subtle"], lightcolor=T["strong"], darkcolor=T["strong"],
                     thickness=8)

    def _build(self):
        r = self.root
        r.columnconfigure(0, weight=1)
        r.rowconfigure(1, weight=1)

        head = tk.Frame(r, bg=T["bg"])
        head.grid(row=0, column=0, sticky="ew", padx=26, pady=(18, 8))
        tk.Label(head, text="NEV → R3D 小助手", bg=T["bg"], fg=T["text"],
                 font=ui(20, True)).pack(anchor="w")
        tk.Label(head, text="四步走完，不用懂格式。原文件只读，不会动。",
                 bg=T["bg"], fg=T["muted"], font=ui(11)).pack(anchor="w", pady=(2, 0))
        self.bar = StepBar(head, STEPS)
        self.bar.pack(anchor="w", pady=(14, 0))

        # 正文放进可滚动容器：任何一步内容超出窗口高度都能滚，
        # 而不是把最后一张卡（比如「用自定义预设」）裁掉看不见。
        self.body = tk.Frame(r, bg=T["bg"])
        self.body.grid(row=1, column=0, sticky="nsew", padx=26, pady=(4, 0))
        self.body.columnconfigure(0, weight=1)
        self.body.rowconfigure(0, weight=1)
        self._canvas = tk.Canvas(self.body, bg=T["bg"], highlightthickness=0, bd=0)
        self._vsb = ttk.Scrollbar(self.body, orient="vertical", command=self._canvas.yview)
        self._canvas.configure(yscrollcommand=self._vsb.set)
        self._canvas.grid(row=0, column=0, sticky="nsew")
        self._wrap_labels = []          # [(控件, 右侧留白)]，宽度变化时统一改 wraplength
        self.inner = tk.Frame(self._canvas, bg=T["bg"])
        self._win = self._canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.inner.bind("<Configure>", lambda e: self._sync_body_scroll())
        self._canvas.bind("<Configure>", self._on_body_canvas)
        # 滚轮只在指针位于正文区时接管，避免影响下拉框/文本框自身滚动
        self.root.bind_all("<MouseWheel>", self._on_body_wheel, add="+")

        self.pages = [self._page_files(), self._page_mode(), self._page_out(), self._page_go()]
        for p in self.pages:
            p.grid(row=0, column=0, sticky="nsew")
            p.grid_remove()

        # 底部导航
        foot = tk.Frame(r, bg=T["bg"])
        foot.grid(row=2, column=0, sticky="ew", padx=26, pady=(10, 18))
        tk.Frame(r, bg=T["border"], height=1).grid(row=3, column=0, sticky="ew")
        self.btn_prev = tk.Button(foot, text="← 上一步", command=self._prev,
                                  bg=T["surface"], fg=T["text"], activebackground=T["subtle"],
                                  relief="flat", bd=0, padx=18, pady=10, font=ui(12),
                                  highlightthickness=1, highlightbackground=T["border"])
        self.btn_prev.pack(side="left")
        self.btn_next = tk.Button(foot, text="下一步 →", command=self._next,
                                  bg=T["strong"], fg="#ffffff", activebackground=T["accent_hi"],
                                  activeforeground="#ffffff", relief="flat", bd=0,
                                  padx=26, pady=10, font=ui(13, True),
                                  highlightthickness=0, cursor="hand2")
        self.btn_next.pack(side="right")
        self.hint = tk.Label(foot, text="", bg=T["bg"], fg=T["muted"], font=ui(11))
        self.hint.pack(side="right", padx=(0, 16))
        self.root.bind("<Return>", lambda e: self._next() if self.phase == "edit" else None)
        # 退出时撤掉轮询，避免窗口销毁后定时器触发刷 Tcl 报错
        self._poll_job = None
        self.root.bind("<Destroy>", self._on_root_destroy, add="+")

    # ---------------- 正文滚动 ----------------
    def _sync_body_scroll(self):
        """内容比可视区高才显示滚动条；否则让正文铺满、不占一条空条。"""
        try:
            self.inner.update_idletasks()
            need = self.inner.winfo_reqheight() > self._canvas.winfo_height() + 1
            if need and not self._vsb.winfo_ismapped():
                self._vsb.grid(row=0, column=1, sticky="ns")
            elif not need and self._vsb.winfo_ismapped():
                self._vsb.grid_remove()
                self._canvas.yview_moveto(0)
            self._canvas.configure(scrollregion=self._canvas.bbox("all"))
        except Exception:
            pass

    def _on_body_canvas(self, e):
        try:
            self._canvas.itemconfigure(self._win, width=e.width)
            for lb, margin in getattr(self, "_wrap_labels", []):
                try:
                    lb.configure(wraplength=max(220, e.width - margin))
                except Exception:
                    pass
            self._sync_body_scroll()
        except Exception:
            pass

    def _on_body_wheel(self, e):
        """只在指针落在正文空白处时滚动正文；列表/下拉自己滚自己的。"""
        try:
            if not self._vsb.winfo_ismapped():
                return
            w = self.root.winfo_containing(e.x_root, e.y_root)
            while w is not None:
                if w is self._canvas or w is self.inner:
                    step = -1 if getattr(e, "delta", 0) > 0 else 1
                    self._canvas.yview_scroll(step * 3, "units")
                    return
                try:
                    cls = w.winfo_class()
                except Exception:
                    cls = ""
                if cls in ("Text", "Listbox", "TCombobox", "Scrollbar", "Spinbox", "Entry"):
                    return
                w = getattr(w, "master", None)
        except Exception:
            pass

    # ---------------- 小工具 ----------------
    def _on_root_destroy(self, e=None):
        if e is not None and getattr(e, "widget", None) is not self.root:
            return
        try:
            if self._poll_job:
                self.root.after_cancel(self._poll_job)
        except Exception:
            pass
        self._poll_job = None

    def _h1(self, parent, text):
        lb = tk.Label(parent, text=text, bg=T["bg"], fg=T["text"], font=ui(16, True),
                      anchor="w")
        lb.pack(fill="x", pady=(2, 0))
        return lb

    def _p(self, parent, text):
        lb = tk.Label(parent, text=text, bg=T["bg"], fg=T["muted"], font=ui(11),
                      justify="left", anchor="w", wraplength=600)
        lb.pack(fill="x", pady=(6, 0))
        self._wrap_labels.append((lb, 60))
        return lb

    def _big_btn(self, parent, text, cmd):
        return tk.Button(parent, text=text, command=cmd, bg=T["surface"], fg=T["text"],
                         activebackground=T["soft"], activeforeground=T["text"],
                         relief="flat", bd=0, padx=20, pady=10, font=ui(12, True),
                         highlightthickness=1, highlightbackground=T["border_hi"],
                         cursor="hand2")

    # ---------------- 第 1 步 ----------------
    def _page_files(self):
        p = tk.Frame(self.inner, bg=T["bg"])
        self._h1(p, "第 1 步 · 把素材选进来")
        self._p(p, "选相机里的 .NEV 文件，或者装着它们的整个文件夹。\n"
                   "程序只读原文件，另外复制一份来加工 —— 原片永远不会被改。")

        row = tk.Frame(p, bg=T["bg"])
        row.pack(fill="x", pady=(14, 10))
        self._big_btn(row, "选择文件…", self._pick_files).pack(side="left")
        self._big_btn(row, "选择整个文件夹…", self._pick_dir).pack(side="left", padx=(10, 0))
        tk.Button(row, text="清空", command=self._clear, bg=T["bg"], fg=T["muted"],
                  activebackground=T["subtle"], relief="flat", bd=0, padx=12, pady=10,
                  font=ui(11), cursor="hand2").pack(side="left", padx=(10, 0))

        # 预览条：让人一眼确认「选的是不是这个片子」
        pv = tk.Frame(p, bg=T["surface"], height=132,
                      highlightthickness=1, highlightbackground=T["border"])
        pv.pack(fill="x", pady=(0, 8))
        pv.pack_propagate(False)
        self._pv_photo = None
        self.pv_img = tk.Label(pv, bg=T["surface"], fg=T["muted"], font=ui(10),
                               width=26, height=6)
        self.pv_img.pack(side="left", padx=10, pady=8)
        self.pv_info = tk.Label(pv, bg=T["surface"], fg=T["muted"], font=ui(11),
                                justify="left", anchor="nw", wraplength=520)
        self.pv_info.pack(side="left", anchor="n", pady=12)
        self._wrap_labels.append((self.pv_info, 300))

        box = tk.Frame(p, bg=T["surface"], highlightthickness=1, highlightbackground=T["border"])
        box.pack(fill="both", expand=True)
        self.flist = tk.Text(box, height=9, bg=T["surface"], fg=T["text"], bd=0,
                             font=ui(11), wrap="none", padx=14, pady=10,
                             insertbackground=T["text"], relief="flat")
        sb = ttk.Scrollbar(box, orient="vertical", command=self.flist.yview)
        self.flist.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.flist.pack(side="left", fill="both", expand=True)
        self._bind_drop(p, pv, box, self.flist)
        self.flist.tag_configure("name", font=ui(11, True), foreground=T["text"])
        self.flist.tag_configure("meta", foreground=T["muted"])
        self.flist.tag_configure("bad", foreground=T["danger"])
        self.flist.tag_configure("empty", foreground=T["faint"])
        self.flist.configure(state="disabled")

        self.stat = tk.Label(p, text="", bg=T["bg"], fg=T["muted"], font=ui(11))
        self.stat.pack(anchor="w", pady=(8, 0))
        return p

    def _pick_files(self):
        ps = filedialog.askopenfilenames(
            title="选择素材（可多选）",
            filetypes=[("Nikon RAW 素材", "*.NEV *.R3D *.NRD *.NEF"), ("所有文件", "*.*")])
        for x in ps:
            if x not in self.files:
                self.files.append(x)
        self._refresh_files()
        self._autofill_out()

    def _pick_dir(self):
        d = filedialog.askdirectory(title="选择装着素材的文件夹")
        if not d:
            return
        n = 0
        for rt, _dirs, names in os.walk(d):
            for f in names:
                if f.lower().endswith((".nev", ".r3d", ".nrd", ".nef")):
                    x = os.path.join(rt, f)
                    if x not in self.files:
                        self.files.append(x)
                        n += 1
        self._refresh_files()
        self._autofill_out()
        if n == 0:
            messagebox.showinfo("这个文件夹里没有素材",
                                "没找到 .NEV / .R3D 文件。\n确认一下是不是选错文件夹了？")

    def _clear(self):
        self.files = []
        self._refresh_files()

    def _bind_drop(self, *widgets):
        """让第 1 步整块都能接住拖拽。"""
        if not HAVE_DND:
            return

        def on_drop(e):
            files, dirs = core.collect_dropped(e.data, self.root)
            added = 0
            for p in files:
                if p not in self.files:
                    self.files.append(p); added += 1
            for d in dirs:
                for base, _sub, names in os.walk(d):
                    for n in names:
                        if os.path.splitext(n)[1].lower() in core.DROP_EXTS:
                            q = os.path.join(base, n)
                            if q not in self.files:
                                self.files.append(q); added += 1
            if added:
                self._autofill_out()
                self._refresh_files()
            return getattr(e, "action", "copy")

        for w in widgets:
            core.enable_drop(w, on_drop)

    def _refresh_preview(self):
        """第一张素材的缩略图 + 格式 + 方向；没有 Pillow 就只给文字，不炸。"""
        try:
            if not self.files:
                self._pv_photo = None
                self.pv_img.config(image="", text="还没有素材", width=26, height=6)
                self.pv_info.config(text="选好素材后这里显示预览")
                return
            p0 = self.files[0]
            try:
                kind = friendly_ident(core.identity_text(p0))
            except Exception:
                kind = "（读不出格式）"
            lines = [os.path.basename(p0), kind]
            if len(self.files) > 1:
                lines.append(f"共 {len(self.files)} 个，这里只预览第 1 个")
            if not core.HAVE_PIL:
                self._pv_photo = None
                self.pv_img.config(image="", text="未装 Pillow\n无法预览", width=26, height=6)
                self.pv_info.config(text="\n".join(lines))
                return
            r = None
            try:
                r = core.find_embedded_jpeg(p0)
            except Exception:
                r = None
            if not r:
                self._pv_photo = None
                self.pv_img.config(image="", text="无内嵌预览", width=26, height=6)
                self.pv_info.config(text="\n".join(lines))
                return
            _area, im, nbytes = r
            im.thumbnail((176, 100))
            self._pv_photo = core.ImageTk.PhotoImage(im)
            self.pv_img.config(image=self._pv_photo, text="", width=im.width, height=im.height)
            lines.append(f"内嵌预览 {nbytes // 1024} KB")
            self.pv_info.config(text="\n".join(lines))
        except Exception:
            pass

    def _refresh_files(self):
        self._refresh_preview()
        self.flist.configure(state="normal")
        self.flist.delete("1.0", "end")
        if not self.files:
            self.flist.insert("end", "还没有选任何素材。\n点上面的「选择文件…」或「选择整个文件夹…」。", "empty")
            self.stat.configure(text="已选 0 个")
        else:
            for p in self.files[:300]:
                try:
                    sz = os.path.getsize(p)
                except Exception:
                    sz = 0
                name = os.path.basename(p)
                kind = friendly_ident(core.identity_text(p))
                bad = "无法读取" in kind or "未找到" in kind or kind.startswith("未知")
                self.flist.insert("end", name, "name")
                self.flist.insert("end", f"    {fmt_size(sz)}    {kind}\n", "bad" if bad else "meta")
            if len(self.files) > 300:
                self.flist.insert("end", f"…… 还有 {len(self.files) - 300} 个，未在此列出（照样会处理）\n", "meta")
            total = 0
            for p in self.files:
                try:
                    total += os.path.getsize(p)
                except Exception:
                    pass
            self.stat.configure(text=f"已选 {len(self.files)} 个，共 {fmt_size(total)}")
        self.flist.configure(state="disabled")
        self._autofill_out()

    def _autofill_out(self):
        if self.files and not self._out_user_set:
            self.outdir.set(os.path.join(os.path.dirname(self.files[0]), "R3D输出"))

    # ---------------- 第 2 步 ----------------
    def _page_mode(self):
        p = tk.Frame(self.inner, bg=T["bg"])
        self._h1(p, "第 2 步 · 你想怎么处理？")
        self._p(p, "四种都会把后缀改成 .R3D。区别只在两件事：\n"
                   "① 打开是灰片还是正常画面　② 色彩更贴近谁（R3D NE / Komodo / 自定义）")

        self.cards[MODE_R3D] = self._card(
            p, MODE_R3D, "改成 NR3D 格式", "灰片",
            "把文件里的格式标识改成 NR3D（注意：这是 NR3D 格式，不是 R3D NE 那种原生文件）。\n"
            "剪辑软件会把它当 R3D 素材读。改完之后打开是灰片 —— 要自己套 LUT 或调色。")
        self.cards[MODE_COLOR] = self._card(
            p, MODE_COLOR, "自动拟合色彩", "推荐 · 不灰片",
            "不改格式标识，只把 ZR 原生的色彩信息自动拟合进去，后缀同样改成 .R3D。\n"
            "改完之后打开不是灰片，画面直接正常，拿来就能剪、最省事。")
        self.cards[MODE_KOMODO] = self._card(
            p, MODE_KOMODO, "贴近 Komodo 机型色彩", "要交付时选这个",
            "同样不改格式标识、打开不是灰片，但写进去的是「专门拟合 Komodo 机身直出」的那套。\n"
            "素材是 ZR/Z63 用一套、Z8/Z9/Z5II 用另一套，程序自己认，不用你选。")
        custom = self.cards[MODE_PRESET] = self._card(
            p, MODE_PRESET, "用自定义预设", "进阶 · 完整版共用",
            "从完整版保存的预设里挑一套写进去（基准 / 浓色 / 淡色 / 增艳 / 素彩，\n"
            "以及你自己存的那套）。灰卡中性，只改彩色倾向。")
        # 卡内嵌预设下拉：选这张卡时才可用
        row = tk.Frame(custom["inner"], bg=T["surface"])
        row.pack(fill="x", pady=(8, 0))
        tk.Label(row, text="预设：", bg=T["surface"], fg=T["muted"], font=ui(11)).pack(side="left")
        try:
            import nr_presets as _np
            names = [i["name"] for i in _np.all_presets()[0]]
        except Exception:
            names = []
        self._preset_box = ttk.Combobox(row, textvariable=self.preset_var,
                                        values=names, state="disabled", width=22)
        self._preset_box.pack(side="left", padx=(6, 0))
        if names:
            self.preset_var.set(names[0])
        self._paint_cards()

        more = tk.Frame(p, bg=T["bg"])
        more.pack(fill="x", pady=(10, 0))
        tk.Label(more, text="想自己调矩阵、方向、字段？", bg=T["bg"], fg=T["muted"],
                 font=ui(11)).pack(side="left")
        tk.Button(more, text="打开完整版界面", command=self._open_advanced,
                  bg=T["bg"], fg=T["strong"], activebackground=T["subtle"], relief="flat",
                  bd=0, padx=6, pady=2, font=ui(11, True), cursor="hand2",
                  highlightthickness=0).pack(side="left")
        return p

    def _card(self, parent, key, title, badge, desc):
        outer = tk.Frame(parent, bg=T["surface"], highlightthickness=1,
                         highlightbackground=T["border"], cursor="hand2")
        outer.pack(fill="x", pady=(9, 0))
        bar = tk.Frame(outer, bg=T["surface"], width=5)
        bar.pack(side="left", fill="y")
        inner = tk.Frame(outer, bg=T["surface"])
        inner.pack(side="left", fill="both", expand=True, padx=16, pady=10)
        top = tk.Frame(inner, bg=T["surface"])
        top.pack(fill="x")
        t = tk.Label(top, text=title, bg=T["surface"], fg=T["text"], font=ui(14, True))
        t.pack(side="left")
        bdg = None
        if badge:
            bdg = tk.Label(top, text=badge, bg=T["soft"], fg=T["strong"], font=ui(10, True),
                           padx=8, pady=1)
            bdg.pack(side="left", padx=(10, 0))
        tick = tk.Label(top, text="", bg=T["surface"], fg=T["strong"], font=ui(13, True))
        tick.pack(side="right")
        d = tk.Label(inner, text=desc, bg=T["surface"], fg=T["muted"], font=ui(11),
                     justify="left", anchor="w", wraplength=640)
        d.pack(fill="x", pady=(6, 0))
        self._wrap_labels.append((d, 150))     # 卡片左右各 16 padding + 选择条
        w = dict(outer=outer, bar=bar, inner=inner, top=top, title=t, badge=bdg,
                 tick=tick, desc=d)
        _walk_bind(outer, lambda e, k=key: self._set_mode(k))
        return w

    def _set_mode(self, key):
        self.mode = key
        if hasattr(self, "_preset_box"):
            self._preset_box.configure(state="readonly" if key == MODE_PRESET else "disabled")
        self._paint_cards()

    def _paint_cards(self):
        for key, w in self.cards.items():
            on = (key == self.mode)
            bg = T["soft"] if on else T["surface"]
            for k in ("outer", "inner", "top", "title", "desc"):
                try:
                    w[k].configure(bg=bg)
                except Exception:
                    pass
            if w["badge"] is not None:
                w["badge"].configure(bg=T["surface"] if on else T["subtle"],
                                     fg=T["strong"] if on else T["muted"])
            w["bar"].configure(bg=T["strong"] if on else T["surface"])
            w["outer"].configure(highlightbackground=T["strong"] if on else T["border"])
            w["tick"].configure(text="✓ 已选" if on else "", bg=bg)

    def _open_advanced(self):
        exe = sys.executable
        script = os.path.join(HERE, "nev2r3d_gui.py")
        try:
            if core.IS_MAC:
                subprocess.Popen([exe, script])
            else:
                subprocess.Popen([exe, script], creationflags=0x00000008)  # DETACHED_PROCESS
        except Exception as e:
            messagebox.showerror("打不开", f"启动完整版失败：{e}")

    # ---------------- 第 3 步 ----------------
    def _page_out(self):
        p = tk.Frame(self.inner, bg=T["bg"])
        self._h1(p, "第 3 步 · 结果放哪里？")
        self._p(p, "默认放在第一个素材旁边的「R3D输出」文件夹里。想换就点「换一个地方」。")

        self.outdir = tk.StringVar()
        self._out_user_set = False
        row = tk.Frame(p, bg=T["bg"])
        row.pack(fill="x", pady=(16, 0))
        ent = tk.Entry(row, textvariable=self.outdir, bg=T["surface"], fg=T["text"],
                       relief="flat", bd=0, font=ui(11), readonlybackground=T["surface"],
                       highlightthickness=1, highlightbackground=T["border"], insertbackground=T["text"])
        ent.configure(state="readonly")
        ent.pack(side="left", fill="x", expand=True, ipady=8, padx=(0, 10))
        self._big_btn(row, "换一个地方…", self._pick_out).pack(side="left")

        self.overwrite = tk.BooleanVar(value=False)
        c = tk.Checkbutton(p, text="同名文件已经存在时，直接覆盖它", variable=self.overwrite,
                           bg=T["bg"], fg=T["text"], activebackground=T["bg"],
                           activeforeground=T["text"], selectcolor=T["surface"],
                           font=ui(11), bd=0, highlightthickness=0, anchor="w")
        c.pack(anchor="w", pady=(20, 0))
        lb2 = tk.Label(p, text="不勾选（默认）：同名的会自动加 -1、-2，绝不会覆盖你已有的文件。",
                       bg=T["bg"], fg=T["muted"], font=ui(11), justify="left",
                       anchor="w", wraplength=620)
        lb2.pack(anchor="w", padx=(26, 0))
        self._wrap_labels.append((lb2, 80))

        lb3 = tk.Label(p, text="目录里会顺带写一份「转换报告.txt」，用大白话记录每个文件变成了什么格式，"
                               "方便你核对。", bg=T["bg"], fg=T["faint"], font=ui(11),
                        justify="left", anchor="w", wraplength=620)
        lb3.pack(anchor="w", pady=(18, 0))
        self._wrap_labels.append((lb3, 60))
        return p

    def _pick_out(self):
        d = filedialog.askdirectory(title="选择输出位置")
        if d:
            self.outdir.set(d)
            self._out_user_set = True

    # ---------------- 第 4 步 ----------------
    def _page_go(self):
        p = tk.Frame(self.inner, bg=T["bg"])
        self._h1(p, "第 4 步 · 确认一下，然后开始")
        self._p(p, "看完没问题就点右下角的「开始转换」。中途可以取消，已完成的文件会保留。")

        self.sumbox = tk.Frame(p, bg=T["surface"], highlightthickness=1,
                               highlightbackground=T["border"])
        self.sumbox.pack(fill="x", pady=(14, 0))
        self.sum_rows = {}
        for key, cap in (("n", "要处理"), ("mode", "做法"), ("out", "存到"), ("src", "原文件")):
            r = tk.Frame(self.sumbox, bg=T["surface"])
            r.pack(fill="x", padx=16, pady=(10 if key == "n" else 6, 0))
            tk.Label(r, text=cap, bg=T["surface"], fg=T["faint"], font=ui(11),
                     width=6, anchor="w").pack(side="left")
            v = tk.Label(r, text="—", bg=T["surface"], fg=T["text"], font=ui(12),
                         anchor="w", justify="left", wraplength=560)
            v.pack(side="left", fill="x", expand=True)
            self.sum_rows[key] = v
            self._wrap_labels.append((v, 140))
        tk.Frame(self.sumbox, bg=T["surface"], height=12).pack()

        self.pb = ttk.Progressbar(p, style="S.Horizontal.TProgressbar", mode="determinate")
        self.pb.pack(fill="x", pady=(16, 6))
        self.cur = tk.Label(p, text="", bg=T["bg"], fg=T["muted"], font=ui(11), anchor="w")
        self.cur.pack(fill="x")

        self.res = tk.Text(p, height=8, bg=T["surface"], fg=T["text"], bd=0, font=ui(11),
                           wrap="word", padx=14, pady=10, relief="flat",
                           highlightthickness=1, highlightbackground=T["border"])
        self.res.pack(fill="both", expand=True, pady=(10, 0))
        self.res.tag_configure("ok", foreground=T["success"])
        self.res.tag_configure("err", foreground=T["danger"])
        self.res.tag_configure("dim", foreground=T["muted"])
        self.res.tag_configure("big", font=ui(13, True), foreground=T["text"])
        self.res.configure(state="disabled")
        self.res.configure(state="normal")
        self.res.insert("end", "点右下角「开始转换」，每个文件的结果会显示在这里。"
                               "哪个成功了、变成了什么格式、哪个失败了为什么，都会写清楚。", "dim")
        self.res.configure(state="disabled")
        self.pb.pack_forget()
        return p

    def _refresh_summary(self):
        n = len(self.files)
        total = 0
        for f in self.files:
            try:
                total += os.path.getsize(f)
            except Exception:
                pass
        self.sum_rows["n"].configure(text=f"{n} 个素材，共 {fmt_size(total)}")
        self.sum_rows["mode"].configure(
            text=MODE_TEXT.get(self.mode, MODE_TEXT[MODE_COLOR]) + "　（后缀 .R3D）")
        self.sum_rows["out"].configure(text=self.outdir.get() or "（还没选）")
        self.sum_rows["src"].configure(text="只读，不会被修改、不会被删除")

    # ---------------- 流程 ----------------
    def _goto(self, i):
        self.page = max(0, min(len(self.pages) - 1, i))
        for k, pg in enumerate(self.pages):
            if k == self.page:
                pg.grid()
                pg.tkraise()
            else:
                pg.grid_remove()
        if self.page == 3:
            self._refresh_summary()
        self.bar.set_active(self.page)
        self._sync_buttons()
        # 换页回到顶部：上一步滚到底，下一步不该从半截开始
        try:
            self.inner.update_idletasks()
            self._canvas.yview_moveto(0)
            self._sync_body_scroll()
        except Exception:
            pass

    def _sync_buttons(self):
        if self.phase == "running":
            self.hint.configure(text="")
            self.btn_prev.configure(text="取消", state="normal",
                                    bg=T["surface"], fg=T["danger"])
            self.btn_next.configure(text="转换中…", state="disabled",
                                    bg=T["border_hi"], cursor="arrow")
            return
        if self.phase == "done":
            self.hint.configure(text="")
            self.btn_prev.configure(text="打开输出文件夹", state="normal",
                                    bg=T["surface"], fg=T["text"])
            self.btn_next.configure(text="再处理一批", state="normal",
                                    bg=T["strong"], cursor="hand2")
            return
        at_first = self.page == 0
        self.btn_prev.configure(text="← 上一步",
                                fg=(T["faint"] if at_first else T["text"]),
                                bg=(T["bg"] if at_first else T["surface"]),
                                state=("disabled" if at_first else "normal"))
        self.btn_next.configure(text=("开始转换" if self.page == 3 else "下一步 →"),
                                bg=T["strong"], state="normal", cursor="hand2")
        self.hint.configure(text=("点右下角就开始，随时能取消" if self.page == 3 else ""))

    def _prev(self):
        if self.phase == "running":
            self.cancel = True
            self.btn_prev.configure(state="disabled", text="正在停…")
            return
        if self.phase == "done":
            self._open_dir()
            return
        if self.page > 0:
            self._goto(self.page - 1)

    def _next(self):
        if self.phase == "done":
            self._reset()
            return
        if self.phase == "running":
            return
        if self.page == 0:
            if not self.files:
                self._flash("还没选素材呢，先点「选择文件…」")
                return
        if self.page == 1:
            pass
        if self.page == 2:
            if not self.outdir.get().strip():
                self._flash("还没选输出位置")
                return
        if self.page == 3:
            self._start()
            return
        self._goto(self.page + 1)

    def _flash(self, msg):
        self.hint.configure(text=msg, fg=T["danger"])
        self.root.after(2600, lambda: self.hint.configure(fg=T["muted"],
                                                          text="点右下角就开始，随时能取消"
                                                               if self.page == 3 else ""))

    def _reset(self):
        self.phase = "edit"
        self.result = None
        self.cancel = False
        self.files = []
        self._out_user_set = False
        self.outdir.set("")
        self._refresh_files()
        self.res.configure(state="normal")
        self.res.delete("1.0", "end")
        self.res.configure(state="disabled")
        self.pb["value"] = 0
        self.cur.configure(text="")
        self._goto(0)

    def _log_res(self, text, tag=None):
        self.res.configure(state="normal")
        self.res.insert("end", text + "\n", (tag,) if tag else ())
        self.res.see("end")
        self.res.configure(state="disabled")

    def _start(self):
        out = self.outdir.get().strip()
        try:
            os.makedirs(out, exist_ok=True)
            probe = os.path.join(out, ".nraw2nr3d_write_test")
            with open(probe, "w") as f:
                f.write("ok")
            os.remove(probe)
        except Exception as e:
            messagebox.showerror("这个位置存不了",
                                 f"{out}\n\n原因：{e}\n\n换个地方试试（比如 D 盘某个文件夹）。")
            return
        srcs = list(self.files)
        if not srcs:
            return
        o = core.Opts()
        o.ext = ".R3D"                     # 三种做法都把后缀改成 .R3D
        o.do_fourcc = (self.mode == MODE_R3D)
        # 只有「改成 NR3D 格式」动 fourcc；两种拟合做法都保持 NRAW 头，所以不灰片
        o.matrix_mode = "komodo" if self.mode == MODE_KOMODO else "r3dne"
        if self.mode == MODE_PRESET:
            # 和完整版一样直接带 body，不靠名字二次查库（目录矩阵也不在库里）
            import nr_presets as _np
            nm = (self.preset_var.get() or "").strip()
            it = _np.find(nm) if nm else None
            if it is None:
                messagebox.showerror("没选预设", "请先在「用自定义预设」卡里选一套。")
                return
            o.matrix_mode = "custom"
            o.matrix_preset = nm
            o.matrix_body = it["body"]
        o.overwrite = bool(self.overwrite.get())
        o.on_exists = "overwrite" if o.overwrite else "unique"
        o.rename = "{stem}"

        self.phase = "running"
        self.cancel = False
        self.pb.configure(maximum=len(srcs), value=0)
        if not self.pb.winfo_ismapped():
            self.pb.pack(fill="x", pady=(16, 6), before=self.cur)
        self.res.configure(state="normal")
        self.res.delete("1.0", "end")
        self.res.configure(state="disabled")
        self.cur.configure(text="准备中…")
        self._sync_buttons()
        self._log_res(f"开始处理 {len(srcs)} 个文件 → {out}", "dim")

        q = self.q

        def work():
            ok = fail = 0
            errs, rows = [], []
            for i, src in enumerate(srcs, 1):
                if self.cancel:
                    q.put(("line", (None, "", "", "已取消，后续文件未处理")))
                    break
                q.put(("cur", f"正在处理（{i}/{len(srcs)}）：{os.path.basename(src)}"))
                try:
                    r = core.apply_file(src, out, o, progress=lambda: None)
                    ok += 1
                    rows.append((os.path.basename(src), os.path.basename(r["dst"]),
                                 friendly_ident(r.get("identity", "?")), ""))
                    q.put(("line", (True, os.path.basename(src), os.path.basename(r["dst"]),
                                    friendly_ident(r.get("identity", "?")))))
                except Exception as e:
                    fail += 1
                    errs.append(f"{os.path.basename(src)}：{e}")
                    rows.append((os.path.basename(src), "", "", str(e)))
                    q.put(("line", (False, os.path.basename(src), "", str(e))))
            try:
                self._write_report(out, o, rows, ok, fail)
            except Exception:
                pass
            q.put(("done", (ok, fail, errs)))

        threading.Thread(target=work, daemon=True).start()

    def _write_report(self, out, o, rows, ok, fail):
        """大白话报告：给人看，不是给程序看。"""
        lines = [
            "NEV → R3D 小助手 · 转换报告",
            "=" * 34,
            f"时间：{time.strftime('%Y-%m-%d %H:%M:%S')}",
            f"做法：{MODE_TEXT.get(self.mode, MODE_TEXT[MODE_COLOR])}"
            + (f"（{self.preset_var.get()}）" if self.mode == MODE_PRESET else ""),
            f"结果：成功 {ok} 个，失败 {fail} 个",
            "",
            "逐个文件（产物格式是从文件本身读出来的，不是按开关猜的）：",
        ]
        for src, dst, ident, err in rows:
            if dst:
                lines.append(f"  [OK]  {src}")
                lines.append(f"        → {dst}")
                lines.append(f"        实际格式：{ident}")
            else:
                lines.append(f"  [失败] {src}")
                lines.append(f"        {err}")
        lines += ["", "原素材从未被修改。此报告可删除。"]
        path = os.path.join(out, "转换报告.txt")
        with open(path, "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")

    def _open_dir(self):
        d = self.outdir.get().strip()
        if not d or not os.path.isdir(d):
            return
        try:
            if core.IS_MAC:
                subprocess.Popen(["open", d])
            else:
                os.startfile(d)  # noqa: 仅 Windows
        except Exception as e:
            messagebox.showinfo("打不开文件夹", f"手动去这里吧：\n{d}\n\n（{e}）")

    # ---------------- 轮询 ----------------
    def _poll(self):
        try:
            if not self.root.winfo_exists():
                return
        except Exception:
            return
        try:
            while True:
                kind, msg = self.q.get_nowait()
                if kind == "cur":
                    self.cur.configure(text=msg)
                elif kind == "line":
                    okk, src, dst, info = msg
                    if okk is True:
                        self.cur.configure(text=f"处理中：{src}")
                        self._log_res(f"✔ {src}  →  {dst}", "ok")
                        self._log_res(f"    实际格式：{info}", "dim")
                    elif okk is False:
                        self._log_res(f"✘ {src}", "err")
                        self._log_res(f"    {info}", "err")
                    else:
                        self._log_res(f"— {info}", "dim")
                    if self.pb["value"] < self.pb["maximum"]:
                        self.pb["value"] += 1
                elif kind == "done":
                    self._finish(*msg)
        except queue.Empty:
            pass
        try:
            self._poll_job = self.root.after(100, self._poll)
        except Exception:
            pass

    def _finish(self, ok, fail, errs):
        self.phase = "done"
        self.cur.configure(text="")
        self._log_res("")
        if fail == 0 and ok > 0:
            self._log_res(f"全部搞定 ✔  {ok} 个文件都处理好了", "big")
            self._log_res(f"文件在：{self.outdir.get()}", "dim")
        elif ok == 0:
            self._log_res("一个都没成功，看看上面的原因。", "big")
        else:
            self._log_res(f"完成：成功 {ok} 个，失败 {fail} 个", "big")
            self._log_res("失败的文件原样没动，可以之后单独再试。", "dim")
        self._sync_buttons()
        self.result = (ok, fail, errs)


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    files, outdir = [], None
    i = 0
    while i < len(argv):
        if argv[i] == "--out" and i + 1 < len(argv):
            outdir = argv[i + 1]; i += 2; continue
        if argv[i] in ("-h", "--help"):
            print("用法：python nev2r3d_simple.py [素材文件…] [--out 输出目录]")
            return 0
        files.append(argv[i]); i += 1

    root = core.make_root()      # 有 tkinterdnd2 时这个 root 才支持拖拽
    wiz = Wizard(root, files=files, outdir=outdir)
    if os.environ.get("NEV2R3D_SIMPLE_SELFTEST") == "1":
        root.withdraw()
        root.update_idletasks()
        wiz.cards[MODE_COLOR].get("outer")  # 结构完整性
        wiz.cards[MODE_PRESET].get("outer")
        assert wiz._preset_box["values"], "预设下拉不该是空的"
        line = (f"SIMPLE SELFTEST OK v{VERSION} theme={core.CUR_THEME[0]} "
                f"pages={len(wiz.pages)} modes={len(wiz.cards)} font={core.F_UI} dnd={HAVE_DND}")
        # 打包后的 exe 没有控制台，用环境变量把结论落盘，供打包脚本核验
        conv = os.environ.get("NEV2R3D_SIMPLE_SELFTEST_CONVERT")
        if conv:
            try:
                src, out_dir, mode = (conv.split("|") + ["", ""])[:3]
                wiz.files = [src]
                wiz.outdir.set(out_dir)
                wiz._out_user_set = True
                wiz._set_mode(mode or MODE_COLOR)
                wiz._refresh_files()
                wiz._goto(3)
                root.after(50, wiz._poll)   # 自检里也要把队列泵起来
                wiz._start()
                t0 = time.time()
                while time.time() - t0 < 240 and wiz.phase != "done":
                    root.update()
                    time.sleep(0.05)
                root.update()
                line += f" convert={wiz.result}"
            except Exception as e:  # 自检不能把打包流程卡死
                line += f" convert=ERROR:{e}"
        print(line)
        outp = os.environ.get("NEV2R3D_SIMPLE_SELFTEST_OUT")
        if outp:
            try:
                open(outp, "w", encoding="utf-8").write(line + chr(10))
            except Exception:
                pass
        root.after(150, root.destroy)
        root.mainloop()
        return 0
    root.after(100, wiz._poll)
    root.protocol("WM_DELETE_WINDOW", lambda: _on_close(root, wiz))
    root.mainloop()
    return 0


def _on_close(root, wiz):
    if wiz.phase == "running" and not wiz.cancel:
        if not messagebox.askyesno("还在转换", "正在转换，确定要关掉吗？\n（已完成的文件会保留）"):
            return
        wiz.cancel = True
    root.destroy()


if __name__ == "__main__":
    _ensure_std_streams()
    sys.exit(main())
