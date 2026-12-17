"""Per-launch private credentials. Named objects carry only status and coordination."""
import ctypes as c
import hashlib
import json
import mmap
import os
from pathlib import Path
import struct
import subprocess
import sys
from project_paths import config_path

SIZE = 32768
HEADER = 20  # stop, pulse, timeout seconds, config sequence, config length
ALERTS = (
    ("MAA Agent 意外退出", "后台监控已停止，请重新打开 MAA Agent 并确认后台正在运行。"),
    ("MAA Agent 长时间没有响应", "后台检查迟迟没有完成，请查看电脑运行状态。"),
    ("MAA Agent 管理器意外退出", "后台仍在运行，可以重新打开管理器。"),
    ("MAA Agent 管理器意外退出", "请重新打开管理器，确认后台监控状态。"),
)


def scope(base):
    return "MAAGuard_" + hashlib.sha256(str(Path(base).resolve()).casefold().encode()).hexdigest()[:32]


def notification_data(cfg):
    if not cfg.get("enable_bark", True) or not cfg.get("bark_key") or not cfg.get("bark_server"):
        return b""
    parts = [cfg["bark_server"].rstrip("/") + "/push"]
    if "\0" in parts[0]:
        return b""
    for title, body in ALERTS:
        parts.append(json.dumps(dict(device_key=cfg["bark_key"], title=title, body=body,
                                     level="timeSensitive", group="MAA-Agent"), ensure_ascii=False))
    data = "\0".join(parts).encode()
    return data if len(data) <= SIZE - HEADER else b""


def manager_marker(base):
    if sys.platform != "win32":
        return None
    mapping = mmap.mmap(-1, 4, tagname="Local\\" + scope(base) + "_manager")
    mapping[:] = struct.pack("<I", os.getpid())
    return mapping


def close_manager(mapping):
    if mapping is not None:
        if mapping[:] == struct.pack("<I", os.getpid()):
            mapping[:] = bytes(4)
        mapping.close()


def present(base, suffix):
    if sys.platform != "win32" or not base:
        return False
    try:
        api = c.WinDLL("kernel32", use_last_error=True)
        api.OpenEventW.restype = c.c_void_p
        handle = api.OpenEventW(0x100000, False, f"Local\\{scope(base)}_{suffix}")
        if handle:
            api.CloseHandle(c.c_void_p(handle))
            return True
    except (OSError, ValueError):
        pass
    return False


class Guard:
    def __init__(self, base, manager=False):
        self.base = Path(base)
        self.child = None
        self.view = None
        self.seq = self.pulse = 0
        self.last_data = None
        self.manager = manager
        self.attempted = False
        self.presence = None
        self.marker = None
        self.pause = None
        self.config_stamp = None
        self.enabled = None
        self.config = {}

    def _start(self, cfg):
        # Anonymous pagefile section and a real handle to this process. No
        # PID lookup, command-line credentials, files or named credential storage.
        api = c.WinDLL("kernel32", use_last_error=True)
        ptr = c.c_void_p
        api.CreateFileMappingW.restype = api.MapViewOfFile.restype = api.OpenProcess.restype = ptr
        section = ptr(api.CreateFileMappingW(ptr(-1), None, 4, 0, SIZE, None))
        owner = ptr(api.OpenProcess(0x101000, False, os.getpid()))
        try:
            if not section or not owner:
                raise c.WinError(c.get_last_error())
            self.view = ptr(api.MapViewOfFile(section, 2, 0, 0, SIZE))
            if not self.view:
                raise c.WinError(c.get_last_error())
            self.last_data = None
            self._publish(cfg)
            handles = [section.value, owner.value]
            for handle in handles:
                os.set_handle_inheritable(handle, True)
            info = subprocess.STARTUPINFO(lpAttributeList={"handle_list": handles})
            cmd = [str(self.base / "MAA-Watchdog.exe"), scope(self.base), *map(str, handles), "manager" if self.manager else "agent"]
            flags = subprocess.CREATE_NO_WINDOW
            try:
                self.child = subprocess.Popen(cmd, startupinfo=info, close_fds=True,
                                              creationflags=flags | 0x01000000)  # BREAKAWAY_FROM_JOB
            except PermissionError:
                self.child = subprocess.Popen(cmd, startupinfo=info, close_fds=True, creationflags=flags)
        finally:
            for handle in (section, owner):
                if handle:
                    api.CloseHandle(handle)

    def _publish(self, cfg):
        data = notification_data(cfg)
        self.pulse = (self.pulse + 1) & 0xffffffff
        words = (c.c_uint32 * 5).from_address(self.view.value)
        words[2] = max(300, 3 * int(cfg.get("check_interval_seconds", 60)))
        if data != self.last_data:
            words[3] = self.seq + 1
            c.memset(self.view.value + HEADER, 0, SIZE - HEADER)
            c.memmove(self.view.value + HEADER, data, len(data))
            words[4] = len(data)
            self.seq += 2
            words[3] = self.seq
            self.last_data = data
        words[1] = self.pulse

    def tick(self, cfg, log):
        if sys.platform != "win32":
            return
        try:
            if self.pause is None:
                if not (self.base / "MAA-Watchdog.exe").is_file():
                    return
                self.pause = mmap.mmap(-1, 1, tagname="Local\\" + scope(self.base) + "_pause")
                if self.manager:
                    self.marker = manager_marker(self.base)
                else:
                    api = c.WinDLL("kernel32", use_last_error=True)
                    api.CreateEventW.restype = c.c_void_p
                    self.presence = c.c_void_p(api.CreateEventW(None, True, True, "Local\\" + scope(self.base) + "_agent"))
                    if not self.presence:
                        raise c.WinError(c.get_last_error())
            enabled = cfg.get("enable_watchdog", True)
            if self.enabled is False and enabled:
                self.pause[0] = 0
                self.attempted = False
            self.enabled = enabled
            if not enabled:
                self.pause[0] = 2
                self._disarm(True)
                self.attempted = False
                return
            # A Task Manager exit is an opt-out until a new session or an explicit toggle.
            if self.child is not None and self.child.poll() is not None:
                if self.child.returncode in (5, 6):
                    self.attempted = False
                elif self.pause[0] != 2:
                    self.pause[0] = 1
                self._disarm(False)
            if self.manager and present(self.base, "agent"):
                self._disarm(True)
                self.attempted = False
                return
            if self.child is not None:
                self._publish(cfg)
            elif not self.attempted and not self.pause[0]:
                self.attempted = True
                self._start(cfg)
        except Exception as exc:
            log(f"Guard unavailable: {type(exc).__name__}")

    def refresh(self, log):
        try:
            path = config_path(self.base)
            stamp = path.stat().st_mtime_ns
            if self.config_stamp != stamp:
                self.config = json.loads(path.read_text(encoding="utf-8-sig"))
                self.config_stamp = stamp
            self.tick(self.config, log)
        except (OSError, ValueError):
            pass

    def close(self, intentional):
        if self.child and self.child.poll() not in (None, 5, 6) and self.pause[0] == 0:
            self.pause[0] = 1
        self._disarm(intentional)
        if self.presence:
            c.windll.kernel32.CloseHandle(self.presence)
            self.presence = None
        if self.marker and intentional:
            close_manager(self.marker)
            self.marker = None
        if self.pause:
            self.pause.close()
            self.pause = None

    def _disarm(self, intentional):
        if self.view:
            if intentional:
                c.c_uint32.from_address(self.view.value).value = 1
            c.windll.kernel32.UnmapViewOfFile(self.view)
            self.view = None
        self.child = None
