"""Local per-process diagnostics. Never collect arguments, exception text or locals."""

from __future__ import annotations

import faulthandler
import os
import re
import sys
import threading
import time
import traceback
from contextlib import contextmanager, suppress
from datetime import datetime
from pathlib import Path

import psutil

from project_paths import version_path

_stream = None
_next_heartbeat = 0.0
_MAX_BYTES = 2 * 1024 * 1024


def _write(message: str, *, final: bool = False) -> None:
    try:
        if _stream is not None and (final or _stream.tell() < _MAX_BYTES):
            print(datetime.now().astimezone().isoformat(timespec="seconds"), message,
                  file=_stream, flush=True)
    except (OSError, ValueError):
        pass


def heartbeat() -> None:
    """Called from the actual event loop, so a hung loop stops reporting."""
    global _next_heartbeat
    now = time.monotonic()
    if _stream is not None and now >= _next_heartbeat:
        _next_heartbeat = now + 300
        _write("heartbeat")


def record_exception(kind: str, exc: BaseException) -> None:
    if _stream is None:
        return
    with suppress(Exception):
        frames = [
            f"  {Path(frame.f_code.co_filename).name}:{line} in {frame.f_code.co_name}"
            for frame, line in traceback.walk_tb(exc.__traceback__)
        ]
        _write(f"{kind} {type(exc).__name__}\n" + "\n".join(frames[-40:]), final=kind == "fatal")


@contextmanager
def session(base: Path, role: str):
    global _stream, _next_heartbeat
    folder = base / "logs" / "diagnostics"
    pid = os.getpid()
    try:
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{role}-{datetime.now():%Y%m%d-%H%M%S-%f}-{pid}.log"
        stream = path.open("x", encoding="utf-8", errors="replace")
    except OSError:
        yield
        return

    _stream = stream
    _next_heartbeat = 0
    old_main, old_thread = sys.excepthook, threading.excepthook
    native = False

    def main_hook(cls, exc, tb):
        record_exception("callback", exc)
        old_main(cls, exc, tb)

    def thread_hook(args):
        record_exception("thread", args.exc_value)
        old_thread(args)

    try:
        version = "unknown"
        with suppress(OSError, UnicodeError):
            version = version_path(base).read_text(encoding="utf-8-sig").strip()
        _write(f"start role={role} pid={pid} ppid={os.getppid()} version={version} "
               f"startup={'--startup' in sys.argv[1:]}")
        with suppress(psutil.Error, OSError, ValueError):
            _write("parents " + " <- ".join(f"{p.name()}({p.pid})" for p in psutil.Process().parents()[:6]))
        with suppress(OSError, psutil.Error):
            pattern = re.compile(rf"{role}-[0-9]{{8}}-[0-9]{{6}}-[0-9]{{6}}-([0-9]+)\.log")
            previous = [p for p in folder.iterdir() if pattern.fullmatch(p.name)]
            for old in sorted(previous, reverse=True)[10:]:
                with suppress(OSError, ValueError, OverflowError):
                    if not psutil.pid_exists(int(old.stem.rsplit("-", 1)[1])):
                        old.unlink()
        if not faulthandler.is_enabled():
            with suppress(OSError, RuntimeError, ValueError):
                faulthandler.enable(file=stream, all_threads=True)
                native = True
        sys.excepthook, threading.excepthook = main_hook, thread_hook
        try:
            yield
        except SystemExit as exc:
            code = exc.code if isinstance(exc.code, int) else int(exc.code is not None)
            _write(f"exit code={code}", final=True)
            raise
        except BaseException as exc:
            record_exception("fatal", exc)
            raise
        else:
            _write("exit normal", final=True)
    finally:
        sys.excepthook, threading.excepthook = old_main, old_thread
        if native:
            faulthandler.disable()
        _stream = None
        with suppress(OSError):
            stream.close()
