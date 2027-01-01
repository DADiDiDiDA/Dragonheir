# launch_wegame_dragonheir.py
# 通过 WeGame 启动《龙息：神寂》（Dragonheir）的 pretask 脚本（桌面端 / Win32 控制器专用）。
#
# 流程：
#   1. 游戏已在运行 -> 直接跳过（不打扰正在运行的游戏）
#   2. 通过同目录的 wegame.lnk 拉起 WeGame（已在运行则复用其窗口）
#   3. 若侧边栏处于收起状态（左下角只有展开图标、看不到游戏名）-> 点击展开图标
#   4. OCR 识别侧边栏里的「龙息：神寂」-> 点击进入游戏页
#   5. OCR 识别页面右下角按钮：显示「启动」-> 点击；显示「更新」-> 点击后等待更新完成
#      重新变为「启动」再点击；等待游戏进程与游戏窗口出现即结束
#   6. 拉起后台监视进程（close_wegame_when_game_exit.py）：游戏退出后优雅关闭 WeGame
#
# 仅 Win32 控制器执行：interface.json 的 pretask.controller 限定「PC端」，
# 脚本再按 MFAAvalonia 注入的 PI_CONTROLLER 快照校验控制器类型，非 Win32 直接跳过（退出码 0）。
#
# 退出码: 0=成功  1=流程失败  2=未捕获异常  3=wegame.lnk 无效  21=缺少依赖
# 依赖: psutil pyautogui opencv-python numpy pillow（后两者随 pyautogui/pillow 一般已装）
# 说明:
#   - WeGame 窗口为 CEF 窗口（类名 CefTopWindow，标题 WeGame），窗口位置/大小可以变化，
#     识别区域按窗口矩形相对计算；但界面缩放（125%）与分辨率（1920x1080）需与截图时一致，
#     expand_sidebar.png 按 125% 缩放 + 简体中文界面截取。
#   - OCR 使用 Windows 自带 Windows.Media.Ocr（中文版 Windows 默认带中文识别语言），
#     由同目录的 ocr.ps1 完成，不需要额外安装 OCR 库。
import os
import re
import sys
import glob
import json
import time
import shutil
import ctypes
import zipfile
import datetime
import subprocess
import signal
import threading

try:
    import psutil
except ImportError:
    print("缺少依赖 psutil，请先执行: pip install psutil")
    raise SystemExit(21)

# ---------- DPI 修复（必须在 import pyautogui 之前） ----------
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)  # 2 = PER_MONITOR_DPI_AWARE
except Exception:
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass

try:
    import pyautogui
    # 脚本自己控制点击坐标；关闭 FAILSAFE，避免鼠标恰好位于屏幕角落时抛异常打断流程
    pyautogui.FAILSAFE = False
    pyautogui.PAUSE = 0.05
except ImportError:
    print("缺少依赖 pyautogui(+Pillow)，请先执行: pip install pyautogui")
    raise SystemExit(21)

try:
    import cv2
    import numpy as np
except ImportError:
    print("缺少依赖 opencv-python / numpy，请先执行: pip install opencv-python numpy")
    raise SystemExit(21)

from PIL import Image

# ---------- 路径与配置 ----------
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))

# 运行痕迹统一放 __pycache__（已被 .gitignore 忽略，不会进仓库）
LOG_DIR = os.path.join(SCRIPT_DIR, "__pycache__")
try:
    os.makedirs(LOG_DIR, exist_ok=True)
except Exception:
    LOG_DIR = SCRIPT_DIR

WEGAME_LNK = os.path.join(SCRIPT_DIR, "wegame.lnk")
EXPAND_ICON = os.path.join(SCRIPT_DIR, "expand_sidebar.png")
OCR_PS1 = os.path.join(SCRIPT_DIR, "ocr.ps1")
WEGAME_WATCHER_SCRIPT = os.path.join(SCRIPT_DIR, "close_wegame_when_game_exit.py")
POWERSHELL = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"),
                          "System32", "WindowsPowerShell", "v1.0", "powershell.exe")
DEBUG_LOG = os.path.join(LOG_DIR, "pretask_debug.log")
OCR_TMP = os.path.join(LOG_DIR, "ocr_tmp.png")
RUN_LOG = os.path.join(LOG_DIR, "pretask_run.log")
RUN_PID_FILE = os.path.join(LOG_DIR, "pretask.pid")
STOP_FILE = os.path.join(LOG_DIR, "pretask.stop")
TAKEOVER_GRACE = 8                # 等待旧 pretask 优雅退出的秒数，超时才硬杀

CONFIDENCE = 0.85                 # 模板匹配置信度（实测收起态 1.0 / 展开态约 0.68）
OCR_SCALE = 2                     # OCR 前放大倍数，放大后中文识别更完整
WEGAME_PROCESS = "wegame.exe"
GAME_PROCESS = "Dragonheir.exe"
WEGAME_WINDOW_CLASS = "CefTopWindow"
# 冷启动时的「轻装上阵 / ACE 检测中」启动画面：类名 TWINCONTROL、标题同样是 WeGame，
# 不能当成主窗口，否则会在主窗口出现前对着启动画面空等并提前判定失败
WEGAME_SPLASH_CLASSES = ("TWINCONTROL",)
GAME_WINDOW_CLASS = "UnityWndClass"
GAME_TITLE_KEYWORDS = ("龙息", "神寂", "Dragonheir")
GAME_ITEM_KEYWORDS = ("神寂", "龙息")   # OCR 归一化后包含任一即视为游戏条目
TEXT_START = "启动"
TEXT_UPDATE = "更新"

# ---------- 时间参数 ----------
WEGAME_WAIT_TIMEOUT = 180         # 拉起 WeGame 后等待窗口出现的最长时间（冷启动 ACE 检测可能较慢）
PAGE_LOAD_TIMEOUT = 60            # 点击游戏条目后等待页面出现按钮/进度文字的最长时间
READY_TIMEOUT = 25 * 60           # 等待「启动」可点（含更新下载/安装）的最长时长
GAME_WAIT_TIMEOUT = 180           # 点击「启动」后等待游戏窗口出现的时间
POLL_INTERVAL = 3                 # 主循环轮询间隔
POLL_SLOW_INTERVAL = 6            # 长时间等待（例如更新下载中）的轮询间隔
UPDATE_RECLICK_COOLDOWN = 300     # 点击「更新」后的冷却，避免下载中被反复点击打断
SIDEBAR_TIMEOUT = 60              # 等待侧边栏 / 游戏条目出现的最长时间
SIDEBAR_ANIM_WAIT = 1.5           # 展开侧边栏后的动画等待
CLICK_VERIFY_ATTEMPTS = 3         # 最多点击「启动」几次
CLICK_VERIFY_TIMEOUT = 12         # 每次点击后观察多久判定是否生效
CLICK_VERIFY_POLL = 0.5           # 点击后验证循环的轻量检查间隔
CLICK_VERIFY_OCR_INTERVAL = 2     # 点击后验证 OCR 的间隔（降低 PowerShell 调用频率）
CLICK_RETRY_INTERVAL = 4          # 判定未生效后隔多久重新定位并再点
PROGRESS_LOG_INTERVAL = 20        # 进度日志间隔
WEGAME_LOST_RECOVER = 20          # WeGame 窗口消失多久后尝试重新拉起（期间可能短暂重建）
TOTAL_BUDGET = 30 * 60            # 整次运行硬上限（MFA pretask 本身没有超时）
LOG_RETENTION_DAYS = 7

T_START = time.monotonic()


def log(msg):
    line = f"[{datetime.datetime.now().strftime('%H:%M:%S')}] {msg}"
    print(line, flush=True)
    # 日志由脚本自己写入文件，不再由 cmd 重定向 python 的 stdout：
    # 否则残留进程会长期占用日志句柄，导致下一次 pretask 无法写日志直接失败
    try:
        with open(RUN_LOG, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def _is_script_pid(pid, script_name):
    try:
        p = psutil.Process(pid)
        if not p.is_running() or p.status() == psutil.STATUS_ZOMBIE:
            return False
        return script_name.lower() in " ".join(p.cmdline() or []).lower()
    except Exception:
        return False


def _stop_target_pid():
    """读取接管请求文件里记录的新 pretask pid（0 = 无请求）。"""
    try:
        with open(STOP_FILE, "r", encoding="utf-8") as f:
            return int((f.read() or "0").strip() or 0)
    except Exception:
        return 0


def start_stop_watcher():
    """后台监视线程：命中新一轮 pretask 的接管请求时优雅退出。

    terminate()/kill 属于硬杀，atexit / finally 都不会执行；因此接管方先写
    pretask.stop 并等待本进程自行退出（释放 pid 锁、还原窗口置顶、补 END 日志），
    超时才硬杀。本线程每秒检查一次，命中后完成清理再退出。"""

    def _worker():
        me = os.getpid()
        while True:
            pid = _stop_target_pid()
            if pid and pid != me:
                log(f"🛑 收到新一轮 pretask（pid={pid}）的接管请求，优雅退出")
                try:
                    release_launch_pid()
                except Exception:
                    pass
                try:
                    release_wegame_topmost()
                except Exception:
                    pass
                try:
                    ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                    with open(DEBUG_LOG, "a", encoding="utf-8") as f:
                        f.write(f"[{ts}] END code=0 (takeover by pid={pid}) "
                                f"elapsed={time.monotonic() - T_START:.0f}s\n")
                except Exception:
                    pass
                os._exit(0)
            time.sleep(1.0)

    t = threading.Thread(target=_worker, name="pretask-stop-watcher", daemon=True)
    t.start()
    return t

def reset_stale_launch():
    """单实例：结束上一次残留的本脚本进程（例如 MFA 停止任务时未被终止的旧 pretask），
    避免旧流程继续点击 WeGame 或占用运行痕迹；新一次运行接管。"""
    try:
        # 清理上次异常残留的接管请求文件，避免误触发本次的优雅退出
        if os.path.isfile(STOP_FILE):
            os.remove(STOP_FILE)
    except Exception:
        pass
    try:
        old = 0
        if os.path.isfile(RUN_PID_FILE):
            with open(RUN_PID_FILE, "r", encoding="utf-8") as f:
                old = int((f.read() or "0").strip() or 0)
        if old and old != os.getpid() and _is_script_pid(old, "launch_wegame_dragonheir.py"):
            log(f"ℹ️ 发现残留的旧 pretask 进程 pid={old}，先请求其优雅退出再接管")
            try:
                # 写接管请求：旧进程的后台监视线程会在 ≤2s 内完成清理并自行退出
                with open(STOP_FILE, "w", encoding="utf-8") as f:
                    f.write(str(os.getpid()))
            except Exception:
                pass
            deadline = time.time() + TAKEOVER_GRACE
            alive = True
            while time.time() < deadline:
                if not _is_script_pid(old, "launch_wegame_dragonheir.py"):
                    alive = False
                    break
                time.sleep(0.5)
            if alive:
                log(f"ℹ️ 旧 pretask {TAKEOVER_GRACE}s 内未优雅退出，强制结束")
                try:
                    p = psutil.Process(old)
                    p.terminate()
                    try:
                        p.wait(timeout=3)
                    except Exception:
                        pass
                    if _is_script_pid(old, "launch_wegame_dragonheir.py"):
                        p.kill()
                except Exception:
                    pass
    except Exception:
        pass
    try:
        with open(RUN_PID_FILE, "w", encoding="utf-8") as f:
            f.write(str(os.getpid()))
    except Exception:
        pass
    try:
        if os.path.isfile(STOP_FILE):
            os.remove(STOP_FILE)
    except Exception:
        pass

def release_launch_pid():
    try:
        if os.path.isfile(RUN_PID_FILE):
            # Windows 下不能删除仍被打开的文件：先读完并关闭句柄，再删除
            with open(RUN_PID_FILE, "r", encoding="utf-8") as f:
                content = (f.read() or "").strip()
            if content == str(os.getpid()):
                os.remove(RUN_PID_FILE)
    except Exception:
        pass


def stop_old_watchers():
    """结束上一轮游戏留下的 WeGame 监视进程。

    旧监视在检测到旧游戏退出后会关闭 WeGame；如果此时新一轮 pretask 刚好拉起 WeGame，
    旧监视会把新拉起的 WeGame 一起结束（点击「启动」时窗口消失）。新流程开始时接管监视权。
    """
    killed = []
    me = os.getpid()
    for p in psutil.process_iter(["pid", "name", "cmdline"]):
        try:
            if p.info["pid"] == me:
                continue
            cmd = " ".join(p.info.get("cmdline") or [])
            low = cmd.lower()
            if "close_wegame_when_game_exit.py" in low and "--close-now" not in low:
                p.kill()
                killed.append(p.info["pid"])
        except Exception:
            continue
    if killed:
        log(f"ℹ️ 已结束旧的 WeGame 监视进程：{killed}（避免其误关新启动的 WeGame）")
    return killed


def budget_left():
    return max(0, int(TOTAL_BUDGET - (time.monotonic() - T_START)))


def cleanup_old_logs(days=LOG_RETENTION_DAYS):
    """只保留最近 N 天的运行痕迹（日志 / 失败打包）。"""
    cutoff = time.time() - days * 86400
    for pat in ("pretask_run.log*", "pretask_debug.log*", "pretask_fail_*.zip",
                "wegame_watcher.log*"):
        for f in glob.glob(os.path.join(LOG_DIR, pat)):
            try:
                if os.path.getmtime(f) < cutoff:
                    os.remove(f)
            except Exception:
                pass


# ---------- 快捷方式校验（跨设备适配：lnk 必须指向本机存在的 WeGame） ----------
def _lnk_targets(path):
    """粗解 .lnk，返回其中出现的本地路径（不依赖 pywin32 / COM）。"""
    try:
        raw = open(path, "rb").read()
    except Exception:
        return []
    out = []
    for txt in (raw.decode("latin-1", "ignore"), raw.decode("utf-16-le", "ignore")):
        for m in re.finditer(r"[A-Za-z]:\\[^\x00-\x1f<>|]{3,200}", txt):
            cand = m.group().rstrip()
            if cand not in out:
                out.append(cand)
    return out


def check_wegame_shortcut():
    """校验 wegame.lnk 是否适用于当前设备。返回 (ok, 消息)。"""
    if not os.path.isfile(WEGAME_LNK):
        return False, (
            f"未找到 WeGame 快捷方式: {WEGAME_LNK}\n"
            "请右键你电脑上的 WeGame 启动程序（如 WeGame\\wegame.exe）→ 创建快捷方式，\n"
            "把快捷方式移动/重命名到脚本目录并命名为 wegame.lnk")
    targets = _lnk_targets(WEGAME_LNK)
    if not targets:
        return True, ""
    if any(os.path.exists(t) for t in targets):
        return True, ""
    return False, (
        "快捷方式指向的目标在本机不存在: " + "; ".join(targets) + "\n"
        "请删除本目录下的 wegame.lnk，重新为【你本机】的 WeGame 创建快捷方式并命名为 wegame.lnk")


# ---------- 控制器类型校验（仅 Win32 控制器执行） ----------
def is_win32_controller():
    """按 MFAAvalonia 注入的 PI_CONTROLLER 快照校验控制器类型。

    非 Win32 控制器（如安卓模拟器 Adb）返回 (False, 原因)，pretask 应以退出码 0 跳过；
    未提供 PI_CONTROLLER（独立运行 / 旧版 MFA）或解析失败时按 Win32 继续，不阻塞。
    """
    raw = str(os.environ.get("PI_CONTROLLER") or "").strip()
    if not raw:
        return True, "未提供 PI_CONTROLLER（独立运行），按 Win32 控制器继续"
    try:
        info = json.loads(raw)
    except Exception:
        return True, "PI_CONTROLLER 无法解析，按 Win32 控制器继续"
    if not isinstance(info, dict):
        return True, "PI_CONTROLLER 非对象，按 Win32 控制器继续"
    typ = str(info.get("type") or info.get("Type") or "").strip()
    name = str(info.get("name") or info.get("Name") or "").strip()
    if typ and typ.lower() != "win32":
        return False, (f"当前控制器「{name or '未知'}」类型为 {typ}，"
                       "仅 Win32 控制器执行 pretask")
    return True, f"控制器「{name or 'PC端'}」类型 {typ or 'Win32'}"


def spawn_wegame_watcher():
    """拉起后台监视进程：游戏退出后优雅关闭 WeGame（失败不影响 pretask 结果）。"""
    if not os.path.isfile(WEGAME_WATCHER_SCRIPT):
        log(f"⚠️ 未找到 WeGame 监视脚本，跳过自动关闭 WeGame：{WEGAME_WATCHER_SCRIPT}")
        return False
    try:
        # 只用 DETACHED_PROCESS（不能与 CREATE_NO_WINDOW 同时指定）；标准流均已重定向到 DEVNULL
        flags = getattr(subprocess, "DETACHED_PROCESS", 0)
        flags |= getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        subprocess.Popen(
            [sys.executable, WEGAME_WATCHER_SCRIPT, "--game-process", GAME_PROCESS],
            cwd=SCRIPT_DIR,
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            close_fds=True, creationflags=flags)
        log("🕒 已启动后台监视：游戏退出后自动优雅关闭 WeGame")
        return True
    except Exception as e:
        log(f"⚠️ 启动 WeGame 监视进程失败（不影响本次启动）：{e}")
        return False


# ---------- 进程 ----------
def process_running(name):
    for proc in psutil.process_iter(["name"]):
        try:
            if proc.info["name"] and proc.info["name"].lower() == name.lower():
                return True
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            continue
    return False


# ---------- Win32 窗口枚举 / 置顶 / 前台 ----------
_user32 = ctypes.windll.user32
_kernel32 = ctypes.windll.kernel32

SW_SHOW = 5
SW_RESTORE = 9
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOACTIVATE = 0x0010
SWP_SHOWWINDOW = 0x0040
GWL_EXSTYLE = -20
WS_EX_TOPMOST = 0x00000008
VK_MENU = 0x12
KEYEVENTF_KEYUP = 0x0002
_HWND_TOPMOST = ctypes.c_void_p(-1)
_HWND_NOTOPMOST = ctypes.c_void_p(-2)

_EnumProc = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

_user32.SetWindowPos.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int,
                                 ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_uint]
_user32.SetWindowPos.restype = ctypes.c_bool
_user32.GetWindowLongW.argtypes = [ctypes.c_void_p, ctypes.c_int]
_user32.GetWindowLongW.restype = ctypes.c_long
_user32.IsWindow.argtypes = [ctypes.c_void_p]
_user32.IsWindow.restype = ctypes.c_bool
_user32.IsIconic.argtypes = [ctypes.c_void_p]
_user32.IsIconic.restype = ctypes.c_bool
_user32.IsWindowVisible.argtypes = [ctypes.c_void_p]
_user32.IsWindowVisible.restype = ctypes.c_bool
_user32.ShowWindow.argtypes = [ctypes.c_void_p, ctypes.c_int]
_user32.ShowWindow.restype = ctypes.c_bool
_user32.SetForegroundWindow.argtypes = [ctypes.c_void_p]
_user32.SetForegroundWindow.restype = ctypes.c_bool
_user32.BringWindowToTop.argtypes = [ctypes.c_void_p]
_user32.BringWindowToTop.restype = ctypes.c_bool
_user32.GetForegroundWindow.restype = ctypes.c_void_p
_user32.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
_user32.GetWindowThreadProcessId.restype = ctypes.c_uint
_user32.AttachThreadInput.argtypes = [ctypes.c_uint, ctypes.c_uint, ctypes.c_bool]
_user32.AttachThreadInput.restype = ctypes.c_bool
_user32.SetActiveWindow.argtypes = [ctypes.c_void_p]
_user32.SetActiveWindow.restype = ctypes.c_void_p
_user32.SetFocus.argtypes = [ctypes.c_void_p]
_user32.SetFocus.restype = ctypes.c_void_p
_user32.keybd_event.argtypes = [ctypes.c_ubyte, ctypes.c_ubyte, ctypes.c_uint, ctypes.c_void_p]
_user32.SwitchToThisWindow.argtypes = [ctypes.c_void_p, ctypes.c_bool]
_user32.SwitchToThisWindow.restype = None
_user32.GetWindowRect.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_long * 4)]
_user32.GetWindowRect.restype = ctypes.c_bool
_kernel32.GetCurrentThreadId.restype = ctypes.c_uint

_PINNED_HWNDS = set()


def enum_windows():
    """返回所有可见顶层窗口: [{hwnd, title, cls, pid, rect}]。"""
    rows = []

    def cb(hwnd, lparam):
        try:
            if not _user32.IsWindowVisible(hwnd):
                return True
            n = _user32.GetWindowTextLengthW(hwnd)
            buf = ctypes.create_unicode_buffer(n + 1)
            _user32.GetWindowTextW(hwnd, buf, n + 1)
            cls = ctypes.create_unicode_buffer(256)
            _user32.GetClassNameW(hwnd, cls, 256)
            pid = ctypes.c_ulong()
            _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            rect = (ctypes.c_long * 4)()
            _user32.GetWindowRect(hwnd, ctypes.byref(rect))
            rows.append({
                "hwnd": int(hwnd or 0),
                "title": buf.value,
                "cls": cls.value,
                "pid": int(pid.value),
                "rect": (int(rect[0]), int(rect[1]), int(rect[2]), int(rect[3])),
            })
        except Exception:
            pass
        return True

    _user32.EnumWindows(_EnumProc(cb), 0)
    return rows


def is_wegame_splash(w):
    """是否为 WeGame 冷启动的启动画面（ACE 检测中），而非主窗口。"""
    return w["cls"] in WEGAME_SPLASH_CLASSES and "wegame" in w["title"].lower()


def get_wegame_splash():
    for w in enum_windows():
        if is_wegame_splash(w):
            return w
    return None


def get_wegame_window():
    """定位 WeGame 主窗口（CEF 顶层窗口，标题含 WeGame；取面积最大的候选）。

    忽略 TWINCONTROL 启动画面：冷启动时它先于主窗口出现，类名不同但标题也是 WeGame。
    """
    cands = []
    for w in enum_windows():
        l, t, r, b = w["rect"]
        if (r - l) < 400 or (b - t) < 300:
            continue
        if is_wegame_splash(w):
            continue
        if w["cls"] == WEGAME_WINDOW_CLASS:
            cands.append(w)
        elif "wegame" in w["title"].lower():
            # 兼容其他版本 WeGame 窗口类名不同的情况
            cands.append(w)
    if not cands:
        return None
    cands.sort(key=lambda w: (w["rect"][2] - w["rect"][0]) * (w["rect"][3] - w["rect"][1]), reverse=True)
    return cands[0]


def get_game_window():
    for w in enum_windows():
        if w["cls"] == GAME_WINDOW_CLASS and any(k in w["title"] for k in GAME_TITLE_KEYWORDS):
            return w
    return None


def _is_window(hwnd):
    try:
        return bool(hwnd) and bool(_user32.IsWindow(hwnd))
    except Exception:
        return False


def _is_topmost(hwnd):
    try:
        return bool(_user32.GetWindowLongW(hwnd, GWL_EXSTYLE) & WS_EX_TOPMOST)
    except Exception:
        return False


def _set_topmost(hwnd, on=True):
    if not _is_window(hwnd):
        return False
    try:
        if on:
            ok = bool(_user32.SetWindowPos(hwnd, _HWND_TOPMOST, 0, 0, 0, 0,
                                           SWP_NOMOVE | SWP_NOSIZE | SWP_SHOWWINDOW))
            if ok:
                _PINNED_HWNDS.add(hwnd)
            return ok
        ok = bool(_user32.SetWindowPos(hwnd, _HWND_NOTOPMOST, 0, 0, 0, 0,
                                       SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE))
        _PINNED_HWNDS.discard(hwnd)
        return ok
    except Exception:
        return False


def release_wegame_topmost():
    """取消 WeGame 置顶：点击「启动」之后 / 脚本退出时必须调用，
    否则 WeGame 会一直盖在随后启动的游戏窗口上，导致后续识别出错。"""
    hwnds = list(_PINNED_HWNDS)
    _PINNED_HWNDS.clear()
    for hwnd in hwnds:
        try:
            if _is_window(hwnd) and _is_topmost(hwnd):
                _user32.SetWindowPos(hwnd, _HWND_NOTOPMOST, 0, 0, 0, 0,
                                     SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)
        except Exception:
            pass


def keep_window_visible(win):
    """恢复最小化 + 置顶（不抢焦点）；窗口已经可见且置顶时不做任何操作。"""
    hwnd = win["hwnd"]
    try:
        if _user32.IsIconic(hwnd):
            _user32.ShowWindow(hwnd, SW_RESTORE)
    except Exception:
        pass
    if _is_topmost(hwnd):
        return True
    return _set_topmost(hwnd, True)


def bring_to_foreground(hwnd):
    """把窗口抢到前台：后台进程直接 SetForegroundWindow 会被前台锁拒绝，
    这里附加输入队列 + 模拟 Alt 解锁，必要时 SwitchToThisWindow 兜底。"""
    try:
        if _user32.GetForegroundWindow() == hwnd:
            return True
        fg = _user32.GetForegroundWindow()
        cur_tid = _kernel32.GetCurrentThreadId()
        tids = set()
        for h in (fg, hwnd):
            if h:
                tid = _user32.GetWindowThreadProcessId(h, None)
                if tid and tid != cur_tid:
                    tids.add(tid)
        attached = []
        for tid in tids:
            try:
                if _user32.AttachThreadInput(cur_tid, tid, True):
                    attached.append(tid)
            except Exception:
                pass
        try:
            _user32.keybd_event(VK_MENU, 0, 0, None)
            _user32.keybd_event(VK_MENU, 0, KEYEVENTF_KEYUP, None)
            _user32.BringWindowToTop(hwnd)
            _user32.SetForegroundWindow(hwnd)
            _user32.SetActiveWindow(hwnd)
            _user32.SetFocus(hwnd)
        finally:
            for tid in attached:
                try:
                    _user32.AttachThreadInput(cur_tid, tid, False)
                except Exception:
                    pass
        if _user32.GetForegroundWindow() != hwnd:
            try:
                _user32.SwitchToThisWindow(hwnd, True)
            except Exception:
                pass
        return _user32.GetForegroundWindow() == hwnd
    except Exception:
        return False


def activate_wegame(win=None):
    """置顶 + 抢前台，返回最新的窗口信息。"""
    win = win or get_wegame_window()
    if not win:
        return None
    keep_window_visible(win)
    bring_to_foreground(win["hwnd"])
    return get_wegame_window()


def ensure_wegame_visible():
    """截图前调用：保证 WeGame 窗口可见并置顶，返回窗口信息或 None。"""
    win = get_wegame_window()
    if win:
        keep_window_visible(win)
        return win
    return None


# ---------- 截图 / 点击 / 模板匹配 / OCR ----------
def _click_at(x, y):
    pyautogui.moveTo(x, y, duration=0.05)
    time.sleep(0.1)
    pyautogui.click()


def _click_in_wegame(x, y):
    """点击 WeGame 上的目标：先置顶并抢前台，避免点击落到遮挡窗口或只激活窗口。"""
    win = get_wegame_window()
    if not win:
        return False
    activate_wegame(win)
    time.sleep(0.2)
    _click_at(x, y)
    return True


_TEMPLATE_CACHE = {}


def match_template(img, template_path, confidence=CONFIDENCE):
    """在整屏截图中查找模板，返回中心坐标或 None。"""
    if not os.path.isfile(template_path):
        log(f"⚠️ 模板不存在: {template_path}")
        return None
    tpl = _TEMPLATE_CACHE.get(template_path)
    if tpl is None:
        tpl = cv2.imdecode(np.fromfile(template_path, dtype=np.uint8), cv2.IMREAD_COLOR)
        if tpl is None:
            log(f"⚠️ 模板读取失败: {template_path}")
            return None
        _TEMPLATE_CACHE[template_path] = tpl
    screen = cv2.cvtColor(np.array(img.convert("RGB")), cv2.COLOR_RGB2BGR)
    res = cv2.matchTemplate(screen, tpl, cv2.TM_CCOEFF_NORMED)
    _, max_val, _, max_loc = cv2.minMaxLoc(res)
    if max_val >= confidence:
        cx = max_loc[0] + tpl.shape[1] // 2
        cy = max_loc[1] + tpl.shape[0] // 2
        log(f"🎯 模板 {os.path.basename(template_path)} 命中 {max_val:.3f} @ {(cx, cy)}")
        return int(cx), int(cy)
    log(f"模板 {os.path.basename(template_path)} 未命中（最高分 {max_val:.3f} < {confidence}）")
    return None


def ocr_image(img, box=None, scale=OCR_SCALE):
    """对截图（或其裁剪区域）做 OCR，返回 [{text,x,y,w,h}]（屏幕物理像素坐标）。"""
    ox, oy = (0, 0) if box is None else (box[0], box[1])
    crop = img if box is None else img.crop(box)
    if crop.width <= 0 or crop.height <= 0:
        return []
    if scale != 1:
        crop = crop.resize((crop.width * scale, crop.height * scale), Image.LANCZOS)
    try:
        crop.save(OCR_TMP)
    except Exception as e:
        log(f"⚠️ OCR 临时图保存失败: {e}")
        return []
    try:
        r = subprocess.run(
            [POWERSHELL, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", OCR_PS1, "-Path", OCR_TMP],
            capture_output=True, timeout=25,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        out = r.stdout.decode("utf-8", "replace").strip()
        if r.returncode != 0 or not out:
            log(f"⚠️ OCR 无结果（rc={r.returncode}）")
            return []
        data = json.loads(out)
    except Exception as e:
        log(f"⚠️ OCR 调用失败: {e}")
        return []
    lines = []
    for it in data:
        if not isinstance(it, dict) or not it.get("text"):
            continue
        lines.append({
            "text": it["text"],
            "x": ox + float(it.get("x", 0)) / scale,
            "y": oy + float(it.get("y", 0)) / scale,
            "w": float(it.get("w", 0)) / scale,
            "h": float(it.get("h", 0)) / scale,
        })
    return lines


_STRIP_RE = re.compile(r"[\s:：.．·\-—_|,，]+")


def norm_text(s):
    return _STRIP_RE.sub("", s or "")


def line_center(line):
    return int(round(line["x"] + line["w"] / 2)), int(round(line["y"] + line["h"] / 2))


# 识别区域（均相对 WeGame 窗口矩形计算，窗口移动后仍适用）
def sidebar_box(win):
    l, t, _r, _b = win["rect"]
    return (l, t + 320, l + 260, t + 560)


def button_box(win):
    l, t, r, b = win["rect"]
    # 只框住右下角按钮本身，尽量避免带上上方「新闻资讯」列表
    return (r - 480, b - 140, r - 80, b - 15)


def find_game_entry(img, win):
    """OCR 侧边栏，查找「龙息：神寂」条目，返回 (命中行|None, 归一化文本元组)。"""
    lines = ocr_image(img, sidebar_box(win))
    texts = tuple(norm_text(x["text"]) for x in lines)
    for ln in lines:
        t = norm_text(ln["text"])
        if any(k in t for k in GAME_ITEM_KEYWORDS):
            return ln, texts
    return None, texts


def parse_button(lines):
    """解析按钮区域 OCR 结果 -> ('start'|'update'|None, line|None)。

    只认短文本行（按钮文字很短，如「启动」「更新」），避免把区域上方新闻标题里
    恰好出现的「更新」字样误当成按钮；「更新中 / 正在更新 / xx%」等进度提示不算。
    """
    short = []
    for ln in lines:
        t = norm_text(ln["text"])
        if not t or len(t) > 6:
            continue
        short.append((ln, t))
    for ln, t in short:
        if TEXT_START in t:
            return "start", ln
    for ln, t in short:
        if TEXT_UPDATE in t and not any(k in t for k in ("更新中", "正在更新", "更新完", "%")):
            return "update", ln
    return None, None


# ---------- 失败现场打包 ----------
def dump_failure(reason=""):
    try:
        ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        work = os.path.join(LOG_DIR, f"pretask_fail_{ts}")
        os.makedirs(work, exist_ok=True)
        try:
            pyautogui.screenshot(os.path.join(work, "screen.png"))
        except Exception:
            pass
        for lf in (RUN_LOG, DEBUG_LOG, os.path.join(SCRIPT_DIR, "launch_wegame_dragonheir.log")):
            if os.path.isfile(lf):
                try:
                    shutil.copy2(lf, work)
                except Exception:
                    pass
        with open(os.path.join(work, "reason.txt"), "w", encoding="utf-8") as f:
            f.write(f"失败时间: {ts}\n失败原因: {reason}\n")
            f.write(f"cwd: {os.getcwd()}\n__file__: {os.path.abspath(__file__)}\n")
            f.write(f"WEGAME_LNK: {WEGAME_LNK}\nlnk 指向: {'; '.join(_lnk_targets(WEGAME_LNK)) or '(未解析出)'}\n")
            try:
                win = get_wegame_window()
            except Exception as e:
                win = f"(枚举失败: {e})"
            f.write(f"WeGame 窗口: {win}\n")
            f.write(f"模板存在: {os.path.basename(EXPAND_ICON)}={os.path.isfile(EXPAND_ICON)} "
                    f"{os.path.basename(OCR_PS1)}={os.path.isfile(OCR_PS1)}\n")
        zip_path = os.path.join(LOG_DIR, f"pretask_fail_{ts}.zip")
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
            for root, _, files in os.walk(work):
                for name in files:
                    full = os.path.join(root, name)
                    zf.write(full, os.path.relpath(full, work))
        shutil.rmtree(work, ignore_errors=True)
        log(f"📦 已打包失败信息: {zip_path}")
    except Exception as e:
        log(f"⚠️ 打包失败: {e}")


# ---------- 各阶段流程 ----------
def ensure_wegame_window(timeout=WEGAME_WAIT_TIMEOUT):
    """确保 WeGame 窗口存在；没在运行就通过同目录快捷方式拉起。"""
    win = get_wegame_window()
    if win:
        return win
    log(f"🚀 通过快捷方式启动 WeGame: {WEGAME_LNK}")
    started = False
    last_relaunch = 0.0
    start = time.time()
    last_progress = 0
    while time.time() - start < timeout and budget_left() > 0:
        win = get_wegame_window()
        if win:
            log(f"✅ WeGame 主窗口已出现: {win['title']} {win['rect']}")
            return win
        now = time.time()
        splash = get_wegame_splash()
        # 首次启动；或进程在（可能缩在托盘）但主窗口迟迟不出现时，每 30s 再触发一次快捷方式
        if not started or (now - start > 15 and now - last_relaunch >= 30
                           and not splash and process_running(WEGAME_PROCESS)):
            try:
                os.startfile(WEGAME_LNK)
                started = True
                last_relaunch = now
            except Exception as e:
                log(f"⚠️ 启动 WeGame 失败: {e}")
                return None
        elapsed = int(now - start)
        if elapsed - last_progress >= 5:
            state = "WeGame 启动画面（ACE 检测）中，等待主窗口" if splash else "等待 WeGame 窗口"
            log(f"⏳ {state}... {elapsed}s / {timeout}s")
            last_progress = elapsed
        time.sleep(1)
    log(f"⚠️ 等待 WeGame 窗口超时（{timeout}s）")
    return None


def open_game_page():
    """在 WeGame 侧边栏定位并点击「龙息：神寂」。成功返回 True。"""
    start = time.time()
    deadline = start + min(SIDEBAR_TIMEOUT, max(1, budget_left()))
    attempt = 0
    last_sig = None
    while time.time() < deadline:
        attempt += 1
        win = ensure_wegame_visible()
        if not win:
            log("⚠️ WeGame 窗口不见了，等待恢复...")
            time.sleep(POLL_INTERVAL)
            continue
        try:
            img = pyautogui.screenshot()
        except Exception as e:
            log(f"⚠️ 截图失败: {e}")
            time.sleep(POLL_INTERVAL)
            continue

        entry, sig = find_game_entry(img, win)
        # 只在 OCR 文本变化时打印，避免轮询刷屏
        if sig != last_sig:
            if any(sig):
                log("侧边栏 OCR: " + " | ".join(sig))
            last_sig = sig
        if entry is None:
            # 侧边栏可能处于收起状态：找左下角的展开图标并点击
            pos = match_template(img, EXPAND_ICON)
            if pos:
                activate_wegame(win)
                _click_at(pos[0], pos[1])
                log(f"🖱️ 已点击展开侧边栏 {pos}（第 {attempt} 次尝试）")
                time.sleep(SIDEBAR_ANIM_WAIT)
                continue
            log(f"⚠️ 未找到「龙息：神寂」条目，也未找到展开按钮（第 {attempt} 次尝试，"
                f"已等待 {int(time.time() - start)}s）")
            time.sleep(SIDEBAR_ANIM_WAIT)
            continue

        pos = line_center(entry)
        activate_wegame(win)
        _click_at(pos[0], pos[1])
        log(f"🖱️ 已点击「龙息：神寂」条目 {pos}（OCR: {norm_text(entry['text'])}）")
        time.sleep(1.5)
        return True
    if budget_left() <= 0:
        log("⛔ 总时间预算耗尽")
    else:
        log(f"⚠️ {SIDEBAR_TIMEOUT}s 内未能在侧边栏找到「龙息：神寂」")
    return False


# 页面已加载的判定提示词：按钮 / 更新进度类文字（无关杂字不算，避免页面异常时白等完整超时）
_READY_HINTS = ("启动", "更新", "下载", "安装", "校验", "暂停", "继续", "停止", "完成", "%")


def page_ready(lines, kind):
    """按钮区域是否已加载出页面内容：识别到按钮，或出现更新/下载进度类文字。"""
    if kind is not None:
        return True
    for ln in lines or []:
        t = norm_text(ln.get("text", ""))
        if t and any(h in t for h in _READY_HINTS):
            return True
    return False


def wait_page_and_launch():
    """等待游戏页出现「启动」/「更新」按钮；处理更新并点击「启动」。成功返回 True。"""
    t0 = time.time()
    deadline = t0 + READY_TIMEOUT
    page_t0 = t0                      # 当前这一次页面加载的计时起点（重新拉起 WeGame 后会重置）
    last_update_click = 0.0
    last_update_pos = None
    update_clicked = False
    last_progress = 0.0
    page_ready_at = None
    start_attempts = 0
    last_lines_sig = None
    win_lost_since = None

    while time.time() < deadline and budget_left() > 0:
        win = ensure_wegame_visible()
        if not win:
            now = time.time()
            if win_lost_since is None:
                win_lost_since = now
                log("⚠️ WeGame 窗口不见了，等待重新出现...")
                time.sleep(POLL_INTERVAL)
                continue
            if now - win_lost_since < WEGAME_LOST_RECOVER:
                time.sleep(POLL_INTERVAL)
                continue
            # 窗口持续不在（被关闭/崩溃/被外部结束）：尝试重新拉起并回到游戏页，
            # 而不是无日志地空等到 READY_TIMEOUT
            log(f"⚠️ WeGame 窗口已消失 {int(now - win_lost_since)}s，尝试重新拉起...")
            if not ensure_wegame_window(timeout=60):
                log("⛔ 重新拉起 WeGame 失败")
                return False
            log("🔄 WeGame 已重新拉起，重新定位「龙息：神寂」...")
            if not open_game_page():
                log("⛔ 重新拉起后未能在侧边栏找到并点击「龙息：神寂」")
                return False
            page_t0 = time.time()
            page_ready_at = None
            last_lines_sig = None
            win_lost_since = None
            last_update_click = 0.0
            last_update_pos = None
            update_clicked = False
            last_progress = 0.0
            start_attempts = 0
            time.sleep(1.0)
            continue
        win_lost_since = None
        try:
            img = pyautogui.screenshot()
        except Exception as e:
            log(f"⚠️ 截图失败: {e}")
            time.sleep(POLL_INTERVAL)
            continue

        lines = ocr_image(img, button_box(win))
        kind, ln = parse_button(lines)
        now = time.time()
        sig = tuple(norm_text(x["text"]) for x in lines)
        if sig != last_lines_sig:
            if any(sig):
                log("按钮区域 OCR: " + " | ".join(sig))
            last_lines_sig = sig

        if kind == "start":
            pos = line_center(ln)
            start_attempts += 1
            log(f"🎯 找到「启动」按钮 {pos}（第 {start_attempts}/{CLICK_VERIFY_ATTEMPTS} 次点击）")
            if click_start_and_verify(pos):
                release_wegame_topmost()
                return True
            if start_attempts >= CLICK_VERIFY_ATTEMPTS:
                log("⛔ 多次点击「启动」均未生效")
                return False
            time.sleep(CLICK_RETRY_INTERVAL)
            continue

        if page_ready_at is None and page_ready(lines, kind):
            page_ready_at = now
        # 页面迟迟没有按钮/进度类文字 -> 很可能点错了条目或页面异常
        if page_ready_at is None and now - page_t0 > PAGE_LOAD_TIMEOUT:
            log(f"⛔ 点击条目后 {PAGE_LOAD_TIMEOUT}s 内未在按钮区域识别到按钮或更新进度")
            return False

        if kind == "update":
            same_spot = (last_update_pos is None
                         or abs(line_center(ln)[0] - last_update_pos[0]) <= 20
                         and abs(line_center(ln)[1] - last_update_pos[1]) <= 20)
            if now - last_update_click >= UPDATE_RECLICK_COOLDOWN and same_spot:
                pos = line_center(ln)
                activate_wegame(win)
                time.sleep(0.2)
                _click_at(pos[0], pos[1])
                log(f"🔄 检测到「更新」{pos}，已点击并等待更新完成变为「启动」...")
                last_update_click = now
                last_update_pos = pos
                update_clicked = True
                time.sleep(1.0)
                continue

        elapsed = int(now - t0)
        if elapsed - last_progress >= PROGRESS_LOG_INTERVAL:
            state = "更新/安装中，等待「启动」重新出现" if update_clicked else "等待游戏页按钮出现"
            log(f"⏳ {state}... 已等待 {elapsed}s / 上限 {READY_TIMEOUT}s")
            last_progress = elapsed
        # 长时间等待更新时放慢轮询，减少 OCR（每次都要启动 PowerShell）的资源占用
        time.sleep(POLL_INTERVAL if elapsed < 60 else POLL_SLOW_INTERVAL)

    if budget_left() <= 0:
        log(f"⛔ 总时间预算耗尽（{TOTAL_BUDGET}s）")
    else:
        log(f"⚠️ 等待「启动」按钮超时（{READY_TIMEOUT}s），更新可能未完成")
    return False


def click_start_and_verify(pos):
    """点击「启动」一次，并在 CLICK_VERIFY_TIMEOUT 内确认生效：
    游戏进程/窗口出现，或按钮离开「启动」状态；WeGame 窗口收起/消失不直接判生效。
    未生效时由 wait_page_and_launch 重新 OCR 定位后再试（避免坐标偏差时反复点空）。"""
    try:
        if not _click_in_wegame(pos[0], pos[1]):
            log("⚠️ WeGame 窗口已不存在，无法点击「启动」")
            return False
    except Exception as e:
        log(f"⚠️ 点击「启动」失败: {e}")
        return False
    log(f"🖱️ 已点击「启动」{pos}，确认是否生效...")
    t_click = time.time()
    last_ocr = t_click
    while time.time() - t_click < CLICK_VERIFY_TIMEOUT:
        if process_running(GAME_PROCESS) or get_game_window():
            log("✅ 点击已生效：游戏进程已出现")
            return True
        w = ensure_wegame_visible()
        # 窗口暂时消失（包括 WeGame 收起或异常关闭）不能直接当作点击生效：
        # 只有游戏进程/窗口出现，或按钮离开「启动」状态才算成功；否则等待外层恢复流程
        if w:
            now = time.time()
            if now - last_ocr >= CLICK_VERIFY_OCR_INTERVAL:
                last_ocr = now
                try:
                    lines = ocr_image(pyautogui.screenshot(), button_box(w))
                except Exception:
                    lines = []
                kind, _ = parse_button(lines)
                if kind != "start":
                    log("✅ 点击已生效：按钮已离开「启动」状态")
                    return True
        time.sleep(CLICK_VERIFY_POLL)
    log(f"⚠️ 点击后 {CLICK_VERIFY_TIMEOUT}s 内无反应")
    return False


def wait_game_loaded(timeout=GAME_WAIT_TIMEOUT):
    """等待游戏进程与游戏窗口（UnityWndClass / 标题含「龙息」）出现。"""
    timeout = min(timeout, max(1, budget_left()))
    log(f"⏳ 等待游戏启动（进程 {GAME_PROCESS}，超时 {timeout}s）...")
    start = time.time()
    last_progress = 0
    while time.time() - start < timeout:
        proc = process_running(GAME_PROCESS)
        win = get_game_window() if proc else None
        if proc and win:
            log("✅ 游戏进程与窗口已出现，等待窗口加载完成...")
            time.sleep(8)
            return True
        elapsed = int(time.time() - start)
        if elapsed - last_progress >= 10:
            log(f"⏳ 已等待 {elapsed}s（进程={proc}，窗口={'有' if win else '无'}）")
            last_progress = elapsed
        time.sleep(2)
    log(f"⚠️ 等待游戏窗口超时（{timeout}s）")
    return False


# ---------- 主流程 ----------
def main():
    log("=" * 50)
    log("🎯 WeGame 预处理 - 启动《龙息：神寂》并等待加载")
    log("=" * 50)

    # 仅 Win32 控制器执行（安卓端等其它控制器直接跳过，不视为失败）
    ok_ctrl, msg_ctrl = is_win32_controller()
    if not ok_ctrl:
        log(f"ℹ️ {msg_ctrl}，跳过")
        return 0
    log(f"ℹ️ {msg_ctrl}")

    cleanup_old_logs()

    # 0. 快捷方式校验（换设备最常见的失败点前置）
    ok, msg = check_wegame_shortcut()
    if not ok:
        log(f"❌ {msg}")
        dump_failure("wegame.lnk 无效:\n" + msg)
        return 3

    # 0.1 必需资源校验：缺失时尽快失败并打包，避免反复 OCR / 匹配空等到超时
    if not os.path.isfile(OCR_PS1):
        msg = f"未找到 OCR 脚本: {OCR_PS1}，无法识别 WeGame 界面"
        log(f"❌ {msg}")
        dump_failure(msg)
        return 1
    if not os.path.isfile(EXPAND_ICON):
        log(f"⚠️ 未找到侧边栏展开模板: {EXPAND_ICON}（侧边栏收起时将无法展开）")

    # 0.2 接管监视权：结束上一轮游戏留下的 WeGame 监视进程，避免它把本轮新拉起的 WeGame 误关
    stop_old_watchers()

    # 1. 游戏已在运行：直接跳过（仍然拉起监视，游戏退出后优雅关闭 WeGame）
    if get_game_window():
        log("✅ 游戏窗口已在运行，跳过 WeGame 启动流程")
        spawn_wegame_watcher()
        return 0
    if process_running(GAME_PROCESS):
        log("ℹ️ 游戏进程已在运行，等待窗口出现...")
        if wait_game_loaded(60):
            spawn_wegame_watcher()
            return 0
        msg = ("游戏进程 Dragonheir.exe 已在运行，但 60s 内未出现游戏窗口，"
               "疑似残留/卡死进程；请手动结束该进程后重试")
        log(f"❌ {msg}")
        dump_failure(msg)
        return 1

    # 2. 确保 WeGame 窗口就绪并激活
    win = ensure_wegame_window()
    if not win:
        dump_failure("WeGame 窗口未能出现（启动失败或超时）")
        return 1
    win = activate_wegame(win) or win
    time.sleep(1.5)

    # 3. 侧边栏定位并点击「龙息：神寂」
    if not open_game_page():
        dump_failure("未能在 WeGame 侧边栏找到并点击「龙息：神寂」")
        return 1

    # 4. 等待游戏页按钮（启动 / 更新），必要时处理更新
    if not wait_page_and_launch():
        dump_failure("等待「启动」按钮失败（可能更新未完成或页面异常）")
        return 1

    # 5. 等待游戏加载完成
    if not wait_game_loaded():
        dump_failure("点击「启动」后未等到游戏窗口")
        return 1

    # 6. 后台监视：游戏退出后优雅关闭 WeGame
    spawn_wegame_watcher()

    log("✅ 游戏已启动，预处理完成")
    return 0


_EXIT_CODE = None


def _log_exit(*_a):
    try:
        release_wegame_topmost()
    except Exception:
        pass
    try:
        with open(DEBUG_LOG, "a", encoding="utf-8") as f:
            ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            f.write(f"[{ts}] END code={_EXIT_CODE} elapsed={time.monotonic() - T_START:.0f}s\n")
    except Exception:
        pass


if __name__ == "__main__":
    import atexit
    import signal

    def _signal_exit(signum, frame):
        raise KeyboardInterrupt

    # Ctrl+C / CTRL_BREAK / 终止信号统一转为 KeyboardInterrupt，走下面的优雅退出
    for _sig_name in ("SIGINT", "SIGBREAK", "SIGTERM"):
        try:
            signal.signal(getattr(signal, _sig_name), _signal_exit)
        except Exception:
            pass

    atexit.register(_log_exit)
    atexit.register(release_launch_pid)
    reset_stale_launch()
    start_stop_watcher()
    try:
        code = main()
    except KeyboardInterrupt:
        log("⚠️ 收到中断信号（Ctrl+C / 接管），优雅退出")
        code = 130
    except Exception:
        import traceback
        try:
            with open(DEBUG_LOG, "a", encoding="utf-8") as f:
                f.write(traceback.format_exc())
        except Exception:
            pass
        dump_failure("脚本抛出未捕获异常")
        code = 2
    _EXIT_CODE = code
    sys.exit(code)
