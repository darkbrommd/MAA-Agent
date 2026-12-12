import faulthandler
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

APP = Path(__file__).resolve().parents[1] / "app"
sys.path.insert(0, str(APP))
import run_diagnostics as diag


class RunDiagnosticsTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.folder = self.base / "logs" / "diagnostics"

    def read(self, role):
        return next(self.folder.glob(f"{role}-*.log")).read_text(encoding="utf-8")

    def test_exit_heartbeat_and_hook_restoration(self):
        original = sys.excepthook, threading.excepthook, faulthandler.is_enabled()
        with diag.session(self.base, "manager"):
            diag.heartbeat()
            diag.heartbeat()
        text = self.read("manager")
        self.assertIn("role=manager pid=", text)
        self.assertEqual(text.count("heartbeat"), 1)
        self.assertIn("exit normal", text)
        self.assertEqual(original, (sys.excepthook, threading.excepthook, faulthandler.is_enabled()))

    def test_exception_stack_omits_values_and_propagates(self):
        with self.assertRaises(ValueError), diag.session(self.base, "agent"):
            raise ValueError("secret-123")
        text = self.read("agent")
        self.assertIn("fatal ValueError", text)
        self.assertIn("test_run_diagnostics.py:", text)
        self.assertNotIn("secret-123", text)
        self.assertNotIn("exit normal", text)

    def test_callback_and_thread_errors_are_not_process_exits(self):
        with patch.object(sys, "excepthook") as main, patch.object(threading, "excepthook") as thread:
            with diag.session(self.base, "manager"):
                try:
                    raise RuntimeError("private")
                except RuntimeError:
                    sys.excepthook(*sys.exc_info())
                worker = threading.Thread(target=lambda: 1 / 0)
                worker.start()
                worker.join()
            main.assert_called_once()
            thread.assert_called_once()
        text = self.read("manager")
        self.assertIn("callback RuntimeError", text)
        self.assertIn("thread ZeroDivisionError", text)
        self.assertIn("exit normal", text)
        self.assertNotIn("private", text)

    def test_abrupt_exit_leaves_flushed_evidence(self):
        code = (
            "import sys, os; from pathlib import Path; sys.path.insert(0, sys.argv[1]); "
            "import run_diagnostics as d; ctx=d.session(Path.cwd(), 'agent'); "
            "ctx.__enter__(); d.heartbeat(); os._exit(17)"
        )
        result = subprocess.run([sys.executable, "-c", code, str(APP)], cwd=self.base, timeout=10)
        self.assertEqual(result.returncode, 17)
        text = self.read("agent")
        self.assertIn("heartbeat", text)
        self.assertNotIn("exit normal", text)

    def test_retention_is_per_role_and_preserves_unrelated_files(self):
        self.folder.mkdir(parents=True)
        note = self.folder / "agent-notes.log"
        note.touch()
        with diag.session(self.base, "manager"):
            pass
        for i in range(12):
            (self.folder / f"agent-20200101-000000-{i:06d}-123.log").touch()
        with patch.object(diag.psutil, "pid_exists", return_value=False):
            with diag.session(self.base, "agent"):
                pass
        self.assertTrue(note.exists())
        self.assertIn("exit normal", self.read("manager"))
        self.assertEqual(len(list(self.folder.glob("agent-2*.log"))), 10)

    def test_unwritable_log_folder_does_not_block_startup(self):
        (self.base / "logs").touch()
        with diag.session(self.base, "agent"):
            diag.heartbeat()
        self.assertFalse(self.folder.exists())
