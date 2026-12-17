from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from pathlib import Path

import psutil
from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal

from project_paths import config_path
from portable_guard import present


@dataclass(frozen=True)
class InstanceProcessState:
    label: str
    display_name: str
    running: bool
    pids: tuple[int, ...]


@dataclass(frozen=True)
class ProcessMemoryState:
    name: str
    pid: int
    memory_mb: float
    process_count: int = 1


@dataclass(frozen=True)
class ProcessSnapshot:
    cpu_percent: float
    memory_percent: float
    memory_used_gb: float
    disk_percent: float
    disk_used_gb: float
    disk_total_gb: float
    top_processes: tuple[ProcessMemoryState, ...]
    agent_running: bool
    agent_pid: int | None
    maa_instances: tuple[InstanceProcessState, ...]
    mumu_count: int
    mumu_memory_mb: float
    guard_running: bool = False
    guard_enabled: bool = True


class _WorkerSignals(QObject):
    done = Signal(object)
    failed = Signal(str)


class _ProcessWorker(QRunnable):
    def __init__(self, base_dir: Path):
        super().__init__()
        self.base_dir = base_dir
        self.signals = _WorkerSignals()

    def run(self) -> None:
        try:
            try:
                cfg = json.loads(config_path(self.base_dir).read_text(encoding="utf-8-sig"))
            except (FileNotFoundError, OSError, json.JSONDecodeError):
                cfg = {}
            rows = []
            for proc in psutil.process_iter(["pid", "name", "exe", "memory_info", "cmdline"]):
                try:
                    rows.append({
                        "pid": int(proc.pid),
                        "name": str(proc.info.get("name") or ""),
                        "exe": str(proc.info.get("exe") or ""),
                        "memory": int(getattr(proc.info.get("memory_info"), "rss", 0) or 0),
                        "cmdline": tuple(str(value) for value in (proc.info.get("cmdline") or ())),
                    })
                except (psutil.Error, OSError, TypeError, ValueError):
                    continue
            snapshot = _build_snapshot(cfg, rows, self.base_dir)
        except Exception as exc:
            try:
                self.signals.failed.emit(str(exc))
            except RuntimeError:
                # The manager may already be gone while a final scan finishes.
                pass
            return
        try:
            self.signals.done.emit(snapshot)
        except RuntimeError:
            # Closing a hidden/test window can remove the receiver first.
            pass


def _path_is_below(executable: str, directory: str) -> bool:
    if not executable or not directory:
        return False
    try:
        return Path(executable).resolve().is_relative_to(Path(directory).resolve())
    except (OSError, ValueError):
        return False


def _instance_targets(cfg: dict) -> dict[str, Path]:
    paths = cfg.get("launch_paths") or {}
    return {
        label: Path(paths.get(label) or Path(directory) / "MAA.exe")
        for label, directory in (cfg.get("maa_instance_dirs") or {}).items() if directory
    }


def _instance_for_exe(dirs: dict, targets: dict[str, Path], executable: str, name: str) -> str:
    if not executable:
        return ""
    path = Path(executable)
    for label, target in targets.items():
        if target == path:
            return label
    if name.lower() == "maa.exe":
        for label, directory in dirs.items():
            if _path_is_below(executable, directory):
                return label
    return ""


def launch_instance(base_dir: Path, label: str) -> None:
    cfg = json.loads(config_path(base_dir).read_text(encoding="utf-8-sig"))
    dirs = cfg.get("maa_instance_dirs") or {}
    if not dirs.get(label):
        raise ValueError("实例已移除，请刷新总览。")
    targets = _instance_targets(cfg)
    target = targets[label]
    if list(targets.values()).count(target) > 1:
        raise ValueError("请为不同实例选择各自的启动文件。")
    if not target.is_absolute() or target.suffix.lower() != ".exe" or not target.is_file():
        raise ValueError("请在设置中检查该实例的启动文件。")
    # The dashboard snapshot may predate a manual start outside the manager.
    for proc in psutil.process_iter(["name", "exe"]):
        if _instance_for_exe(dirs, targets, proc.info["exe"], proc.info["name"] or "") == label:
            return
    subprocess.Popen([str(target)], cwd=str(target.parent))


class _LaunchSignals(QObject):
    finished = Signal(str, str)


class InstanceLaunchWorker(QRunnable):
    def __init__(self, base_dir: Path, label: str):
        super().__init__()
        self.base_dir = base_dir
        self.label = label
        self.signals = _LaunchSignals()

    def run(self) -> None:
        error = ""
        try:
            launch_instance(self.base_dir, self.label)
        except Exception as exc:
            error = str(exc)
        self.signals.finished.emit(self.label, error)


def _service_host_name(cmdline: tuple[str, ...]) -> str:
    """Return the concrete Windows service hosted by one svchost process."""
    values = [str(value).strip() for value in cmdline]
    for index, value in enumerate(values):
        lowered = value.casefold()
        if lowered == "-s" and index + 1 < len(values):
            return values[index + 1].strip('"')
        if lowered.startswith("-s="):
            return value[3:].strip('"')
    return ""


def _build_snapshot(cfg: dict, rows: list[dict], disk_path: Path | None = None) -> ProcessSnapshot:
    instance_dirs = {str(key): str(value) for key, value in (cfg.get("maa_instance_dirs") or {}).items()}
    aliases = {str(key): str(value).strip() for key, value in (cfg.get("maa_instance_aliases") or {}).items()}
    targets = _instance_targets(cfg)
    instance_pids: dict[str, list[int]] = {label: [] for label in instance_dirs}
    mumu_names = {str(value).lower() for value in (cfg.get("mumu_process_names") or ())}
    agent_pid = None
    mumu_count = 0
    mumu_memory = 0
    memory_groups: dict[str, dict] = {}
    for row in rows:
        name = row["name"].lower()
        command = " ".join(row["cmdline"]).lower()
        is_agent = (name == "maa-agent.exe" and "--maa-agent-background" in command) or (name.startswith("python") and "agent.py" in command)
        if agent_pid is None and is_agent:
            agent_pid = row["pid"]
        group_key = f"app:{name}"
        group_name = str(row.get("name") or "未知程序")
        matched_instance = _instance_for_exe(instance_dirs, targets, row["exe"], name)
        if matched_instance:
            instance_pids[matched_instance].append(row["pid"])
        is_mumu = name in mumu_names or name.startswith(("mumu", "nemu"))
        if is_mumu:
            mumu_count += 1
            mumu_memory += row["memory"]
        if matched_instance:
            group_key = f"maa:{matched_instance}"
            group_name = f"{aliases[matched_instance]}（{matched_instance}）" if aliases.get(matched_instance) else matched_instance
        elif is_mumu:
            group_key, group_name = "mumu", "MuMu"
        elif is_agent:
            group_key, group_name = "maa-agent", "MAA Agent"
        elif name in {"svchost", "svchost.exe"}:
            service_name = _service_host_name(tuple(row.get("cmdline") or ()))
            if service_name:
                group_key, group_name = f"service:{service_name.casefold()}", f"Windows 服务：{service_name}"
            else:
                # An unidentified service host is not one 84-process app.  It
                # remains part of total system memory but does not enter Top 3.
                group_key = ""
        if group_key:
            group = memory_groups.setdefault(group_key, {"name": group_name, "memory": 0, "count": 0, "pid": row["pid"]})
            group["memory"] += int(row.get("memory") or 0)
            group["count"] += 1
    vm = psutil.virtual_memory()
    try:
        disk = psutil.disk_usage(str(disk_path or Path.cwd()))
        disk_percent = float(disk.percent)
        disk_used_gb = float(disk.used) / 1024**3
        disk_total_gb = float(disk.total) / 1024**3
    except (OSError, psutil.Error):
        disk_percent = disk_used_gb = disk_total_gb = 0.0
    top_processes = tuple(
        ProcessMemoryState(
            str(group["name"]),
            int(group["pid"]),
            float(group["memory"]) / 1048576,
            int(group["count"]),
        )
        for group in sorted(memory_groups.values(), key=lambda item: int(item["memory"]), reverse=True)[:3]
    )
    return ProcessSnapshot(
        cpu_percent=float(psutil.cpu_percent(interval=None)),
        memory_percent=float(vm.percent),
        memory_used_gb=float(vm.total - vm.available) / 1024**3,
        disk_percent=disk_percent,
        disk_used_gb=disk_used_gb,
        disk_total_gb=disk_total_gb,
        top_processes=top_processes,
        agent_running=agent_pid is not None,
        agent_pid=agent_pid,
        guard_running=present(disk_path, "ready"),
        guard_enabled=cfg.get("enable_watchdog", True),
        maa_instances=tuple(
            InstanceProcessState(
                label,
                f"{aliases[label]}（{label}）" if aliases.get(label) else label,
                bool(instance_pids[label]),
                tuple(instance_pids[label]),
            )
            for label in sorted(instance_pids)
        ),
        mumu_count=mumu_count,
        mumu_memory_mb=mumu_memory / 1048576,
    )


class ProcessService(QObject):
    snapshot_ready = Signal(object)
    failed = Signal(str)

    def __init__(self, base_dir: Path, thread_pool: QThreadPool | None = None, parent: QObject | None = None):
        super().__init__(parent)
        self.base_dir = Path(base_dir)
        self.thread_pool = thread_pool or QThreadPool(self)
        if thread_pool is None:
            self.thread_pool.setMaxThreadCount(1)
        self._running = False
        self._worker: _ProcessWorker | None = None

    def refresh(self) -> None:
        if self._running:
            return
        self._running = True
        worker = _ProcessWorker(self.base_dir)
        self._worker = worker
        worker.signals.done.connect(self._finish)
        worker.signals.failed.connect(self._fail)
        self.thread_pool.start(worker)

    def _finish(self, snapshot: ProcessSnapshot) -> None:
        self._running = False
        self._worker = None
        self.snapshot_ready.emit(snapshot)

    def _fail(self, message: str) -> None:
        self._running = False
        self._worker = None
        self.failed.emit(message)

    def wait(self, timeout_ms: int = 5000) -> bool:
        return self.thread_pool.waitForDone(timeout_ms)
