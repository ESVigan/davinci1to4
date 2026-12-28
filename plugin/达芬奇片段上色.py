# -*- coding: utf-8 -*-
"""Workflow Integration (Python/UIManager) version of the Resolve colour tool.

Install this file under:
  C:\\ProgramData\\Blackmagic Design\\DaVinci Resolve\\Support\\Workflow Integration Plugins\\
and put the ResolveColorToolSupport folder (export_batch.py) next to it.
Open from Workspace > Workflow Integrations after restarting Resolve Studio.
"""
import json
import os
import subprocess
import sys
import time
import traceback
import uuid

try:
    SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
except Exception:
    SCRIPT_DIR = r"C:\ProgramData\Blackmagic Design\DaVinci Resolve\Support\Workflow Integration Plugins"
SUPPORT_DIR = os.path.join(SCRIPT_DIR, "ResolveColorToolSupport")
EXPORT_HELPER = os.path.join(SUPPORT_DIR, "export_batch.py")
SUBTITLE_HELPER = os.path.join(SUPPORT_DIR, "subtitle_worker.py")
def loaded_script_library_paths():
    """Return the actual fusionscript.dll already loaded in this process."""
    found = []
    try:
        import ctypes
        kernel = ctypes.windll.kernel32
        psapi = ctypes.windll.psapi
        kernel.GetCurrentProcess.restype = ctypes.c_void_p
        handle = kernel.GetCurrentProcess()
        modules = (ctypes.c_void_p * 4096)()
        needed = ctypes.c_ulong()
        if not psapi.EnumProcessModules(ctypes.c_void_p(handle), modules,
                                        ctypes.sizeof(modules), ctypes.byref(needed)):
            return found
        count = min(4096, needed.value // ctypes.sizeof(ctypes.c_void_p))
        for index in range(count):
            buf = ctypes.create_unicode_buffer(32768)
            if psapi.GetModuleFileNameExW(ctypes.c_void_p(handle),
                                          ctypes.c_void_p(modules[index]),
                                          buf, len(buf)):
                if os.path.basename(buf.value).lower() == 'fusionscript.dll':
                    found.append(buf.value)
    except (AttributeError, ImportError, OSError, ValueError):
        pass
    return found


def candidate_roots(paths):
    roots = []
    for path in paths:
        if not path or not isinstance(path, str) or not os.path.isabs(path):
            continue
        name = os.path.basename(path).lower()
        if name == 'resolve.exe':
            root = os.path.dirname(path)
        elif name == 'resolvepython.exe':
            root = os.path.dirname(os.path.dirname(path))
        elif name == 'fusionscript.dll':
            root = os.path.dirname(path)
        elif name == 'fuscript.exe':
            root = os.path.dirname(path)
        else:
            continue
        root = os.path.normpath(root)
        if root.casefold() not in [item.casefold() for item in roots]:
            roots.append(root)
    roots.append(os.path.join(os.environ.get('ProgramFiles', r'C:\Program Files'),
                              'Blackmagic Design', 'DaVinci Resolve'))
    return roots


def resolve_runtime():
    paths = []
    # In the Workflow Integration host sys.modules entries can be named
    # "built-in" (and sys.executable is fuscript.exe), so ask Windows for the
    # module that is actually loaded in this process first.
    paths.extend(loaded_script_library_paths())
    for module_name in ('fusionscript', 'DaVinciResolveScript'):
        module = sys.modules.get(module_name)
        path = getattr(module, '__file__', None)
        if not path:
            path = getattr(getattr(module, '__spec__', None), 'origin', None)
        if path:
            paths.append(path)
    try:
        import ctypes
        buf = ctypes.create_unicode_buffer(32768)
        size = ctypes.windll.kernel32.GetModuleFileNameW(None, buf, len(buf))
        if 0 < size < len(buf):
            paths.append(buf.value)
    except (ImportError, AttributeError, OSError):
        pass
    paths.append(sys.executable)
    paths.append(os.environ.get('RESOLVE_SCRIPT_LIB'))
    roots = candidate_roots(paths)
    for root in roots:
        python = os.path.join(root, 'ResolvePython', 'ResolvePython.exe')
        lib = os.path.join(root, 'fusionscript.dll')
        if os.path.isfile(python) and os.path.isfile(lib):
            break
    else:
        raise RuntimeError('找不到达芬奇组件。请确认达芬奇安装完整，或反馈已检查位置：' + '；'.join(roots))
    env = os.environ.copy()
    env['RESOLVE_SCRIPT_LIB'] = lib
    env['PATH'] = root + os.pathsep + env.get('PATH', '')
    scripting = os.path.join(os.environ.get('ProgramData', r'C:\ProgramData'), 'Blackmagic Design',
                             'DaVinci Resolve', 'Support', 'Developer', 'Scripting')
    modules = os.path.join(scripting, 'Modules')
    if os.path.isdir(modules):
        env['RESOLVE_SCRIPT_API'] = scripting
        env['PYTHONPATH'] = modules + (os.pathsep + env['PYTHONPATH'] if env.get('PYTHONPATH') else '')
    return python, env


def launch_worker(helper, job_file):
    python, env = resolve_runtime()
    return subprocess.Popen([python, helper, job_file], cwd=os.path.dirname(os.path.dirname(python)), env=env,
                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))


APPDATA = os.environ.get("APPDATA") or os.path.expanduser("~")
USER_DIR = os.path.join(APPDATA, "Blackmagic Design", "DaVinci Resolve", "Support", "ResolveColorTool")
LABELS_FILE = os.path.join(USER_DIR, "labels.json")
CONFIG_FILE = os.path.join(USER_DIR, "settings.json")
JOB_FILE = os.path.join(USER_DIR, "export-job.json")
CANCEL_FILE = os.path.join(USER_DIR, "export-job.cancel")
SUBTITLE_JOB_FILE = os.path.join(USER_DIR, "subtitle-job.json")
SUBTITLE_RESULT_FILE = os.path.join(USER_DIR, "subtitle-result.json")
LOG_FILE = os.path.join(USER_DIR, "ui.log")
ACTIVE_WINDOWS_FILE = os.path.join(USER_DIR, "active-windows.json")
_INSTANCE_SUFFIX = uuid.uuid4().hex[:10]
WIN_ID = "com.local.resolve.colortool.export." + _INSTANCE_SUFFIX
COLOR_WIN_ID = "com.local.resolve.colortool.color." + _INSTANCE_SUFFIX
SUBTITLE_WIN_ID = "com.local.resolve.colortool.subtitle." + _INSTANCE_SUFFIX
DEFAULT_OUT_DIR = os.path.join(os.path.expanduser("~"), "Videos", "达芬奇批量导出")

PALETTE = [
    "Orange", "Apricot", "Yellow", "Lime", "Olive", "Green", "Teal", "Navy",
    "Blue", "Purple", "Violet", "Pink", "Tan", "Beige", "Brown", "Chocolate",
]
COLOR_ZH = {
    "Orange": "橙色", "Apricot": "杏色", "Yellow": "黄色", "Lime": "青柠色",
    "Olive": "橄榄绿", "Green": "绿色", "Teal": "青绿色", "Navy": "藏青色",
    "Blue": "蓝色", "Purple": "紫色", "Violet": "紫罗兰色", "Pink": "粉色",
    "Tan": "浅棕色", "Beige": "米色", "Brown": "棕色", "Chocolate": "巧克力色",
}
COLOR_HEX = {
    "Orange": "#e8913a", "Apricot": "#efab78", "Yellow": "#e3c14a", "Lime": "#a8c545",
    "Olive": "#7d8a45", "Green": "#5bae6a", "Teal": "#3eaead", "Navy": "#4e6fa3",
    "Blue": "#4e8fd6", "Purple": "#8d68d8", "Violet": "#a47ad8", "Pink": "#d87fa3",
    "Tan": "#b79b7e", "Beige": "#cbbd9f", "Brown": "#8a6a4f", "Chocolate": "#8a5a3f",
}
PANEL_BG = "#101010"
CARD_BG = "#1b1b1b"
FIELD_BG = "#0c0c0c"
BORDER = "#343434"
TEXT = "#d0d0d0"
MUTED = "#8d8d8d"
ACCENT = "#e04c52"
PRIMARY = "#49b5ae"
DEFAULT_LABELS = [
    {"id": "music", "name": "音乐", "color": "Purple"},
    {"id": "sfx", "name": "音效", "color": "Green"},
    {"id": "voice", "name": "人声", "color": "Yellow"},
    {"id": "video", "name": "视频素材", "color": "Blue"},
]
VARIANT_DEFS = [
    ("full", "有字幕有音乐"),
    ("noSub", "无字幕有音乐"),
    ("noMusic", "无字幕无音乐"),
    ("srt", "单独字幕（SRT）"),
]
STAGE_NAMES = {"full": "有字幕有音乐", "noSub": "无字幕有音乐", "noMusic": "无字幕无音乐", "srt": "单独字幕"}


def now_text():
    return time.strftime("%Y-%m-%d %H:%M:%S")


def log(message):
    try:
        os.makedirs(USER_DIR, exist_ok=True)
        with open(LOG_FILE, "a", encoding="utf-8") as handle:
            handle.write(now_text() + " " + str(message) + "\n")
    except Exception:
        pass


def load_json(path, default=None):
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return json.load(handle)
    except Exception:
        return default


def write_json(path, obj):
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8", newline="\n") as handle:
            json.dump(obj, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
        os.replace(tmp, path)
        return True
    except Exception:
        log("write_json failed: " + traceback.format_exc())
        return False


def load_labels():
    raw = load_json(LABELS_FILE, None)
    candidates = []
    if isinstance(raw, dict):
        candidates = raw.get("labels") or []
    elif isinstance(raw, list):
        candidates = raw
    good = []
    used = set()
    for entry in candidates:
        if not isinstance(entry, dict):
            continue
        lid = str(entry.get("id", ""))
        name = str(entry.get("name", "")).strip()
        color = str(entry.get("color", ""))
        if lid and name and color in PALETTE and lid not in used:
            used.add(lid)
            good.append({"id": lid, "name": name, "color": color})
    if len(good) == 4 and all(any(row["id"] == d["id"] for row in good) for d in DEFAULT_LABELS):
        ordered = []
        by_id = {row["id"]: row for row in good}
        for entry in DEFAULT_LABELS:
            row = by_id[entry["id"]]
            ordered.append({"id": entry["id"], "name": entry["name"], "color": row["color"]})
        return ordered
    return [dict(entry) for entry in DEFAULT_LABELS]


def text_on(color):
    hx = COLOR_HEX.get(color, "#000000").lstrip("#")
    try:
        r, g, b = int(hx[0:2], 16), int(hx[2:4], 16), int(hx[4:6], 16)
        luminance = 0.299 * r + 0.587 * g + 0.114 * b
        return "#111111" if luminance > 150 else "#ffffff"
    except Exception:
        return "#ffffff"


def swatch_style(color):
    return (
        "background-color: %s; color: %s; border: 1px solid #555555; "
        "border-radius: 4px; padding: 4px 10px; font-weight: 600;"
        % (COLOR_HEX.get(color, "#555555"), text_on(color))
    )


def action_button_style(color):
    return (
        "background-color: %s; color: %s; border: 1px solid #686868; "
        "border-radius: 4px; padding: 7px 10px; font-weight: 700;"
        % (COLOR_HEX.get(color, "#555555"), text_on(color))
    )


def root_style(element_id):
    return "QWidget#%s { background-color: %s; }" % (element_id, PANEL_BG)


def card_style(element_id):
    return (
        "QWidget#%s { background-color: %s; border: 1px solid %s; "
        "border-radius: 4px; padding: 8px; }" % (element_id, CARD_BG, BORDER)
    )


def line_style():
    return (
        "background-color: %s; color: %s; border: 1px solid %s; "
        "border-radius: 3px; padding: 6px 8px; "
        "selection-background-color: #36545f; selection-color: #ffffff;"
        % (FIELD_BG, TEXT, BORDER)
    )


def combo_style():
    return (
        "QComboBox { background-color: %s; color: %s; border: 1px solid %s; "
        "border-radius: 3px; padding: 5px 8px; } "
        "QComboBox::drop-down { border: none; width: 24px; } "
        "QComboBox QAbstractItemView { background-color: #181818; color: #d6d6d6; "
        "border: 1px solid %s; selection-background-color: #303030; outline: 0; }"
        % (FIELD_BG, TEXT, BORDER, BORDER)
    )


def control_button_style(compact=False):
    padding = "4px 9px" if compact else "5px 13px"
    return (
        "background-color: #222222; color: %s; border: 1px solid #454545; "
        "border-radius: 4px; padding: %s;" % (TEXT, padding)
    )


def primary_button_style():
    return (
        "background-color: #182827; color: #8adbd4; border: 1px solid %s; "
        "border-radius: 4px; padding: 5px 16px; font-weight: 700;" % PRIMARY
    )


def tab_button_style(active):
    if active:
        return (
            "background-color: #181818; color: #f0f0f0; border: none; "
            "border-bottom: 2px solid %s; padding: 9px 4px; font-weight: 700;" % ACCENT
        )
    return (
        "background-color: transparent; color: #8a8a8a; border: none; "
        "border-bottom: 2px solid #2c2c2c; padding: 9px 4px;"
    )


def tree_style():
    return (
        "QTreeView { background-color: #121212; alternate-background-color: #171717; "
        "color: #d2d2d2; border: 1px solid %s; border-radius: 3px; outline: 0; } "
        "QTreeView::item { min-height: 27px; padding: 2px 7px; } "
        "QTreeView::item:hover { background-color: #232323; } "
        "QTreeView::item:selected { background-color: #2d2d2d; color: #ffffff; } "
        "QHeaderView::section { background-color: #1b1b1b; color: #a0a0a0; "
        "border: none; border-bottom: 1px solid #343434; padding: 4px 7px; }"
        % BORDER
    )


def checkbox_style():
    check_icon = os.path.join(SUPPORT_DIR, "check.png").replace("\\", "/")
    checked_css = (
        'background-color: #181818; border-color: #707070; image: url("%s");' % check_icon
        if os.path.isfile(check_icon)
        else "background-color: %s; border-color: %s;" % (PRIMARY, PRIMARY)
    )
    return (
        "QCheckBox { color: #c9c9c9; spacing: 7px; background: transparent; } "
        "QCheckBox::indicator { width: 15px; height: 15px; border: 1px solid #555555; "
        "border-radius: 2px; background-color: #0c0c0c; } "
        "QCheckBox::indicator:hover { border-color: #8a8a8a; } "
        "QCheckBox::indicator:checked { %s }" % checked_css
    )


def slider_style():
    return (
        "QSlider::groove:horizontal { height: 4px; background: #2d2d2d; border-radius: 2px; } "
        "QSlider::sub-page:horizontal { background: #626262; border-radius: 2px; } "
        "QSlider::handle:horizontal { width: 10px; margin: -4px 0; border-radius: 5px; "
        "background: #c8c8c8; }"
    )


def get_project():
    try:
        return resolve.GetProjectManager().GetCurrentProject()
    except Exception:
        return None


def get_timeline():
    p = get_project()
    try:
        return p.GetCurrentTimeline() if p else None
    except Exception:
        return None


def read_timelines():
    p = get_project()
    rows = []
    if not p:
        return rows
    try:
        count = int(p.GetTimelineCount() or 0)
    except Exception:
        count = 0
    for index in range(1, count + 1):
        try:
            timeline = p.GetTimelineByIndex(index)
            rows.append({
                "id": timeline.GetUniqueId(),
                "name": timeline.GetName(),
            })
        except Exception:
            continue
    return rows


def read_selected_ids():
    tl = get_timeline()
    if not tl:
        return []
    try:
        return [item.GetUniqueId() for item in (tl.GetSelectedClips() or [])]
    except Exception:
        return []


def export_preset_names():
    p = get_project()
    try:
        return list(p.GetRenderPresetList() or [])
    except Exception:
        return []


# --------------------------------------------------------------------------
ui = fusion.UIManager
dispatcher = bmd.UIDispatcher(ui)

existing_window = None
_active_record = load_json(ACTIVE_WINDOWS_FILE, {}) or {}
if isinstance(_active_record, dict) and _active_record.get("pid") == os.getpid():
    for _key in ("export", "color", "subtitle"):
        _window_id = _active_record.get(_key)
        if not _window_id:
            continue
        try:
            _candidate = ui.FindWindow(_window_id)
        except Exception:
            _candidate = None
        if not _candidate:
            continue
        try:
            _is_visible = bool(_candidate.Visible)
        except Exception:
            _is_visible = False
        if _is_visible:
            existing_window = _candidate
            break
if existing_window:
    try:
        existing_window.Show()
        existing_window.Raise()
    except Exception:
        pass
    try:
        existing_window.Find("export_state").Text = "窗口已打开"
    except Exception:
        pass
    exit()

labels = load_labels()
config = load_json(CONFIG_FILE, {}) or {}
initial_job = load_json(JOB_FILE, None)
if not isinstance(initial_job, dict):
    initial_job = None
try:
    timeline_rows_data = read_timelines()
except Exception:
    timeline_rows_data = []
existing_ids = {row["id"] for row in timeline_rows_data}
selected_ids = set()
for value in (config.get("timelineIds") or []):
    if value in existing_ids:
        selected_ids.add(value)
state = {
    "labels": labels,
    "rows": [],
    "selected": selected_ids,
    "page": "export",
    "picker_label": None,
    "polling": False,
    "job": initial_job,
    "closed": False,
    "outDir": config.get("outDir") or (initial_job.get("outDir") if initial_job else "") or DEFAULT_OUT_DIR,
    "preset": config.get("preset") or "",
    "variants": config.get("variants") or {key: True for key, _ in VARIANT_DEFS},
    "scriptPath": config.get("scriptPath") or "",
    "subtitleIssues": [],
    "subtitleResult": None,
    "subtitleScanning": False,
}
if os.path.isdir(state["outDir"]) is False and not os.path.isabs(state["outDir"]):
    state["outDir"] = DEFAULT_OUT_DIR

font_title = ui.Font({"Family": "Microsoft YaHei UI", "PointSize": 12, "Bold": True})
font_section = ui.Font({"Family": "Microsoft YaHei UI", "PointSize": 11, "Bold": True})
font_small = ui.Font({"Family": "Microsoft YaHei UI", "PointSize": 10})


def make_variant_checkbox(key, text):
    return ui.CheckBox({
        "ID": "var_" + key,
        "Text": text,
        "Checked": bool(state["variants"].get(key, True)),
        "Font": font_small,
        "StyleSheet": checkbox_style(),
    })


# ---------------- export page controls ----------------
out_row = ui.HGroup({"Weight": 0, "Spacing": 8}, [
    ui.LineEdit({"ID": "out_dir", "Text": state["outDir"], "Font": font_small,
                 "StyleSheet": line_style(), "Weight": 1}),
    ui.Button({"ID": "browse_out", "Text": "选择文件夹…", "Font": font_small,
               "StyleSheet": control_button_style(), "Weight": 0}),
])
target_card = ui.VGroup({"ID": "target_card", "Weight": 0, "Spacing": 6,
                          "StyleSheet": card_style("target_card")}, [
    ui.Label({"Text": "目标", "Font": font_section, "Weight": 0}),
    out_row,
])

timeline_header = ui.HGroup({"Weight": 0, "Spacing": 8}, [
    ui.Label({"Text": "时间线", "Font": font_section, "Weight": 0}),
    ui.LineEdit({"ID": "search", "PlaceholderText": "搜索时间线…", "Font": font_small,
                 "StyleSheet": line_style(), "Weight": 1}),
    ui.Button({"ID": "select_all", "Text": "全选", "Font": font_small,
               "StyleSheet": control_button_style(True), "Weight": 0}),
    ui.Button({"ID": "select_none", "Text": "清空", "Font": font_small,
               "StyleSheet": control_button_style(True), "Weight": 0}),
    ui.Button({"ID": "reload_timelines", "Text": "刷新", "Font": font_small,
               "StyleSheet": control_button_style(True), "Weight": 0}),
    ui.Label({"ID": "tl_count", "Text": "已选 0 条", "Font": font_small,
              "StyleSheet": "color: #8d8d8d; background: transparent;", "Weight": 0}),
])

timeline_tree = ui.Tree({
    "ID": "timeline_tree",
    "Weight": 1,
    "ColumnCount": 1,
    "HeaderHidden": True,
    "RootIsDecorated": False,
    "ItemsExpandable": False,
    "AlternatingRowColors": True,
    "Font": font_small,
    "StyleSheet": tree_style(),
    "MinimumSize": [480, 320],
})
timeline_card = ui.VGroup({"ID": "timeline_card", "Weight": 1, "Spacing": 8,
                            "StyleSheet": card_style("timeline_card")}, [
    timeline_header, timeline_tree,
])

variants_row = ui.HGroup({"Weight": 0, "Spacing": 14}, [
    ui.Label({"Text": "导出内容", "Font": font_section, "Weight": 0}),
    make_variant_checkbox("full", "有字幕有音乐"),
    make_variant_checkbox("noSub", "无字幕有音乐"),
    make_variant_checkbox("noMusic", "无字幕无音乐"),
    make_variant_checkbox("srt", "单独字幕（SRT）"),
])

preset_row = ui.HGroup({"Weight": 0, "Spacing": 8}, [
    ui.Label({"Text": "渲染设置", "Font": font_section, "Weight": 0}),
    ui.ComboBox({"ID": "render_preset", "Font": font_small,
                 "StyleSheet": combo_style(), "Weight": 1}),
])
options_card = ui.VGroup({"ID": "options_card", "Weight": 0, "Spacing": 8,
                           "StyleSheet": card_style("options_card")}, [
    variants_row, preset_row,
])

status_row = ui.VGroup({"Weight": 0, "Spacing": 2}, [
    ui.Label({"ID": "export_state", "Text": "尚未开始", "Font": font_section, "WordWrap": True}),
    ui.Label({"ID": "export_detail", "Text": "", "Font": font_small, "WordWrap": True,
              "StyleSheet": "color: #8d8d8d; background: transparent;"}),
    ui.Slider({"ID": "export_bar", "Minimum": 0, "Maximum": 100, "Value": 0,
               "Enabled": False, "StyleSheet": slider_style()}),
])
status_card = ui.VGroup({"ID": "status_card", "Weight": 0, "Spacing": 6,
                          "StyleSheet": card_style("status_card")}, [status_row])

export_buttons = ui.HGroup({"Weight": 0, "Spacing": 8}, [
    ui.Button({"ID": "start_export", "Text": "开始导出", "Font": font_small,
               "StyleSheet": primary_button_style(), "Weight": 0}),
    ui.Button({"ID": "cancel_export", "Text": "取消导出", "Font": font_small,
               "StyleSheet": control_button_style(), "Weight": 0, "Enabled": False}),
    ui.HGap(0, 1),
    ui.Button({"ID": "open_out", "Text": "打开输出目录", "Font": font_small,
               "StyleSheet": control_button_style(), "Weight": 0}),
])

export_page = ui.VGroup({"ID": "export_page", "Weight": 1, "Spacing": 10}, [
    target_card, timeline_card, options_card, status_card, export_buttons,
    ui.Button({"ID": "pump_button", "Text": "", "Visible": False, "Weight": 0}),
])

# ---------------- colour page controls ----------------
label_cells = {}
for definition in state["labels"]:
    lid = definition["id"]
    label_cells[lid] = ui.HGroup({"Weight": 1, "Spacing": 8}, [
        ui.Button({
            "ID": "swatch_" + lid, "Text": COLOR_ZH.get(definition["color"], definition["color"]),
            "Font": font_small, "StyleSheet": swatch_style(definition["color"]), "Weight": 0,
        }),
        ui.Label({"Text": definition["name"], "Font": font_section, "Weight": 1}),
    ])
label_grid_rows = []
for pair in (("music", "sfx"), ("voice", "video")):
    label_grid_rows.append(ui.HGroup({"Weight": 0, "Spacing": 12}, [
        label_cells[pair[0]], label_cells[pair[1]],
    ]))
label_card = ui.VGroup({"ID": "label_card", "Weight": 0, "Spacing": 8,
                         "StyleSheet": card_style("label_card")}, [
    ui.Label({"Text": "标签颜色", "Font": font_section, "Weight": 0}),
    *label_grid_rows,
])

selection_row = ui.HGroup({"Weight": 0, "Spacing": 8}, [
    ui.Label({"Text": "给选中片段上色", "Font": font_section, "Weight": 0}),
    ui.HGap(0, 1),
    ui.Label({"ID": "selection_info", "Text": "当前选中 0 个片段", "Font": font_small, "Weight": 0}),
    ui.Button({"ID": "refresh_selection", "Text": "刷新选中", "Font": font_small,
               "StyleSheet": control_button_style(True), "Weight": 0}),
])

apply_grid_rows = []
for pair in (("music", "sfx"), ("voice", "video")):
    left_entry = next(entry for entry in state["labels"] if entry["id"] == pair[0])
    right_entry = next(entry for entry in state["labels"] if entry["id"] == pair[1])
    apply_grid_rows.append(ui.HGroup({"Weight": 0, "Spacing": 8}, [
        ui.Button({
            "ID": "apply_" + pair[0], "Text": "● " + left_entry["name"],
            "StyleSheet": action_button_style(left_entry["color"]),
            "Font": font_section, "Weight": 1,
        }),
        ui.Button({
            "ID": "apply_" + pair[1], "Text": "● " + right_entry["name"],
            "StyleSheet": action_button_style(right_entry["color"]),
            "Font": font_section, "Weight": 1,
        }),
    ]))

selection_card = ui.VGroup({"ID": "selection_card", "Weight": 0, "Spacing": 8,
                             "StyleSheet": card_style("selection_card")}, [
    selection_row,
    *apply_grid_rows,
    ui.HGroup({"Weight": 0, "Spacing": 8}, [
        ui.Button({"ID": "clear_color", "Text": "清除选中片段的颜色", "Font": font_small,
                   "StyleSheet": control_button_style(True), "Weight": 0}),
        ui.HGap(0, 1),
        ui.Button({"ID": "open_color_output", "Text": "打开输出目录", "Font": font_small,
                   "StyleSheet": control_button_style(True), "Weight": 0}),
    ]),
])
color_page = ui.VGroup({"ID": "color_page", "Weight": 0, "Spacing": 10}, [
    label_card,
    selection_card,
    ui.Label({"ID": "color_status", "Text": "先在达芬奇时间线上选中片段，再点标签上色",
              "Font": font_small, "WordWrap": True, "Weight": 0,
              "StyleSheet": "color: #a0a0a0; background: transparent;"}),
])

# ---------------- subtitle cleanup page controls ----------------
script_row = ui.HGroup({"Weight": 0, "Spacing": 8}, [
    ui.LineEdit({"ID": "script_path", "Text": state["scriptPath"],
                 "PlaceholderText": "可选：选择剧本原字幕（SRT / VTT / TXT）",
                 "Font": font_small, "StyleSheet": line_style(), "Weight": 1}),
    ui.Button({"ID": "browse_script", "Text": "选择…", "Font": font_small,
               "StyleSheet": control_button_style(True), "Weight": 0}),
    ui.Button({"ID": "clear_script", "Text": "清除", "Font": font_small,
               "StyleSheet": control_button_style(True), "Weight": 0}),
])
subtitle_tree = ui.Tree({
    "ID": "subtitle_tree",
    "Weight": 1,
    "ColumnCount": 3,
    "HeaderHidden": False,
    "RootIsDecorated": False,
    "ItemsExpandable": False,
    "AlternatingRowColors": True,
    "Font": font_small,
    "StyleSheet": tree_style(),
    "MinimumSize": [480, 220],
})
subtitle_page = ui.VGroup({"ID": "subtitle_page", "Weight": 1, "Spacing": 10}, [
    ui.Label({"Text": "剧本原字幕（可选）", "Font": font_small, "Weight": 0,
              "StyleSheet": "color: #b0b0b0; background: transparent;"}),
    script_row,
    ui.Label({"ID": "subtitle_out_info", "Text": "输出到：" + state["outDir"] + "\\字幕整理",
              "Font": font_small, "WordWrap": True, "Weight": 0,
              "StyleSheet": "color: #8d8d8d; background: transparent;"}),
    ui.HGroup({"Weight": 0, "Spacing": 8}, [
        ui.Button({"ID": "subtitle_scan", "Text": "开始整理", "Font": font_small,
                   "StyleSheet": primary_button_style(), "Weight": 0}),
        ui.Button({"ID": "subtitle_open_out", "Text": "打开输出目录", "Font": font_small,
                   "StyleSheet": control_button_style(True), "Weight": 0}),
        ui.HGap(0, 1),
    ]),
    ui.Label({"ID": "subtitle_status", "Text": "读取当前时间线的字幕，可选用剧本做逐句对稿；默认只生成 SRT 和报告，不改时间线。",
              "Font": font_small, "WordWrap": True, "Weight": 0,
              "StyleSheet": "color: #b5b5b5; background: transparent;"}),
    ui.Label({"ID": "subtitle_summary", "Text": "", "Font": font_small, "WordWrap": True, "Weight": 0,
              "StyleSheet": "color: #b5b5b5; background: transparent;"}),
    ui.Label({"ID": "subtitle_counts", "Text": "", "Font": font_small, "WordWrap": True, "Weight": 0,
              "StyleSheet": "color: #8d8d8d; background: transparent;"}),
    ui.Label({"ID": "subtitle_script_info", "Text": "", "Font": font_small, "WordWrap": True, "Weight": 0,
              "StyleSheet": "color: #8d8d8d; background: transparent;"}),
    subtitle_tree,
    ui.Label({"ID": "subtitle_detail", "Text": "整理后，问题条目会列在这里；点击某一行可查看完整说明。",
              "Font": font_small, "WordWrap": True, "Weight": 0,
              "StyleSheet": "color: #9f9f9f; background: transparent;"}),
])

PLUGIN_VERSION = "1.3.0"


def make_tabs(active):
    return ui.HGroup({"Weight": 0, "Spacing": 0}, [
        ui.Button({"ID": "tab_export", "Text": "批量导出", "Checkable": True,
                   "Checked": active == "export", "Font": font_section,
                   "StyleSheet": tab_button_style(active == "export"), "Weight": 2}),
        ui.Button({"ID": "tab_color", "Text": "标签上色", "Checkable": True,
                   "Checked": active == "color", "Font": font_section,
                   "StyleSheet": tab_button_style(active == "color"), "Weight": 2}),
        ui.Button({"ID": "tab_subtitle", "Text": "字幕整理", "Checkable": True,
                   "Checked": active == "subtitle", "Font": font_section,
                   "StyleSheet": tab_button_style(active == "subtitle"), "Weight": 2}),
        ui.Button({"ID": "plugin_version", "Text": "v" + PLUGIN_VERSION,
                  "ToolTip": "检查 GitHub 更新",
                  "Font": font_small, "Weight": 1,
                  "StyleSheet": "color: #aaa; padding: 0; background: transparent; border: none; border-bottom: 2px solid #2c2c2c;"}),
    ])


export_root = ui.VGroup({"ID": "export_root", "Weight": 1, "Spacing": 10,
                          "StyleSheet": root_style("export_root")}, [
    make_tabs("export"), export_page,
])
color_root = ui.VGroup({"ID": "color_root", "Weight": 1, "Spacing": 10,
                         "StyleSheet": root_style("color_root")}, [
    make_tabs("color"), color_page,
    ui.Button({"ID": "pump_button", "Text": "", "Visible": False, "Weight": 0}),
])
subtitle_root = ui.VGroup({"ID": "subtitle_root", "Weight": 1, "Spacing": 10,
                            "StyleSheet": root_style("subtitle_root")}, [
    make_tabs("subtitle"), subtitle_page,
    ui.Button({"ID": "pump_button", "Text": "", "Visible": False, "Weight": 0}),
])
win_export = dispatcher.AddWindow({
    "ID": WIN_ID,
    "WindowTitle": "达芬奇片段上色 · 批量导出",
    "Geometry": [180, 80, 700, 760],
    "StyleSheet": "background-color: %s;" % PANEL_BG,
}, export_root)
win_color = dispatcher.AddWindow({
    "ID": COLOR_WIN_ID,
    "WindowTitle": "达芬奇片段上色 · 标签上色",
    "Geometry": [180, 90, 700, 500],
    "StyleSheet": "background-color: %s;" % PANEL_BG,
}, color_root)
win_subtitle = dispatcher.AddWindow({
    "ID": SUBTITLE_WIN_ID,
    "WindowTitle": "达芬奇片段上色 · 字幕整理",
    "Geometry": [180, 80, 700, 760],
    "StyleSheet": "background-color: %s;" % PANEL_BG,
}, subtitle_root)
try:
    _st = win_subtitle.Find("subtitle_tree")
    _st.SetHeaderLabels(["时间码", "类型", "内容"])
    _st.ColumnWidth[0] = 100
    _st.ColumnWidth[1] = 110
    _st.ColumnWidth[2] = 390
except Exception:
    pass
write_json(ACTIVE_WINDOWS_FILE, {"pid": os.getpid(), "export": WIN_ID, "color": COLOR_WIN_ID,
                                 "subtitle": SUBTITLE_WIN_ID})


class _WindowLookup:
    """Search controls in either tab window; queue export updates to the export window."""
    def __init__(self, windows):
        self.windows = windows

    def Find(self, element_id):
        for candidate in self.windows:
            try:
                found = candidate.Find(element_id)
                if found is not None:
                    return found
            except Exception:
                pass
        return None

    def QueueEvent(self, name, info):
        return self.windows[0].QueueEvent(name, info)


win = _WindowLookup([win_export, win_color, win_subtitle])

# ---------------- colour picker dialog ----------------
picker_rows = []
for row_index in range(4):
    cols = []
    for col_index in range(4):
        color = PALETTE[row_index * 4 + col_index]
        cols.append(ui.Button({
            "ID": "pick_" + str(row_index * 4 + col_index),
            "Text": COLOR_ZH[color],
            "StyleSheet": swatch_style(color),
            "Font": font_small,
            "Weight": 1,
        }))
    picker_rows.append(ui.HGroup({"Weight": 0, "Spacing": 6}, cols))

picker_dialog = dispatcher.AddDialog({
    "ID": "color_picker_dialog",
    "WindowTitle": "选择标签颜色",
    "Geometry": [360, 230, 560, 250],
    "StyleSheet": "background-color: %s;" % PANEL_BG,
}, ui.VGroup({"ID": "picker_root", "Weight": 1, "Spacing": 8,
              "StyleSheet": root_style("picker_root")}, [
    ui.Label({"ID": "picker_title", "Text": "选择颜色", "Font": font_section, "Weight": 0}),
    *picker_rows,
    ui.HGroup({"Weight": 0, "Spacing": 6}, [
        ui.HGap(0, 1),
        ui.Button({"ID": "picker_cancel", "Text": "取消", "Font": font_small,
                   "StyleSheet": control_button_style(True), "Weight": 0}),
    ]),
]))

# ---------------- timeline list helpers ----------------
def update_timeline_count():
    shown = 0
    for row in state["rows"]:
        try:
            if not row["item"].Hidden:
                shown += 1
        except Exception:
            shown += 1
    try:
        win.Find("tl_count").Text = "已选 %d 条" % len(state["selected"])
    except Exception:
        pass


def apply_timeline_filter(ev=None):
    try:
        text = (win.Find("search").Text or "").strip().lower()
    except Exception:
        text = ""
    for row in state["rows"]:
        try:
            row["item"].Hidden = bool(text and text not in row["name"].lower())
        except Exception:
            pass
    update_timeline_count()


def rebuild_timeline_tree(ev=None):
    try:
        tree = win.Find("timeline_tree")
        tree.Clear()
    except Exception:
        tree = None
    state["rows"] = []
    try:
        data = read_timelines()
    except Exception:
        data = []
    for entry in data:
        try:
            prefix = "☑ " if entry["id"] in state["selected"] else "☐ "
            item = tree.NewItem()
            item.Text[0] = prefix + entry["name"]
            tree.AddTopLevelItem(item)
            state["rows"].append({"item": item, "name": entry["name"], "id": entry["id"]})
        except Exception:
            log("tree add failed: " + traceback.format_exc())
    try:
        tree.ColumnWidth[0] = 600
    except Exception:
        pass
    apply_timeline_filter()


def toggle_timeline_row(ev=None):
    try:
        tree = win.Find("timeline_tree")
        item = tree.CurrentItem()
        if item is None:
            return
        index = tree.IndexOfTopLevelItem(item)
        if index < 0 or index >= len(state["rows"]):
            return
        row = state["rows"][index]
        if row["id"] in state["selected"]:
            state["selected"].discard(row["id"])
            prefix = "☐ "
        else:
            state["selected"].add(row["id"])
            prefix = "☑ "
        item.Text[0] = prefix + row["name"]
        update_timeline_count()
    except Exception:
        log("timeline click failed: " + traceback.format_exc())


def select_all_timelines(ev=None):
    try:
        for row in state["rows"]:
            if not row["item"].Hidden:
                state["selected"].add(row["id"])
                row["item"].Text[0] = "☑ " + row["name"]
    except Exception:
        log("select all failed: " + traceback.format_exc())
    update_timeline_count()


def clear_timeline_selection(ev=None):
    state["selected"] = set()
    for row in state["rows"]:
        try:
            row["item"].Text[0] = "☐ " + row["name"]
        except Exception:
            pass
    update_timeline_count()


# ---------------- labels / colour page ----------------
def label_by_id(lid):
    for entry in state["labels"]:
        if entry["id"] == lid:
            return entry
    return None


def refresh_label_widgets():
    for entry in state["labels"]:
        lid = entry["id"]
        try:
            button = win.Find("swatch_" + lid)
            button.Text = COLOR_ZH.get(entry["color"], entry["color"])
            button.StyleSheet = swatch_style(entry["color"])
        except Exception:
            pass
        try:
            button = win.Find("apply_" + lid)
            button.Text = "● " + entry["name"]
            button.StyleSheet = action_button_style(entry["color"])
        except Exception:
            pass


def refresh_selection_info(ev=None):
    ids = read_selected_ids()
    try:
        win.Find("selection_info").Text = "当前选中 %d 个片段" % len(ids)
    except Exception:
        pass
    return ids


def set_color_status(text):
    try:
        win.Find("color_status").Text = text
    except Exception:
        pass


def open_color_picker(lid):
    entry = label_by_id(lid)
    if not entry:
        return
    state["picker_label"] = lid
    try:
        picker_dialog.Find("picker_title").Text = "选择「%s」的颜色" % entry["name"]
        picker_dialog.Show()
        picker_dialog.Raise()
    except Exception:
        log("picker open failed: " + traceback.format_exc())


def pick_color(color):
    lid = state.get("picker_label")
    entry = label_by_id(lid) if lid else None
    if entry:
        entry["color"] = color
        write_json(LABELS_FILE, {"labels": state["labels"]})
        refresh_label_widgets()
        set_color_status("「%s」已设为%s" % (entry["name"], COLOR_ZH.get(color, color)))
    try:
        picker_dialog.Hide()
    except Exception:
        pass


def apply_label_to_selection(lid):
    entry = label_by_id(lid)
    if not entry:
        return
    ids = read_selected_ids()
    if not ids:
        set_color_status("请先在达芬奇时间线上选中片段")
        refresh_selection_info()
        return
    tl = get_timeline()
    if not tl:
        set_color_status("当前没有打开的时间线")
        return
    mapping = {}
    for track_type in ("video", "audio"):
        try:
            count = int(tl.GetTrackCount(track_type) or 0)
        except Exception:
            count = 0
        for track_index in range(1, count + 1):
            for item in (tl.GetItemListInTrack(track_type, track_index) or []):
                try:
                    mapping[item.GetUniqueId()] = item
                except Exception:
                    pass
    changed = 0
    failed = 0
    for clip_id in ids:
        item = mapping.get(clip_id)
        if not item:
            failed += 1
            continue
        try:
            item.SetClipColor(entry["color"])
            if (item.GetClipColor() or "") == entry["color"]:
                changed += 1
            else:
                failed += 1
        except Exception:
            failed += 1
    try:
        get_project().GetProjectManager().SaveProject()
    except Exception:
        try:
            resolve.GetProjectManager().SaveProject()
        except Exception:
            pass
    if failed:
        set_color_status("已给 %d 个片段上色为「%s」，%d 个失败" % (changed, entry["name"], failed))
    else:
        set_color_status("已给 %d 个片段上色为「%s」（%s）" % (changed, entry["name"], COLOR_ZH.get(entry["color"], entry["color"])))


def clear_selection_color(ev=None):
    ids = read_selected_ids()
    if not ids:
        set_color_status("请先在达芬奇时间线上选中片段")
        refresh_selection_info()
        return
    tl = get_timeline()
    if not tl:
        return
    mapping = {}
    for track_type in ("video", "audio"):
        try:
            count = int(tl.GetTrackCount(track_type) or 0)
        except Exception:
            count = 0
        for track_index in range(1, count + 1):
            for item in (tl.GetItemListInTrack(track_type, track_index) or []):
                try:
                    mapping[item.GetUniqueId()] = item
                except Exception:
                    pass
    cleared = 0
    for clip_id in ids:
        item = mapping.get(clip_id)
        if item:
            try:
                item.ClearClipColor()
                cleared += 1
            except Exception:
                pass
    set_color_status("已清除 %d 个片段的颜色" % cleared)


# ---------------- export page logic ----------------
def load_presets_into_combo():
    try:
        combo = win.Find("render_preset")
        names = ["沿用交付页当前设置"] + export_preset_names()
        try:
            combo.Clear()
        except Exception:
            pass
        for name in names:
            combo.AddItem(name)
        index = 0
        preset = state.get("preset") or ""
        if preset and preset in names:
            index = names.index(preset)
        combo.CurrentIndex = index
    except Exception:
        log("preset combo failed: " + traceback.format_exc())


def save_settings():
    cfg = {
        "outDir": state.get("outDir") or DEFAULT_OUT_DIR,
        "preset": state.get("preset") or "",
        "variants": state.get("variants") or {},
        "timelineIds": list(state["selected"]),
        "scriptPath": state.get("scriptPath") or "",
    }
    write_json(CONFIG_FILE, cfg)


def set_export_state(text, detail=None, bar=None):
    try:
        win.Find("export_state").Text = text
    except Exception:
        pass
    if detail is not None:
        try:
            win.Find("export_detail").Text = detail
        except Exception:
            pass
    if bar is not None:
        try:
            win.Find("export_bar").Value = int(bar)
        except Exception:
            pass


def apply_job_ui(job):
    if not job or not isinstance(job, dict):
        set_export_state("尚未开始", "", 0)
        try:
            win.Find("start_export").Enabled = True
            win.Find("cancel_export").Enabled = False
        except Exception:
            pass
        return
    st = job.get("state")
    if st == "running":
        index = int(job.get("episodeIndex") or 0) + 1
        total = int(job.get("episodesTotal") or 0)
        pct = int(job.get("percent") or 0)
        stage = STAGE_NAMES.get(job.get("stage"), job.get("stage") or "")
        set_export_state(
            "正在导出：第 %d / %d 集 · %s · %s · %d%%" % (index, total, job.get("episodeName") or "", stage, pct),
            "已输出 %d / %d · 失败 %d" % (int(job.get("outputsDone") or 0), int(job.get("outputsTotal") or 0), int(job.get("failed") or 0)),
            pct,
        )
        try:
            win.Find("start_export").Enabled = False
            win.Find("cancel_export").Enabled = True
        except Exception:
            pass
    elif st == "done":
        failed = int(job.get("failed") or 0)
        done = int(job.get("outputsDone") or 0)
        total = int(job.get("outputsTotal") or 0)
        if failed:
            set_export_state("导出完成，有 %d 个失败" % failed,
                             "已输出 %d / %d · 输出目录：%s" % (done, total, job.get("outDir") or ""), 100)
            try:
                failures = [row for row in (job.get("results") or []) if not row.get("ok")]
                if failures:
                    first = failures[0]
                    win.Find("export_detail").Text += " · %s：%s" % (first.get("episode") or "", first.get("error") or "")
            except Exception:
                pass
        else:
            set_export_state("导出完成：已输出 %d / %d 个文件" % (done, total),
                             "输出目录：%s" % (job.get("outDir") or ""), 100)
        try:
            win.Find("start_export").Enabled = True
            win.Find("cancel_export").Enabled = False
        except Exception:
            pass
    elif st == "cancelled":
        set_export_state("已取消导出", "已完成的文件会保留：" + (job.get("outDir") or ""), int(job.get("percent") or 0))
        try:
            win.Find("start_export").Enabled = True
            win.Find("cancel_export").Enabled = False
        except Exception:
            pass
    else:
        set_export_state("导出失败：" + str(job.get("error") or ""), "输出目录：" + (job.get("outDir") or ""), 0)
        try:
            win.Find("start_export").Enabled = True
            win.Find("cancel_export").Enabled = False
        except Exception:
            pass


def on_pump_button(ev=None):
    dispatcher.ExitLoop()


def refresh_export_from_file():
    job = load_json(JOB_FILE, None)
    if not isinstance(job, dict):
        return
    signature = (
        job.get("id"), job.get("state"), job.get("episodeIndex"), job.get("episodeName"),
        job.get("stage"), job.get("percent"), job.get("outputsDone"), job.get("failed"),
        job.get("error"), job.get("outDir"),
    )
    if signature == state.get("_last_ui_signature"):
        return
    state["_last_ui_signature"] = signature
    state["job"] = job
    apply_job_ui(job)


def start_export(ev=None):
    try:
        selected = [row["id"] for row in state["rows"] if row["id"] in state["selected"]]
        if not selected:
            set_export_state("请先勾选要导出的时间线", "", 0)
            return
        variants = [key for key, _ in VARIANT_DEFS if win.Find("var_" + key).Checked]
        if not variants:
            set_export_state("请至少勾选一种导出内容", "", 0)
            return
        out_dir = (win.Find("out_dir").Text or "").strip()
        if not out_dir:
            set_export_state("请填写输出目录", "", 0)
            return
        state["outDir"] = out_dir
        preset_name = "沿用交付页当前设置"
        try:
            preset_name = win.Find("render_preset").CurrentText or preset_name
        except Exception:
            pass
        preset = "" if preset_name == "沿用交付页当前设置" else preset_name
        state["preset"] = preset
        for key, _ in VARIANT_DEFS:
            state["variants"][key] = bool(win.Find("var_" + key).Checked)
        save_settings()
        music_entry = label_by_id("music") or state["labels"][0]
        project = get_project()
        job_id = str(uuid.uuid4())
        job = {
            "id": job_id,
            "state": "running",
            "startedAt": now_text(),
            "finishedAt": None,
            "project": project.GetName() if project else "",
            "outDir": out_dir,
            "variants": variants,
            "subtitleMode": "burnin",
            "preset": preset,
            "musicColor": music_entry["color"],
            "timelineIds": selected,
            "episodesTotal": len(selected),
            "outputsTotal": len(selected) * len(variants),
            "outputsDone": 0,
            "failed": 0,
            "percent": 0,
            "episodeIndex": 0,
            "episodeName": "",
            "stage": variants[0] if variants else "srt",
            "results": [],
            "error": None,
            "cancelFile": CANCEL_FILE,
        }
        write_json(JOB_FILE, job)
        try:
            if os.path.exists(CANCEL_FILE):
                os.remove(CANCEL_FILE)
        except Exception:
            pass
        try:
            launch_worker(EXPORT_HELPER, JOB_FILE)
        except Exception as exc:
            job["state"] = "failed"
            job["error"] = "无法启动导出进程：" + str(exc)
            write_json(JOB_FILE, job)
            log(traceback.format_exc())
        state["job"] = job
        apply_job_ui(job)
    except Exception:
        log("start export failed: " + traceback.format_exc())
        set_export_state("启动导出失败，详情见日志", "", 0)


def cancel_export(ev=None):
    job = state.get("job") or load_json(JOB_FILE, None)
    if not job or job.get("state") != "running":
        return
    try:
        with open(CANCEL_FILE, "w", encoding="utf-8") as handle:
            handle.write("1")
        set_export_state("正在取消…", "正在等待达芬奇停止当前渲染", int(job.get("percent") or 0))
        try:
            win.Find("cancel_export").Enabled = False
        except Exception:
            pass
    except Exception:
        log("cancel failed: " + traceback.format_exc())


def browse_output(ev=None):
    try:
        picked = fusion.RequestDir()
        if picked:
            path = str(picked)
            if os.path.isdir(path):
                win.Find("out_dir").Text = path
                state["outDir"] = path
                save_settings()
                refresh_subtitle_output_info()
    except Exception:
        log("browse output failed: " + traceback.format_exc())


def open_output_folder(ev=None):
    try:
        folder = (win.Find("out_dir").Text or state.get("outDir") or "").strip()
        if folder and os.path.isdir(folder):
            os.startfile(folder)
        elif folder:
            os.makedirs(folder, exist_ok=True)
            os.startfile(folder)
    except Exception:
        log("open output folder failed: " + traceback.format_exc())


# ---------------- subtitle cleanup ----------------
def set_subtitle_status(text):
    try:
        win.Find("subtitle_status").Text = text
    except Exception:
        pass


def subtitle_output_folder():
    base = (win.Find("out_dir").Text or state.get("outDir") or DEFAULT_OUT_DIR).strip()
    if not base:
        base = DEFAULT_OUT_DIR
    return os.path.join(base, "字幕整理")


def refresh_subtitle_output_info(ev=None):
    try:
        win.Find("subtitle_out_info").Text = "输出到：" + subtitle_output_folder()
    except Exception:
        pass


def browse_script_file(ev=None):
    try:
        picked = fusion.RequestFile()
        if picked and os.path.isfile(str(picked)):
            path = str(picked)
            win.Find("script_path").Text = path
            state["scriptPath"] = path
            save_settings()
            set_subtitle_status("已选择剧本原字幕：" + os.path.basename(path))
    except Exception:
        log("browse script failed: " + traceback.format_exc())


def clear_script_file(ev=None):
    try:
        win.Find("script_path").Text = ""
        state["scriptPath"] = ""
        save_settings()
        set_subtitle_status("未使用剧本，将只按交付规则整理字幕。")
    except Exception:
        pass


def open_subtitle_output_folder(ev=None):
    try:
        folder = subtitle_output_folder()
        os.makedirs(folder, exist_ok=True)
        os.startfile(folder)
    except Exception:
        log("open subtitle output failed: " + traceback.format_exc())


def rebuild_subtitle_issue_tree():
    try:
        tree = win.Find("subtitle_tree")
        tree.Clear()
    except Exception:
        tree = None
    if tree is None:
        return
    issues = state.get("subtitleIssues") or []
    for row in issues:
        try:
            item = tree.NewItem()
            item.Text[0] = row.get("timecode") or ""
            item.Text[1] = row.get("label") or ""
            detail = row.get("detail") or ""
            item.Text[2] = detail if len(detail) <= 96 else detail[:93] + "…"
            tree.AddTopLevelItem(item)
        except Exception:
            log("subtitle row add failed: " + traceback.format_exc())


def show_subtitle_issue(ev=None):
    try:
        tree = win.Find("subtitle_tree")
        item = tree.CurrentItem()
        if item is None:
            return
        index = tree.IndexOfTopLevelItem(item)
        issues = state.get("subtitleIssues") or []
        if 0 <= index < len(issues):
            row = issues[index]
            text = "【%s】%s\n%s" % (row.get("label") or "", row.get("timecode") or "", row.get("detail") or "")
            if row.get("context"):
                text += "\n上下文：" + row["context"]
            win.Find("subtitle_detail").Text = text
    except Exception:
        log("show subtitle issue failed: " + traceback.format_exc())


def apply_subtitle_result(result):
    state["subtitleResult"] = result
    state["subtitleIssues"] = list(result.get("issues") or [])
    state["subtitleScanning"] = result.get("state") == "running"
    try:
        win.Find("subtitle_scan").Enabled = not state["subtitleScanning"]
    except Exception:
        pass
    state_name = result.get("state")
    if state_name == "running":
        set_subtitle_status(result.get("message") or "正在整理字幕…")
        return
    if state_name == "failed":
        set_subtitle_status("整理失败：" + str(result.get("message") or ""))
        try:
            win.Find("subtitle_summary").Text = ""
            win.Find("subtitle_counts").Text = ""
            win.Find("subtitle_script_info").Text = ""
            win.Find("subtitle_detail").Text = str(result.get("traceback") or "")
        except Exception:
            pass
        rebuild_subtitle_issue_tree()
        return
    if state_name != "done":
        return
    summary = result.get("summary") or {}
    counts = summary.get("counts") or {}
    count_text = "、".join("%s %d" % (key, value) for key, value in counts.items())
    summary_text = "原文 %d 条 → 整理后 %d 条；问题 %d 项" % (
        int(summary.get("originalCues") or 0),
        int(summary.get("outputCues") or 0),
        int(result.get("issueTotal") if result.get("issueTotal") is not None else summary.get("issueCount") or 0),
    )
    script_text = ""
    script_stats = summary.get("script")
    if isinstance(script_stats, dict):
        script_text = "剧本词匹配 %d / %d" % (
            int(script_stats.get("matchedWords") or 0), int(script_stats.get("asrWords") or 0),
        )
    srt_name = os.path.basename(result.get("srtPath") or "")
    report_name = os.path.basename(result.get("reportPath") or "")
    status = "已生成：" + "、".join(x for x in (srt_name, report_name) if x)
    try:
        win.Find("subtitle_summary").Text = summary_text
        win.Find("subtitle_counts").Text = count_text
        win.Find("subtitle_script_info").Text = script_text
        win.Find("subtitle_detail").Text = (
            "点击问题行查看完整说明。明细：" + result.get("detailPath", "")
            if state["subtitleIssues"] else "未发现规则或剧本问题。"
        )
    except Exception:
        pass
    set_subtitle_status(status)
    rebuild_subtitle_issue_tree()


def refresh_subtitle_from_file():
    if not state.get("subtitleScanning"):
        return
    result = load_json(SUBTITLE_RESULT_FILE, None)
    if not isinstance(result, dict):
        return
    signature = (result.get("state"), result.get("message"), result.get("finishedAt"),
                 result.get("issueTotal"), len(result.get("issues") or []))
    if signature == state.get("_last_subtitle_sig"):
        return
    state["_last_subtitle_sig"] = signature
    if result.get("state") == "running":
        set_subtitle_status(result.get("message") or "正在整理字幕…")
        return
    state["subtitleScanning"] = False
    apply_subtitle_result(result)


def start_subtitle_scan(ev=None):
    try:
        if state.get("subtitleScanning"):
            return
        project = get_project()
        timeline = get_timeline()
        if not project or not timeline:
            set_subtitle_status("当前没有打开的时间线")
            return
        script_path = (win.Find("script_path").Text or "").strip()
        if script_path and not os.path.isfile(script_path):
            set_subtitle_status("找不到剧本文件：" + script_path)
            return
        base = (win.Find("out_dir").Text or state.get("outDir") or DEFAULT_OUT_DIR).strip()
        if not base:
            base = DEFAULT_OUT_DIR
        out_dir = os.path.join(base, "字幕整理")
        os.makedirs(out_dir, exist_ok=True)
        state["outDir"] = base
        state["scriptPath"] = script_path
        save_settings()
        if not os.path.isfile(SUBTITLE_HELPER):
            set_subtitle_status("缺少字幕整理组件 subtitle_worker.py")
            return
        job = {
            "timelineId": timeline.GetUniqueId(),
            "timelineName": timeline.GetName(),
            "scriptPath": script_path,
            "outDir": out_dir,
            "resultFile": SUBTITLE_RESULT_FILE,
        }
        write_json(SUBTITLE_JOB_FILE, job)
        try:
            if os.path.exists(SUBTITLE_RESULT_FILE):
                os.remove(SUBTITLE_RESULT_FILE)
        except Exception:
            pass
        state["subtitleIssues"] = []
        state["subtitleResult"] = None
        state["subtitleScanning"] = True
        state["_last_subtitle_sig"] = None
        try:
            win.Find("subtitle_scan").Enabled = False
            win.Find("subtitle_summary").Text = ""
            win.Find("subtitle_counts").Text = ""
            win.Find("subtitle_script_info").Text = ""
            win.Find("subtitle_detail").Text = "正在读取当前时间线的字幕…"
            win.Find("subtitle_out_info").Text = "输出到：" + out_dir
            win.Find("subtitle_tree").Clear()
        except Exception:
            pass
        set_subtitle_status("正在整理字幕…")
        launch_worker(SUBTITLE_HELPER, SUBTITLE_JOB_FILE)
    except Exception as exc:
        state["subtitleScanning"] = False
        log("start subtitle scan failed: " + traceback.format_exc())
        set_subtitle_status("启动字幕整理失败：" + str(exc))
        try:
            win.Find("subtitle_scan").Enabled = True
        except Exception:
            pass


# ---------------- page switching / window events ----------------
def switch_page(page):
    windows = {"export": win_export, "color": win_color, "subtitle": win_subtitle}
    current = windows[state["page"]]
    target = windows[page]
    try:
        current.Find("tab_" + page).Checked = False
        current.Find("tab_" + state["page"]).Checked = True
        if target is current:
            return
        # Resolve returns a one-based mapping on Windows. Preserve negative
        # monitor coordinates and the actual user-resized client dimensions.
        rect = current.Geometry
        if isinstance(rect, dict):
            start = 0 if 0 in rect else 1
            bounds = [rect[i] for i in range(start, start + 4)]
        else:
            bounds = list(rect)
        if len(bounds) != 4 or min(bounds[2:]) <= 0:
            raise ValueError("无效窗口尺寸")
        target.Geometry = bounds
        target.Show()
        state["page"] = page
        current.Hide()
    except Exception:
        log("switch page failed: " + traceback.format_exc())
        return
    if page == "color":
        refresh_selection_info()
    elif page == "subtitle":
        refresh_subtitle_output_info()


def on_close(ev=None):
    state["closed"] = True
    _active = load_json(ACTIVE_WINDOWS_FILE, {}) or {}
    if isinstance(_active, dict) and _active.get("export") == WIN_ID:
        try:
            os.remove(ACTIVE_WINDOWS_FILE)
        except Exception:
            pass
    for candidate in (win_export, win_color, win_subtitle):
        try:
            candidate.Hide()
        except Exception:
            pass
    try:
        picker_dialog.Hide()
    except Exception:
        pass
    try:
        dispatcher.ExitLoop()
    except Exception:
        pass


# ---------------- bindings ----------------
def bind(control, event, callback):
    for candidate in (win_export, win_color, win_subtitle):
        try:
            candidate.On[control][event] = callback
        except Exception:
            pass


update_state = {"process": None, "version": "", "manual": False, "installer": "", "updating": False}
update_file = os.path.join(USER_DIR, "update-" + _INSTANCE_SUFFIX + ".json")


def update_label(text, tip):
    for window in (win_export, win_color, win_subtitle):
        try:
            button = window.Find("plugin_version")
            button.Text = text or ("v" + PLUGIN_VERSION)
            button.ToolTip = "当前版本 v" + PLUGIN_VERSION + "\n" + tip
        except Exception:
            log(traceback.format_exc())


def check_update(ev=None, manual=True):
    if update_state["process"] is not None:
        return
    try:
        if os.path.exists(update_file):
            os.remove(update_file)
        args = [os.path.join(os.environ["SystemRoot"], "System32", "WindowsPowerShell", "v1.0", "powershell.exe"),
                "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File",
                os.path.join(SUPPORT_DIR, "update.ps1"), "-CurrentVersion", PLUGIN_VERSION,
                "-ResultPath", update_file, "-AutoDownload"]
        update_state["manual"] = manual
        update_state["process"] = subprocess.Popen(args, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if manual:
            update_label("检查中", "正在检查并准备最新版")
    except Exception:
        log(traceback.format_exc())
        update_label("重试" if manual else "", "无法启动更新助手，点击重试")


def poll_update():
    proc = update_state["process"]
    if proc is None or proc.poll() is None:
        return
    update_state["process"] = None
    try:
        with open(update_file, encoding="utf-8-sig") as handle:
            result = json.load(handle)
        os.remove(update_file)
        status = result["state"]
        if status == "available":
            update_state["version"] = str(result["version"])
            update_state["installer"] = ""
            update_label("下载新版", "点击下载并校验 v" + update_state["version"])
        elif status == "downloaded":
            update_state["installer"] = str(result["path"])
            update_state["version"] = str(result["version"])
            update_label("立即更新", "已下载并校验 v%s，点击自动更新" % update_state["version"])
        elif status == "current":
            update_state["installer"] = ""
            update_state["version"] = ""
            update_label("", "已是最新版本，点击重新检查")
        else:
            raise RuntimeError(result.get("message") or "检查失败")
    except Exception as exc:
        update_label("重试" if update_state["manual"] else "", str(exc) + "，点击重试")


def update_message(text, flags):
    try:
        import ctypes
        return ctypes.windll.user32.MessageBoxW(None, text, "达芬奇片段上色 · 更新", flags)
    except Exception:
        log("update message failed: " + traceback.format_exc())
        return 0


def install_update(ev=None):
    if update_state.get("updating"):
        return
    installer = (update_state.get("installer") or "").strip()
    version = update_state.get("version") or ""
    if not installer or not os.path.isfile(installer):
        update_state["installer"] = ""
        update_label("", "更新安装包不存在，点击重新检查")
        return
    project = get_project()
    job = load_json(JOB_FILE, {}) or {}
    subjob = load_json(SUBTITLE_JOB_FILE, {}) or {}
    if not project or project.IsRenderingInProgress() or job.get("state") == "running" or subjob.get("state") == "running":
        update_message("当前有渲染或后台任务正在进行，请先完成或取消，再更新。", 0x30)
        return
    if update_message("发现新版本 v%s。\n\n更新将保存当前工程、关闭并重启达芬奇。\n是否现在更新？" % version,
                      0x04 | 0x20 | 0x100) != 6:
        return
    try:
        if not project.GetProjectManager().SaveProject():
            raise RuntimeError("当前工程保存失败，已取消更新")
        python, _env = resolve_runtime()
        resolve_exe = os.path.join(os.path.dirname(os.path.dirname(python)), "Resolve.exe")
        if not os.path.isfile(resolve_exe):
            raise RuntimeError("找不到 Resolve.exe：" + resolve_exe)
        update_state["updating"] = True
        update_label("更新中", "正在退出达芬奇并安装 v" + version)
        proc = subprocess.Popen([installer, "/auto", "/restart", "/resolve=" + resolve_exe],
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(0.35)
        if not resolve.Quit():
            proc.terminate()
            raise RuntimeError("达芬奇无法退出，已取消更新")
    except Exception as exc:
        update_state["updating"] = False
        update_label("立即更新" if installer and os.path.isfile(installer) else "", str(exc))
        update_message(str(exc), 0x30)


def on_version_click(ev=None):
    if update_state.get("installer"):
        install_update()
    else:
        check_update(manual=True)


bind("plugin_version", "Clicked", on_version_click)
bind("tab_export", "Clicked", lambda ev=None: switch_page("export"))
bind("tab_color", "Clicked", lambda ev=None: switch_page("color"))
bind("tab_subtitle", "Clicked", lambda ev=None: switch_page("subtitle"))
bind("search", "TextChanged", apply_timeline_filter)
bind("select_all", "Clicked", select_all_timelines)
bind("select_none", "Clicked", clear_timeline_selection)
bind("reload_timelines", "Clicked", rebuild_timeline_tree)
bind("timeline_tree", "ItemClicked", toggle_timeline_row)
bind("browse_out", "Clicked", browse_output)
bind("open_out", "Clicked", open_output_folder)
bind("open_color_output", "Clicked", open_output_folder)
bind("start_export", "Clicked", start_export)
bind("cancel_export", "Clicked", cancel_export)
bind("refresh_selection", "Clicked", refresh_selection_info)
bind("pump_button", "Clicked", on_pump_button)
bind("clear_color", "Clicked", clear_selection_color)
bind("browse_script", "Clicked", browse_script_file)
bind("clear_script", "Clicked", clear_script_file)
bind("subtitle_scan", "Clicked", start_subtitle_scan)
bind("subtitle_open_out", "Clicked", open_subtitle_output_folder)
bind("subtitle_tree", "ItemClicked", show_subtitle_issue)
for entry in state["labels"]:
    lid = entry["id"]
    bind("swatch_" + lid, "Clicked", (lambda ev=None, _lid=lid: open_color_picker(_lid)))
    bind("apply_" + lid, "Clicked", (lambda ev=None, _lid=lid: apply_label_to_selection(_lid)))
try:
    win_export.On[WIN_ID].Close = on_close
    win_color.On[COLOR_WIN_ID].Close = on_close
    win_subtitle.On[SUBTITLE_WIN_ID].Close = on_close
except Exception:
    log("window bind failed: " + traceback.format_exc())

for index, color in enumerate(PALETTE):
    picker_dialog.On["pick_" + str(index)].Clicked = (lambda ev=None, _c=color: pick_color(_c))
picker_dialog.On["picker_cancel"].Clicked = lambda ev=None: picker_dialog.Hide()
try:
    picker_dialog.On["color_picker_dialog"].Close = lambda ev=None: picker_dialog.Hide()
except Exception:
    pass

# ---------------- start up ----------------
load_presets_into_combo()
rebuild_timeline_tree()
refresh_label_widgets()
refresh_selection_info()
state["page"] = "export"
apply_job_ui(initial_job)

win_color.Hide()
win_subtitle.Hide()
state["page"] = "export"
win_export.Show()
refresh_export_from_file()
check_update(manual=False)
while not state.get("closed"):
    try:
        if state.get("page") == "color":
            active_window = win_color
        elif state.get("page") == "subtitle":
            active_window = win_subtitle
        else:
            active_window = win_export
        ui.QueueEvent(active_window.Find("pump_button"), "Clicked", {})
    except Exception:
        log("UI pump queue failed: " + traceback.format_exc())
        break
    dispatcher.RunLoop()
    if state.get("closed"):
        break
    refresh_export_from_file()
    refresh_subtitle_from_file()
    poll_update()
    time.sleep(0.04)
_active = load_json(ACTIVE_WINDOWS_FILE, {}) or {}
if isinstance(_active, dict) and _active.get("export") == WIN_ID:
    try:
        os.remove(ACTIVE_WINDOWS_FILE)
    except Exception:
        pass
state["closed"] = True
