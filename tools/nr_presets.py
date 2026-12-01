# -*- coding: utf-8 -*-
"""nr_presets.py — 颜色矩阵预设库（可命名、可长期保存、可导入导出）

设计口径
--------
「拟合谁」是一个可命名的目标，不是写死在代码里的 if-else。
内置两个预设（ZR 原生 A / Z8·Z5II 校准 D）只读，用户预设可自由增删改。

存放位置
--------
Windows  : %APPDATA%/NRAW2NR3D/presets.json
其他平台 : ~/.config/NRAW2NR3D/presets.json
（exe 打包后解压到临时目录，用 AppData 不会丢配置；迁移靠导出/导入）

预设结构
--------
{"id": "usr-3f2a", "name": "我的暖调胶片", "body": "00...", "builtin": false,
 "note": "比 Komodo 再暖一点", "created": "2026-12-01"}

body 是 37 B（1 B 前导 0x00 + 9×float32 大端）的 hex 字符串。
"""
import json, os, sys, time, uuid

BODY_LEN = 37
VERSION = 1

# 内置预设：body 由 nev2r3d_matrix 的常量算出，避免两处写死同一串 hex
def _builtin():
    try:
        import nev2r3d_matrix as base
    except Exception:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import nev2r3d_matrix as base
    import struct

    def ser(M):
        return (b"\x00" + struct.pack(">9f", *(M[i][j] for i in range(3)
                                               for j in range(3)))).hex()
    D = base._matmul3(base._matmul3(base.A_MAT, base._inv3(base.B_MAT)), base.C_MAT)
    # 不再内置「校准」类预设 —— 还原机型差异是矩阵模式「还原 R3D NE」的职责，
    # 它按文件头的源机型自动分支（B→A、C→D、A→保持）。
    # 预设若也放两条固定的，等于同一功能两个入口，还会误用：
    # C 源选了「ZR 原生 A」就是主动放弃校准。
    out = []
    # 风格组：绝对矩阵，直接替换。色温类会染色中性灰（这就是暖的定义），
    # 柔和类行和=1，灰轴纹丝不动。
    for _nm, _key, _note in base.STYLE_PRESETS:
        out.append({
            "id": "style-" + _key,
            "name": _nm,
            "body": ser(base.STYLE_MATS[_key]),
            "builtin": True,
            "note": _note,
        })
    return out


def store_path():
    """预设文件路径；目录不存在就建。"""
    if sys.platform == "win32":
        root = os.environ.get("APPDATA") or os.path.expanduser("~")
        d = os.path.join(root, "NRAW2NR3D")
    else:
        d = os.path.join(os.path.expanduser("~"), ".config", "NRAW2NR3D")
    return os.path.join(d, "presets.json")


def _valid_body(hexstr):
    try:
        b = bytes.fromhex(hexstr)
    except Exception:
        return False
    return len(b) == BODY_LEN and b[0] == 0


def load_user():
    """读用户预设；坏文件不炸，退回空列表并在返回里带上告警。"""
    p = store_path()
    if not os.path.isfile(p):
        return [], None
    try:
        with open(p, encoding="utf-8") as f:
            obj = json.load(f)
    except Exception as e:
        return [], f"预设文件读不出来（{type(e).__name__}），已按空处理：{p}"
    items = obj.get("presets") if isinstance(obj, dict) else obj
    if not isinstance(items, list):
        return [], f"预设文件格式不对，已按空处理：{p}"
    out, bad = [], 0
    for it in items:
        if not isinstance(it, dict):
            bad += 1; continue
        name, body = it.get("name"), it.get("body")
        if not name or not _valid_body(body):
            bad += 1; continue
        out.append({
            "id": it.get("id") or ("usr-" + uuid.uuid4().hex[:8]),
            "name": str(name)[:60],
            "body": body.lower(),
            "builtin": False,
            "note": str(it.get("note") or "")[:200],
            "created": it.get("created") or "",
        })
    warn = f"预设文件里 {bad} 条无效已跳过" if bad else None
    return out, warn


def save_user(presets):
    """写用户预设（只写非内置的）。先写临时文件再替换，避免写一半断电留残file。"""
    p = store_path()
    os.makedirs(os.path.dirname(p), exist_ok=True)
    payload = {"version": VERSION,
               "presets": [{k: v for k, v in it.items() if k != "builtin"}
                           for it in presets if not it.get("builtin")]}
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1)
    os.replace(tmp, p)
    return p


def all_presets():
    """内置在前、用户在后。返回 (列表, 告警)。"""
    user, warn = load_user()
    return _builtin() + user, warn


def find(key):
    """按 id 或 name 找一个预设（先 id 后 name）。"""
    items, _ = all_presets()
    for it in items:
        if it["id"] == key:
            return it
    for it in items:
        if it["name"] == key:
            return it
    return None


def add(name, body, note=""):
    """新增用户预设；重名拒绝（返回 None, 原因）。"""
    name = (name or "").strip()
    if not name:
        return None, "名称不能为空"
    if len(name) > 60:
        return None, "名称太长（最多 60 字）"
    if not _valid_body(body):
        return None, "矩阵必须是 37 B、以 00 开头的 hex"
    user, _w = load_user()
    if any(it["name"] == name for it in user) or \
       any(it["name"] == name for it in _builtin()):
        return None, f"已有同名预设：{name}"
    it = {"id": "usr-" + uuid.uuid4().hex[:8], "name": name,
          "body": body.lower(), "builtin": False, "note": (note or "")[:200],
          "created": time.strftime("%Y-%m-%d")}
    user.append(it)
    save_user(user)
    return it, None


def update(pid, name=None, body=None, note=None):
    user, _w = load_user()
    for it in user:
        if it["id"] == pid:
            if name is not None:
                name = name.strip()
                if not name:
                    return None, "名称不能为空"
                if any(o["name"] == name and o["id"] != pid for o in user) or \
                   any(o["name"] == name for o in _builtin()):
                    return None, f"已有同名预设：{name}"
                it["name"] = name[:60]
            if body is not None:
                if not _valid_body(body):
                    return None, "矩阵必须是 37 B、以 00 开头的 hex"
                it["body"] = body.lower()
            if note is not None:
                it["note"] = note[:200]
            save_user(user)
            return it, None
    return None, "只能改自己建的预设（内置预设只读）"


def delete(pid):
    user, _w = load_user()
    keep = [it for it in user if it["id"] != pid]
    if len(keep) == len(user):
        return False, "找不到该预设，或它是内置预设（只读）"
    save_user(keep)
    return True, None


def export_to(path):
    items, _w = all_presets()
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"version": VERSION, "presets": items}, f, ensure_ascii=False, indent=1)
    return len(items)


def import_from(path, overwrite_names=False):
    """导入外部预设文件。重名默认跳过；overwrite_names=True 时覆盖同名的用户预设。"""
    with open(path, encoding="utf-8") as f:
        obj = json.load(f)
    items = obj.get("presets") if isinstance(obj, dict) else obj
    if not isinstance(items, list):
        raise ValueError("文件里没有 presets 列表")
    user, _w = load_user()
    by_name = {it["name"]: it for it in user}
    builtin_names = {it["name"] for it in _builtin()}
    added = updated = skipped = rejected = 0
    for it in items:
        if not isinstance(it, dict):
            rejected += 1; continue
        name, body = it.get("name"), it.get("body")
        if not name or not _valid_body(body):
            rejected += 1; continue
        name = str(name).strip()[:60]
        if name in builtin_names:
            skipped += 1; continue
        if name in by_name:
            if overwrite_names:
                target = by_name[name]
                target["body"] = body.lower()
                if it.get("note"):
                    target["note"] = str(it["note"])[:200]
                updated += 1
            else:
                skipped += 1
            continue
        user.append({"id": "usr-" + uuid.uuid4().hex[:8], "name": name,
                     "body": body.lower(), "builtin": False,
                     "note": str(it.get("note") or "")[:200],
                     "created": it.get("created") or time.strftime("%Y-%m-%d")})
        by_name[name] = user[-1]
        added += 1
    save_user(user)
    return {"added": added, "updated": updated, "skipped": skipped, "rejected": rejected}


def scan_matrices(root, limit=200):
    """扫一个目录（不递归），把每个 .R3D/.NEV 帧头里的 0012 读成一套矩阵。

    返回 (presets, problems)：
      presets  形如 {"id": "dir:<绝对路径>", "name": <文件名>, "body": hex,
                    "builtin": False, "note": "来自 <目录>", "created": "", "from_dir": True}
    这些是**临时预设**，只活在内存里，不写进 presets.json；
    用户想长期保留，得在界面上「另存为」一次。
    """
    try:
        import nev2r3d_matrix as base
    except Exception:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import nev2r3d_matrix as base

    presets, problems = [], []
    if not root or not os.path.isdir(root):
        return presets, [f"目录不存在：{root}"]
    names = sorted(n for n in os.listdir(root)
                   if os.path.splitext(n)[1].lower() in (".r3d", ".nev"))
    if len(names) > limit:
        problems.append(f"文件太多（{len(names)}），只取前 {limit} 个")
        names = names[:limit]
    seen = set()
    for n in names:
        p = os.path.join(root, n)
        try:
            M = base._src_matrix(p)
            kind = base.src_kind(M)
            body = base.ser_mat(M).hex()
        except Exception as e:
            problems.append(f"{n}：{type(e).__name__}（没有可读的 0012）")
            continue
        key = body
        if key in seen:
            continue
        seen.add(key)
        presets.append({
            "id": "dir:" + os.path.abspath(p),
            "name": os.path.splitext(n)[0][:60],
            "body": body,
            "builtin": False,
            "note": f"目录矩阵 · 源档位 {kind or '未知'}",
            "created": "",
            "from_dir": True,
        })
    return presets, problems


def app_root():
    """程序"自己"所在的目录。

    - 脚本运行：包根（tools/ 的上一级），也就是 tools/、matrices/ 的兄弟
    - PyInstaller 打包：**exe 所在目录**，不是 sys._MEIPASS 那个临时解压目录 ——
      否则用户把 .R3D 丢进 exe 旁边的 matrices/ 也读不到。
    """
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def default_matrix_dir():
    """约定的自动扫描目录：程序旁边的 matrices/（有就自动读，没有就忽略）。"""
    return os.path.join(app_root(), "matrices")


def describe(it):
    """一句话说明这个预设是干嘛的，给 UI 用。"""
    if it.get("builtin"):
        return it.get("note") or "内置预设"
    return it.get("note") or "自定义预设"
