# close_wegame_when_game_exit.py
# -*- coding: utf-8 -*-
"""《龙息：神寂》退出后，优雅关闭 WeGame。

由 launch_wegame_dragonheir.py 在确认游戏已启动后，以独立、无窗口进程拉起（单实例）。
- 监视：Dragonheir.exe 进程或游戏窗口（UnityWndClass + 标题含「龙息」）任一存在即视为游戏在运行；
- 触发：两者同时消失并连续稳定 N 秒后，认为游戏（自动化）已结束；
- 关闭：先向 wegame.exe 的可见顶层窗口发送 WM_CLOSE（等同点击关闭按钮），等待一段时间；
        若进程仍驻留（例如缩到托盘），再仅对 wegame.exe 的 PID 执行 taskkill /F /PID
        （不带 /T；此时游戏已退出，不会波及游戏），全程写入 __pycache__/wegame_watcher.log。

独立运行（调试用）：
  python close_wegame_when_game_exit.py --close-now   # 立即优雅关闭当前 WeGame
  python close_wegame_when_game_exit.py               # 按游戏退出触发（默认参数）
"""

from __future__ import annotations

import argparse
import ctypes
import datetime
import os
import subprocess
import sys
import time

try:
    import psutil
except ImportError:
    print("缺少依赖 psutil，请先执行: pip install psutil")
    raise SystemExit(21)

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
LOG_DIR = os.path.join(SCRIPT_DIR, "__pycache__")
try:
    os.makedirs(LOG_DIR, exist_ok=True)
except Exception:
    LOG_DIR = SCRIPT_DIR
WATCHER_LOG = os.path.join(LOG_DIR, "wegame_watcher.log")
LOCK_FILE = os.path.join(LOG_DIR, "wegame_watcher.pid")
LOG_MAX_BYTES = 512 * 1024

GAME_PROCESS = "Dragonheir.exe"
GAME_WINDOW_CLASS = "UnityWndClass"
GAME_TITLE_KEYWORDS = ("龙息", "神寂", "Dragonheir")
WEGAME_PROCESS = "wegame.exe"

POLL_SEC = 2.0            # 轮询间隔
STABLE_SEC = 6.0          # 游戏消失后需连续稳定多久才视为真正退出
GRACE_SEC = 10.0          # WM_CLOSE 后等待 WeGame 自行退出的时间
INITIAL_GRACE_SEC = 90.0  # 启动后多久没看到游戏就认为游戏已经结束
MAX_WAIT_HOURS = 8.0      # 最长监视时长（0 = 不限制）
TASKKILL_TIMEOUT = 10

CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

WM_CLOSE = 0x0010
_user32 = ctypes.windll.user32
_EnumProc = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
_user32.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong)]
_user32.GetWindowThreadProcessId.restype = ctypes.c_ulong
_user32.PostMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p]
_user32.PostMessageW.restype = ctypes.c_bool
_user32.IsWindowVisible.argtypes = [ctypes.c_void_p]
_user32.IsWindowVisible.restype = ctypes.c_bool
_user32.GetWindowTextLengthW.argtypes = [ctypes.c_void_p]
_user32.GetWindowTextLengthW.restype = ctypes.c_int
_user32.GetWindowTextW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_int]
_user32.GetWindowTextW.restype = ctypes.c_int
_user32.GetClassNameW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_int]
_user32.GetClassNameW.restype = ctypes.c_int


# ---------- 日志 ----------
def log(msg: str) -> None:
    line = "[%s] %s" % (datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), msg)
    try:
        if os.path.isfile(WATCHER_LOG) and os.path.getsize(WATCHER_LOG) > LOG_MAX_BYTES:
            os.replace(WATCHER_LOG, WATCHER_LOG + ".1")
    except Exception:
        pass
    try:
        with open(WATCHER_LOG, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


# ---------- 进程 / 窗口 ----------
def pids_of(name: str) -> set:
    out = set()
    for p in psutil.process_iter(["name", "pid"]):
        try:
            if (p.info.get("name") or "").lower() == name.lower():
                out.add(int(p.info["pid"]))
        except Exception:
            continue
    return out


def enum_visible_windows() -> list:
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
            pid = ctypes.c_ulong(0)
            _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            rows.append({"hwnd": int(hwnd or 0), "title": buf.value,
                         "cls": cls.value, "pid": int(pid.value)})
        except Exception:
            pass
        return True

    _user32.EnumWindows(_EnumProc(cb), 0)
    return rows


def game_window_present() -> bool:
    for w in enum_visible_windows():
        if w["cls"] == GAME_WINDOW_CLASS and any(k in w["title"] for k in GAME_TITLE_KEYWORDS):
            return True
    return False


def game_alive(game_process: str) -> bool:
    return bool(pids_of(game_process)) or game_window_present()


# ---------- 单实例锁 ----------
def _pid_alive(pid: int) -> bool:
    try:
        p = psutil.Process(pid)
        if not p.is_running() or p.status() == psutil.STATUS_ZOMBIE:
            return False
        return True
    except Exception:
        return False


def _is_watcher_pid(pid: int) -> bool:
    try:
        cmd = " ".join(psutil.Process(pid).cmdline() or [])
        return os.path.basename(__file__).lower() in cmd.lower()
    except Exception:
        return False


def acquire_lock() -> bool:
    try:
        if os.path.isfile(LOCK_FILE):
            with open(LOCK_FILE, "r", encoding="utf-8") as f:
                old = int((f.read() or "0").strip())
            if old and old != os.getpid() and _pid_alive(old) and _is_watcher_pid(old):
                return False
    except Exception:
        pass
    try:
        with open(LOCK_FILE, "w", encoding="utf-8") as f:
            f.write(str(os.getpid()))
    except Exception:
        pass
    return True


def release_lock() -> None:
    try:
        content = ""
        if os.path.isfile(LOCK_FILE):
            # Windows 下不能删除仍被打开的文件：先读完并关闭句柄，再删除
            with open(LOCK_FILE, "r", encoding="utf-8") as f:
                content = (f.read() or "").strip()
        if content == str(os.getpid()):
            os.remove(LOCK_FILE)
    except Exception:
        pass


# ---------- 优雅关闭 WeGame ----------
def _wegame_tree_pids() -> set:
    """WeGame 进程树：wegame.exe 及全部后代（主窗口 CefTopWindow 属于子进程 browser.exe）。"""
    out = set()
    for pid in pids_of(WEGAME_PROCESS):
        out.add(pid)
        try:
            for c in psutil.Process(pid).children(recursive=True):
                out.add(int(c.pid))
        except Exception:
            continue
    return out


def _alive_pids(pids) -> set:
    alive = set()
    for pid in pids:
        try:
            p = psutil.Process(pid)
            if p.is_running() and p.status() != psutil.STATUS_ZOMBIE:
                alive.add(int(pid))
        except Exception:
            continue
    return alive


def _wait_tree_gone(tree, timeout: float) -> set:
    deadline = time.time() + max(0.0, timeout)
    while True:
        left = _alive_pids(tree)
        if not left or time.time() >= deadline:
            return left
        time.sleep(0.5)


def launch_in_progress() -> bool:
    """是否有一轮新的 pretask 正在启动（此时不能关闭 WeGame，避免误关刚拉起的界面）。"""
    me = os.getpid()
    for p in psutil.process_iter(["pid", "cmdline"]):
        try:
            if p.info["pid"] == me:
                continue
            cmd = " ".join(p.info.get("cmdline") or [])
            if "launch_wegame_dragonheir.py" in cmd:
                return True
        except Exception:
            continue
    return False


def close_wegame(grace: float = GRACE_SEC, abort_if_launching: bool = False) -> str:
    """优雅关闭 WeGame：向 WeGame 进程树的可见顶层窗口发 WM_CLOSE → 等待 →
    仍有残留则仅对这些 WeGame 进程 PID 结束（不带 /T；此时游戏已退出，不会波及游戏）。

    abort_if_launching=True 时，在宽限期结束准备强杀前若检测到新一轮 pretask 已开始，放弃关闭。
    返回 "not_running" | "graceful" | "killed" | "left" | "cancelled"。
    """
    tree = _wegame_tree_pids()
    roots = pids_of(WEGAME_PROCESS)
    if not roots:
        log("WeGame 未运行，无需关闭")
        return "not_running"
    t0 = time.time()
    wins = [w for w in enum_visible_windows() if w["pid"] in tree]
    for w in wins:
        ok = bool(_user32.PostMessageW(w["hwnd"], WM_CLOSE, 0, 0))
        log("向 WeGame 窗口发送 WM_CLOSE：hwnd=0x%X class=%s title=%s pid=%d -> %s"
            % (w["hwnd"], w["cls"], w["title"], w["pid"], "已投递" if ok else "投递失败"))
    if not wins:
        log("未找到 WeGame 可见窗口（可能已最小化到托盘），等待后仍驻留则按 PID 结束")
    left = _wait_tree_gone(tree, grace)
    if not left:
        log("WeGame 已优雅退出（%.1fs）" % (time.time() - t0))
        return "graceful"
    if abort_if_launching and launch_in_progress():
        log("宽限期内检测到新的 pretask 正在启动，中止关闭 WeGame（不再强制结束）")
        return "cancelled"
    log("WM_CLOSE 后 %.0fs 内 WeGame 仍驻留（PID: %s），按 PID 结束（不带 /T）"
        % (grace, ",".join(str(p) for p in sorted(left))))
    for pid in sorted(left):
        try:
            subprocess.run(["taskkill", "/F", "/PID", str(pid)],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           timeout=TASKKILL_TIMEOUT, creationflags=CREATE_NO_WINDOW)
        except Exception as e:
            log("结束 WeGame PID %d 失败：%s" % (pid, e))
    left2 = _wait_tree_gone(left, 3.0)
    if not left2:
        log("WeGame 已结束（PID: %s）" % ",".join(str(p) for p in sorted(left)))
        return "killed"
    log("WeGame 仍有残留 PID：%s，请手动检查" % ",".join(str(p) for p in sorted(left2)))
    return "left"


# ---------- 主流程 ----------
def parse_args(argv=None):
    ap = argparse.ArgumentParser(description="《龙息：神寂》退出后优雅关闭 WeGame")
    ap.add_argument("--game-process", default=GAME_PROCESS)
    ap.add_argument("--stable-seconds", type=float, default=STABLE_SEC)
    ap.add_argument("--grace-seconds", type=float, default=GRACE_SEC)
    ap.add_argument("--initial-grace-seconds", type=float, default=INITIAL_GRACE_SEC)
    ap.add_argument("--max-wait-hours", type=float, default=MAX_WAIT_HOURS,
                    help="最长监视时长（小时），0 表示不限制")
    ap.add_argument("--close-now", action="store_true",
                    help="立即优雅关闭当前 WeGame 并退出（调试用）")
    return ap.parse_args(argv)


def main(argv=None) -> int:
    args = parse_args(argv)
    if args.close_now:
        log("--close-now：立即优雅关闭 WeGame")
        log("结果：%s" % close_wegame(args.grace_seconds))
        return 0

    if not acquire_lock():
        log("已有监视进程在运行，本次退出")
        return 0
    try:
        t0 = time.time()
        deadline = (t0 + args.max_wait_hours * 3600.0) if args.max_wait_hours > 0 else 0.0
        log("监视启动 pid=%d game=%s stable=%.0fs grace=%.0fs"
            % (os.getpid(), args.game_process, args.stable_seconds, args.grace_seconds))
        seen = False
        gone_since = None
        while True:
            now = time.time()
            if os.path.isfile(os.path.join(LOG_DIR, "pretask.stop")):
                log("检测到新一轮 pretask 的接管请求，监视退出（交由新流程接管）")
                return 0
            if game_alive(args.game_process):
                if not seen:
                    log("检测到游戏正在运行，开始监视退出")
                seen = True
                gone_since = None
            elif seen:
                if gone_since is None:
                    gone_since = now
                    log("游戏已退出，等待稳定确认（%.0fs）" % args.stable_seconds)
                elif now - gone_since >= args.stable_seconds:
                    if launch_in_progress():
                        log("检测到新的 pretask 正在启动，放弃本次关闭 WeGame（交由新流程接管）")
                        return 0
                    log("游戏已退出并稳定，开始关闭 WeGame")
                    log("结束：%s" % close_wegame(args.grace_seconds, abort_if_launching=True))
                    return 0
            elif now - t0 >= args.initial_grace_seconds:
                if launch_in_progress():
                    log("检测到新的 pretask 正在启动，放弃本次关闭 WeGame（交由新流程接管）")
                    return 0
                log("启动后 %.0fs 内未检测到游戏，视为游戏已结束，关闭 WeGame"
                    % args.initial_grace_seconds)
                log("结束：%s" % close_wegame(args.grace_seconds, abort_if_launching=True))
                return 0
            if deadline and now >= deadline:
                log("监视超过 %.1f 小时仍未检测到游戏退出，放弃（不关闭 WeGame）"
                    % args.max_wait_hours)
                return 0
            time.sleep(POLL_SEC)
    finally:
        release_lock()


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        log("监视被中断，优雅退出")
        sys.exit(130)
    except Exception:
        import traceback
        try:
            with open(WATCHER_LOG, "a", encoding="utf-8") as f:
                f.write(traceback.format_exc() + "\n")
        except Exception:
            pass
        sys.exit(2)
