"""Run the actual Windows helper in a disposable directory after compilation."""
import ctypes
import http.server
import json
import os
from pathlib import Path
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import portable_guard as pg

EXE = None


def wait_until(fn, limit=9):
    end = time.monotonic() + limit
    while not fn():
        if time.monotonic() >= end:
            raise AssertionError("guard state did not change in time")
        time.sleep(.05)


class ProtocolTests(unittest.TestCase):
    def test_payload_and_opt_out(self):
        cfg = dict(bark_key="example", bark_server="https://example.invalid/")
        parts = pg.notification_data(cfg).split(b"\0")
        self.assertEqual(len(parts), 5)
        self.assertEqual(parts[0], b"https://example.invalid/push")
        self.assertEqual(json.loads(parts[1])["title"], pg.ALERTS[0][0])
        self.assertFalse(pg.notification_data(dict(cfg, enable_bark=False)))
        self.assertNotEqual(pg.scope("first"), pg.scope("second"))

    @unittest.skipUnless(sys.platform == "win32", "Windows IPC")
    def test_session_pause_and_role_priority(self):
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "MAA-Watchdog.exe").touch()
            g = pg.Guard(folder)
            gui = pg.Guard(folder, manager=True)
            calls = []
            g._start = lambda cfg: calls.append("backend")
            gui._start = lambda cfg: calls.append("manager")
            g.tick({}, self.fail)
            gui.tick({}, self.fail)
            self.assertEqual(calls, ["backend"])
            g.child = subprocess.CompletedProcess([], 1)
            g.child.poll = lambda: 1
            g.tick({}, self.fail)
            g.close(True)
            gui.tick({}, self.fail)
            self.assertEqual(calls, ["backend"])
            gui.tick({"enable_watchdog": False}, self.fail)
            gui.tick({}, self.fail)
            self.assertEqual(calls, ["backend", "manager"])
            gui.close(True)


    @unittest.skipUnless(sys.platform == "win32", "Windows IPC")
    def test_crash_notifies_once_without_restart(self):
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "MAA-Watchdog.exe").touch()
            failures = []
            g = pg.Guard(folder, on_failure=failures.append)
            g._start = lambda cfg: None
            g.tick({}, self.fail)
            g.child = subprocess.CompletedProcess([], 0xc0000005)
            g.child.poll = lambda: g.child.returncode
            logs = []
            g.tick({}, logs.append)
            g.tick({}, logs.append)
            self.assertEqual(len(failures), 1)
            self.assertEqual(logs, ["Guard: " + failures[0]])
            self.assertIsNone(g.child)
            self.assertEqual(g.pause[0], 1)
            g.close(True)


class Receiver(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.messages.put(data["title"])
        self.send_response(getattr(self.server, 'reply', 200))
        self.end_headers()
        self.wfile.write(b'{"code":200}')

    def log_message(self, *args):
        pass


class NativeTests(unittest.TestCase):
    def setUp(self):
        if not EXE:
            self.skipTest("runs in the Windows build after compilation")
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name)
        shutil.copy2(EXE, self.base)
        self.server = http.server.HTTPServer(("127.0.0.1", 0), Receiver)
        self.server.messages = queue.Queue()
        self.addCleanup(self.server.server_close)
        self.cfg = dict(bark_key="example", bark_server=f"http://127.0.0.1:{self.server.server_port}")
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.shutdown)

    def launch(self, manager=False):
        g = pg.Guard(self.base, manager=manager)
        g.tick(self.cfg, self.fail)
        child = g.child
        self.assertIsNotNone(child)
        self.addCleanup(child.wait, 35)
        self.addCleanup(g.close, True)
        wait_until(lambda: pg.present(self.base, "ready"))
        return g, child

    def test_clean_exit_reopen_and_user_opt_out(self):
        import psutil
        g, child = self.launch()
        p = psutil.Process(child.pid)
        before = sum(p.cpu_times()[:2])
        time.sleep(4.2)
        print("Watchdog: RSS, USS bytes, CPU seconds per 4.2s:", p.memory_info().rss,
              p.memory_full_info().uss, sum(p.cpu_times()[:2]) - before)
        self.assertNotIn("example", " ".join(p.cmdline()))
        g.close(True)
        new, other = self.launch()
        self.assertEqual(child.wait(6), 0)
        wait_until(lambda: pg.present(self.base, "ready"))
        new.tick(dict(self.cfg, enable_watchdog=False), self.fail)
        self.assertEqual(other.wait(6), 0)
        self.assertTrue(self.server.messages.empty())

    def test_wait_for_heartbeat_only_once(self):
        g, child = self.launch()
        ctypes.c_uint32.from_address(g.view.value + 8).value = 1
        self.assertEqual(self.server.messages.get(timeout=10), pg.ALERTS[1][0])
        time.sleep(2.2)
        self.assertTrue(self.server.messages.empty())
        g.close(True)
        self.assertEqual(child.wait(6), 0)

    def test_unexpected_owner_exit(self):
        r = subprocess.run([sys.executable, __file__, "--owner", str(self.base),
                            self.cfg["bark_server"]], timeout=20)
        self.assertEqual(r.returncode, 0)
        self.assertEqual(self.server.messages.get(timeout=15), pg.ALERTS[0][0])
        wait_until(lambda: not pg.present(self.base, "ready"))
        time.sleep(.3)
        self.assertTrue(self.server.messages.empty())

    def test_failed_delivery_retries_then_releases_session(self):
        self.server.reply = 503
        result = subprocess.run([sys.executable, __file__, "--owner", str(self.base),
                                 self.cfg["bark_server"]], timeout=20)
        self.assertEqual(result.returncode, 0)
        for _ in range(2):
            self.assertEqual(self.server.messages.get(timeout=10), pg.ALERTS[0][0])
        time.sleep(.5)
        self.assertTrue(self.server.messages.empty())
        guard, child = self.launch()
        guard.close(True)
        self.assertEqual(child.wait(6), 0)

    def test_explicit_start_after_user_exit(self):
        g, child = self.launch()
        failures = []
        g.on_failure = failures.append
        child.terminate()
        child.wait(6)
        self.assertTrue(g.needs_attention())
        g.tick(self.cfg, self.fail)
        self.assertEqual(failures, [])
        self.assertIsNone(g.child)
        self.assertEqual(pg.request_start(self.base), "")
        self.assertTrue(g.needs_attention())
        g.tick(self.cfg, self.fail)
        restarted = g.child
        wait_until(lambda: pg.present(self.base, "ready"))
        self.assertEqual(pg.request_start(self.base), "")
        g.tick(self.cfg, self.fail)
        self.assertIs(g.child, restarted)
        g.tick(dict(self.cfg, enable_watchdog=False), self.fail)
        restarted.wait(6)
        self.assertIn("设置", pg.request_start(self.base))

    def test_user_ends_disposable_guard(self):
        import psutil
        g, child = self.launch()
        # Only the test's own temporary copy, never a production PID.
        self.assertEqual(Path(psutil.Process(child.pid).exe()).resolve(),
                         (self.base / "MAA-Watchdog.exe").resolve())
        child.terminate()
        child.wait(6)
        for _ in range(3):
            g.tick(self.cfg, self.fail)
        self.assertIsNone(g.child)
        self.assertFalse(pg.present(self.base, "ready"))
        g.tick(dict(self.cfg, enable_watchdog=False), self.fail)
        g.tick(self.cfg, self.fail)
        restarted = g.child
        wait_until(lambda: pg.present(self.base, "ready"))
        g.close(True)
        self.assertEqual(restarted.wait(6), 0)
        self.assertTrue(self.server.messages.empty())

    def test_manager_crash_does_not_end_background_protection(self):
        g, child = self.launch()
        result = subprocess.run([sys.executable, __file__, "--manager", str(self.base)], timeout=12)
        self.assertEqual(result.returncode, 0)
        self.assertEqual(self.server.messages.get(timeout=10), pg.ALERTS[2][0])
        self.assertIsNone(child.poll())
        g.close(True)
        self.assertEqual(child.wait(6), 0)
        self.assertTrue(self.server.messages.empty())

    def test_manager_handoff(self):
        gui, first = self.launch(True)
        g, second = self.launch()
        self.assertEqual(first.wait(6), 5)
        gui.tick(self.cfg, self.fail)
        wait_until(lambda: pg.present(self.base, "ready"))
        gui.close(True)
        g.close(True)
        self.assertEqual(second.wait(6), 0)
        self.assertTrue(self.server.messages.empty())


if __name__ == "__main__":
    if sys.argv[1] == "--manager":
        marker = pg.manager_marker(sys.argv[2])
        time.sleep(4)
        os._exit(0)
    if sys.argv[1] == "--owner":
        g = pg.Guard(sys.argv[2])
        g.tick(dict(bark_server=sys.argv[3], bark_key="example"), print)
        wait_until(lambda: pg.present(g.base, "ready"))
        os._exit(0)
    EXE = Path(sys.argv.pop(1)) / "MAA-Watchdog.exe"
    unittest.main(verbosity=2)
