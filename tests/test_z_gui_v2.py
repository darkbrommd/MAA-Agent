"""Qt GUI tests run after the legacy Tk suite to keep toolkit teardown isolated."""

from __future__ import annotations

import ctypes
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from importlib import import_module
from types import SimpleNamespace
from unittest.mock import patch
from datetime import date, datetime, timedelta
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parents[1]
APP_DIR = ROOT / "app"
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from PySide6.QtCore import QCoreApplication, QEventLoop, QObject, QPoint, QPointF, QRect, QRectF, QThreadPool, Qt, Signal
from PySide6.QtGui import QIcon, QImage, QPainter, QWheelEvent
from PySide6.QtWidgets import (
    QApplication,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QStyle,
    QStyleOptionComboBox,
    QVBoxLayout,
    QWidget,
)

from gui.components.resource_chart import ResourceChart
from gui.components.date_picker import DATE_NAV_SPACING, DatePicker
from gui.components.dialogs import ResourceDetailDialog, ScheduleErrorDialog
from gui.components.page_header import HEADER_ACTION_HEIGHT, HEADER_HEIGHT
from gui.components.responsive_layout import responsive_card_rect
from gui.components.timeline_delegate import TimelineDelegate, compute_card_layout, compute_day_navigation_layout
from gui.components.time_picker import TIME_COMBO_WIDTH
from gui.components.toggle_switch import ToggleSwitch
from gui.main_window import MainWindow
from gui.first_run_wizard import FirstRunWizard, needs_first_run
from gui.models.news_model import NewsModel
from gui.pages.dashboard import DashboardPage
from gui.pages.news import NewsPage, format_news_body_html, format_update_time
from gui.pages.logs import LogsPage
from gui.models.schedule_model import ScheduleModel, schedule_row_key
from gui.pages.resources import (
    ResourcesPage,
    _WhitelistSaveWorker,
)
from gui.pages.schedule import (
    SCHEDULE_HEADER_TO_NAV_GAP,
    SCHEDULE_NAV_TO_OPTIONS_GAP,
    SCHEDULE_OPTIONS_TO_LIST_GAP,
    SCHEDULE_OPTION_HEIGHT,
    SchedulePage,
    _OverrideWorker,
)
from gui.resource_paths import resource_path
from gui.services.dashboard_service import DashboardSnapshot, dashboard_source_signature, load_dashboard_snapshot
from gui.services.config_service import atomic_save_config_file
from gui.services import agent_control_service
from gui.services.log_service import line_matches, read_log_chunk
from gui.services.news_service import NewsSnapshot
from gui.services.process_service import _build_snapshot, launch_instance
from gui.services.schedule_service import (
    decorate_schedule_rows,
    mark_schedule_run_day,
    occurrence_key,
    schedule_current_day,
    schedule_day_bounds,
    schedule_run_records,
)
from gui.pages.settings.page import DIAGNOSTIC_CASES
from notification_samples import SAMPLES_BY_LABEL
from gui.state.refresh_manager import RefreshManager
from gui.state.app_state import AppState
from gui.themes.tokens import DARK, LIGHT, load_stylesheet
from gui import windows_titlebar
from gui.windows_titlebar import apply_windows_titlebar_theme

manager_main = import_module("gui.main")


class _FakeTray(QObject):
    show_requested = Signal()
    hide_requested = Signal()
    agent_action_requested = Signal(str)
    quit_requested = Signal()

    def __init__(self):
        super().__init__()
        self.available = True
        self.messages = []

    def show_message(self, title, message):
        self.messages.append((title, message))

    def shutdown(self):
        pass


def process_events(milliseconds: int = 80) -> None:
    deadline = time.monotonic() + milliseconds / 1000
    while time.monotonic() < deadline:
        QCoreApplication.processEvents(QEventLoop.ProcessEventsFlag.AllEvents, 10)


def wait_until(predicate, milliseconds: int = 1000) -> bool:
    deadline = time.monotonic() + milliseconds / 1000
    while time.monotonic() < deadline:
        QCoreApplication.processEvents(QEventLoop.ProcessEventsFlag.AllEvents, 10)
        if predicate():
            return True
        time.sleep(0.005)
    return bool(predicate())


class GuiV2Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_resource_header_survives_late_theme_and_first_show(self):
        # MainWindow constructs this page before adding it to the styled stack.
        # A pre-parenting sizeHint must not become a permanent height limit.
        with tempfile.TemporaryDirectory() as temporary, patch.object(ResourcesPage, "_load_whitelist", lambda self: None):
            host = QWidget()
            host.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
            layout = QVBoxLayout(host)
            layout.setContentsMargins(0, 0, 0, 0)
            page = ResourcesPage(Path(temporary), {})
            host.setStyleSheet(load_stylesheet("dark"))
            layout.addWidget(page)
            host.resize(1080, 700)
            host.show()
            try:
                for theme in ("dark", "light"):
                    host.setStyleSheet(load_stylesheet(theme))
                    for segment in (None, 1, 0):
                        if segment is not None:
                            page._switch_segment(segment)
                        process_events(30)
                        widgets = [page.history_button, page.whitelist_button]
                        if segment != 1:
                            widgets += [page.date_picker.button, page.previous_day_button,
                                        page.today_button, page.summary, page.uptime_label]
                        for widget in widgets:
                            with self.subTest(theme=theme, segment=segment, text=widget.text()):
                                self.assertGreaterEqual(widget.height(), widget.minimumSizeHint().height())
                                ancestor = widget.parentWidget()
                                while ancestor is not host:
                                    rect = QRect(widget.mapTo(ancestor, QPoint(0, 0)), widget.size())
                                    self.assertTrue(ancestor.rect().contains(rect),
                                                    f"{widget.text()} clipped by ancestor: {rect}, {ancestor.rect()}")
                                    ancestor = ancestor.parentWidget()
                        if segment != 1:
                            self.assertEqual(page.uptime_label.mapTo(page, page.uptime_label.rect().bottomLeft()).y(),
                                             page.summary.mapTo(page, page.summary.rect().bottomLeft()).y())
            finally:
                host.close()

    def test_date_picker_keeps_month_markers_and_requests_visible_month(self):
        picker = DatePicker(date(2026, 11, 26))
        markers = {date(2026, 11, 25): "warning", date(2026, 11, 26): "normal"}
        picker.set_markers(markers)
        requested = []
        picker.month_changed.connect(lambda year, month: requested.append((year, month)))
        picker.open_calendar()
        self.assertEqual(picker._popup._markers, markers)
        self.assertEqual(requested[-1], (2026, 11))
        picker._popup.close()
        picker.close()

    def test_theme_tokens_and_qss_are_complete(self):
        for theme in (DARK, LIGHT):
            self.assertTrue(theme.background.startswith("#"))
            self.assertTrue(theme.disabled_background.startswith("#"))
            self.assertTrue(theme.running_card.startswith("#"))
            self.assertTrue(theme.next_card.startswith("#"))
            self.assertTrue(theme.future_card.startswith("#"))
            self.assertTrue(theme.ended_card.startswith("#"))
            self.assertTrue(theme.off_card.startswith("#"))
            self.assertNotEqual(theme.future_card, theme.ended_card)
            self.assertNotEqual(theme.ended_card, theme.off_card)
            stylesheet = load_stylesheet(theme.name)
            self.assertIn("QFrame#NavigationRail", stylesheet)
            self.assertIn('QLabel#StatusPill[status="running"]', stylesheet)
            self.assertIn('QPushButton#StatusPill[status="running"]', stylesheet)
            self.assertIn("QListView::item:selected", stylesheet)
            self.assertNotIn("QWidget {\n    background:", stylesheet)
            self.assertNotIn("{background}", stylesheet)
        self.assertTrue(resource_path("assets", "icons", "calendar.svg").is_file())

    def test_native_windows_titlebar_tracks_the_app_theme(self):
        class FakeDwm:
            def __init__(self):
                self.calls = []

            def DwmSetWindowAttribute(self, hwnd, attribute, pointer, size):
                self.calls.append(
                    (
                        hwnd.value,
                        attribute.value,
                        ctypes.cast(pointer, ctypes.POINTER(ctypes.c_uint)).contents.value,
                        size.value,
                    )
                )
                return 0

        class DummyWindow:
            @staticmethod
            def winId():
                return 1234

        fake_dwm = FakeDwm()
        fake_windll = SimpleNamespace(dwmapi=fake_dwm)
        with (
            patch.object(windows_titlebar.sys, "platform", "win32"),
            patch.object(windows_titlebar.ctypes, "windll", fake_windll, create=True),
        ):
            self.assertTrue(apply_windows_titlebar_theme(DummyWindow(), "dark"))
            self.assertEqual([call[1] for call in fake_dwm.calls], [20, 35, 36])
            self.assertEqual(fake_dwm.calls[0][2], 1)
            self.assertNotEqual(fake_dwm.calls[1][2], 0xFFFFFFFF)
            self.assertNotEqual(fake_dwm.calls[2][2], 0xFFFFFFFF)

            fake_dwm.calls.clear()
            self.assertTrue(apply_windows_titlebar_theme(DummyWindow(), "light"))
            self.assertEqual([call[1] for call in fake_dwm.calls], [20, 35, 36])
            self.assertEqual(fake_dwm.calls[0][2], 0)
            self.assertEqual(fake_dwm.calls[1][2:], (0xFFFFFFFF, ctypes.sizeof(ctypes.c_uint)))
            self.assertEqual(fake_dwm.calls[2][2:], (0xFFFFFFFF, ctypes.sizeof(ctypes.c_uint)))

        with patch.object(windows_titlebar.sys, "platform", "linux"):
            self.assertFalse(apply_windows_titlebar_theme(DummyWindow(), "dark"))

    def test_application_icon_exposes_native_windows_sizes(self):
        icon = QIcon(str(ROOT / "assets" / "app_icon.ico"))
        sizes = {(size.width(), size.height()) for size in icon.availableSizes()}
        self.assertTrue({(16, 16), (24, 24), (32, 32), (48, 48), (256, 256)}.issubset(sizes))

    def test_gui_resource_path_prefers_onefile_bundle(self):
        with tempfile.TemporaryDirectory() as temporary:
            bundle = Path(temporary)
            icon = bundle / "assets" / "icons" / "calendar.svg"
            icon.parent.mkdir(parents=True)
            icon.write_text("<svg/>", encoding="utf-8")
            with (
                patch.object(sys, "frozen", True, create=True),
                patch.object(sys, "_MEIPASS", str(bundle), create=True),
                patch.object(sys, "executable", str(bundle / "MAA-Agent.exe")),
            ):
                self.assertEqual(resource_path("assets", "icons", "calendar.svg"), icon)

    def test_background_launcher_path_imports_no_pyside(self):
        code = (
            "import sys,types; "
            f"sys.path.insert(0, {str(APP_DIR)!r}); "
            "sys.argv=['launcher','--maa-agent-background']; "
            "module=types.ModuleType('agent'); module.main=lambda:None; sys.modules['agent']=module; "
            "import launcher; launcher.main(); "
            "print(any(name.startswith('PySide6') for name in sys.modules))"
        )
        result = subprocess.run(
            [sys.executable, "-c", code],
            cwd=ROOT,
            text=True,
            capture_output=True,
            check=True,
        )
        self.assertEqual(result.stdout.strip(), "False")

    def test_manager_launch_respects_agent_autostart_and_tray_settings(self):
        cases = (
            ([], {}, False, True),
            (["--startup"], {"gui_start_agent_on_launch": True}, True, True),
            (["--startup"], {"gui_start_agent_on_launch": False}, True, False),
            (["--startup"], {"gui_start_minimized": False}, False, True),
        )
        for args, config, minimized, autostart in cases:
            with self.subTest(args=args, config=config), tempfile.TemporaryDirectory() as temporary:
                base_dir = Path(temporary)
                atomic_save_config_file(base_dir, {"setup_completed": True, **config})
                with (
                    patch.object(sys, "argv", ["launcher", *args]),
                    patch.object(manager_main, "project_root", return_value=base_dir),
                    patch.object(manager_main, "_set_windows_app_id"),
                    patch.object(manager_main, "QApplication") as app,
                    patch.object(manager_main, "MainWindow") as window_class,
                    patch.object(manager_main, "TrayController") as tray_class,
                ):
                    app.instance.return_value.exec.return_value = 0
                    tray_class.return_value.available = True
                    self.assertEqual(manager_main.main(), 0)
                window = window_class.return_value
                if minimized:
                    window.hide_to_tray.assert_called_once_with()
                    window.show.assert_not_called()
                else:
                    window.show.assert_called_once_with()
                    window.hide_to_tray.assert_not_called()
                if autostart:
                    window.agent_control.run.assert_called_once_with("start_if_needed")
                else:
                    window.agent_control.run.assert_not_called()

    def test_manager_does_not_start_agent_when_first_run_is_cancelled(self):
        with (
            tempfile.TemporaryDirectory() as temporary,
            patch.object(manager_main, "project_root", return_value=Path(temporary)),
            patch.object(manager_main, "_set_windows_app_id"),
            patch.object(manager_main, "QApplication"),
            patch.object(manager_main, "MainWindow") as window_class,
            patch.object(manager_main, "FirstRunWizard") as wizard_class,
        ):
            wizard_class.return_value.exec.return_value = manager_main.QDialog.DialogCode.Rejected
            self.assertEqual(manager_main.main(), 0)
        window_class.assert_not_called()

    def test_user_facing_copy_avoids_internal_jargon(self):
        paths = (
            APP_DIR / "gui" / "main_window.py",
            APP_DIR / "gui" / "first_run_wizard.py",
            APP_DIR / "gui" / "pages" / "settings" / "page.py",
            APP_DIR / "gui" / "pages" / "dashboard.py",
            APP_DIR / "gui" / "pages" / "schedule.py",
            APP_DIR / "gui" / "pages" / "resources.py",
            APP_DIR / "gui" / "pages" / "news.py",
            APP_DIR / "gui" / "pages" / "logs.py",
            APP_DIR / "gui" / "components" / "dialogs.py",
            APP_DIR / "gui" / "services" / "schedule_service.py",
        )
        source = "\n".join(path.read_text(encoding="utf-8") for path in paths)
        for forbidden in (
            "监督预期", "代理健康检查", "本地缓存", "增量更新", "全部重拉",
            "资源采样", "缓存命中", "运行记录长时间没有终态", "启动证据",
            "正常停止当前 Agent", "PySide6 GUI", "稳定 Tk GUI",
        ):
            self.assertNotIn(forbidden, source)

    def test_config_service_saves_atomically_with_backup(self):
        with tempfile.TemporaryDirectory() as temporary:
            base_dir = Path(temporary)
            path = base_dir / "config" / "config.json"
            path.parent.mkdir(parents=True)
            original = {"bark_key": "old-secret", "check_interval_seconds": 60}
            path.write_text(json.dumps(original), encoding="utf-8")
            updated = {"bark_key": "new-secret", "ai_api_key": "ai-secret", "check_interval_seconds": 30}
            atomic_save_config_file(base_dir, updated)
            self.assertEqual(json.loads(path.read_text(encoding="utf-8")), updated)
            self.assertEqual(json.loads(path.with_suffix(".json.bak").read_text(encoding="utf-8")), original)

    def test_first_run_wizard_defaults_and_legacy_detection(self):
        with tempfile.TemporaryDirectory() as temporary:
            base_dir = Path(temporary)
            (base_dir / "config").mkdir()
            (base_dir / "config" / "config.json").write_text(
                json.dumps({"maa_instance_dirs": {"MAA1": "D:/MAA"}}), encoding="utf-8"
            )
            self.assertFalse(needs_first_run(base_dir))
            wizard = FirstRunWizard(base_dir)
            self.assertEqual(wizard.instance_count.currentIndex(), 0)
            self.assertFalse(wizard.enable_bark.isChecked())
            self.assertTrue(wizard.maa2_row.isHidden())
            self.assertTrue(wizard.bark_key.isHidden())
            wizard.reject()

    def test_expected_task_picker_imports_disabled_rows_and_keeps_profile_choices(self):
        from gui.pages.settings.page import SettingsPage
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            (base / "config").mkdir()
            maa = base / "queue.json"
            task = {"TaskType": "Fight", "Name": "活动", "IsEnable": False}
            profiles = {"A": {"TaskQueue": [task, {"TaskType": "DepotMaintain", "Name": ""}]},
                        "B": {"TaskQueue": [task]}}
            maa.write_text(json.dumps({"Configurations": profiles}))
            config = {"maa_instance_dirs": {"MAA1": str(base), "MAA2": str(base / "other")},
                      "maa_gui_config_paths": {"MAA1": str(maa), "MAA2": str(maa)}}
            atomic_save_config_file(base, config)
            page = SettingsPage(base, {}, "dark")
            page.service.wait()
            process_events()
            self.assertTrue(page.task_panel.isHidden())
            toggle = page._toggles["enable_expected_tasks"][0]
            toggle.setChecked(True)
            toggle.toggled.emit(True)
            self.assertFalse(page.task_panel.isHidden())
            self.assertEqual(len(page.task_boxes), 10)
            key = ("MAA2", "B", "Fight:活动")
            page.task_boxes[key].setChecked(True)
            page._refresh_tasks()
            data = page._collect()
            self.assertTrue(data["enable_expected_tasks"])
            self.assertEqual(data["expected_tasks"], {"MAA2": {"B": ["Fight:活动"]}})
            page._load_snapshot(data)
            self.assertTrue(page.task_boxes[key].isChecked())
            task["Name"] = "新活动"
            maa.write_text(json.dumps({"Configurations": profiles}))
            page._refresh_tasks()
            self.assertIn("暂停检查", page.task_boxes[key].text())
            self.assertFalse(page.task_boxes["MAA2", "B", "Fight:新活动"].isChecked())
            page.instance_count.setCurrentIndex(0)
            self.assertFalse(any(k[0] == "MAA2" for k in page.task_boxes))
            page.close()

    def test_monitoring_import_reset_account_switch_and_autosave(self):
        from gui.pages.settings.page import SettingsPage
        from gui.services.config_service import load_config_file
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            maa = base / "queue.json"
            profiles = {"Default": {"TaskQueue": [
                {"TaskType": "Fight", "Name": "活动", "IsEnable": True},
                {"TaskType": "Fight", "Name": "日常", "IsEnable": False}]}}
            maa.write_text(json.dumps({"Configurations": profiles}))
            config = {"maa_instance_dirs": {"MAA1": str(base), "MAA2": str(base / "other")},
                      "maa_gui_config_paths": {"MAA1": str(maa), "MAA2": str(maa)}}
            atomic_save_config_file(base, config)
            page = SettingsPage(base, {"section": 1}, "light")
            page.service.wait()
            process_events()
            page._autosave.setInterval(10)
            def enable(value):
                switch = page._toggles["enable_expected_tasks"][0]
                switch.setChecked(value)
                switch.toggled.emit(value)
            enable(True)
            process_events()
            page.service.wait()
            process_events()
            self.assertEqual(load_config_file(base)["expected_tasks"]["MAA1"], {"Default": ["Fight:活动"]})
            self.assertFalse(any("Default" in w.text() for w in page.findChildren(QLabel)))
            page.task_boxes["MAA1", "Default", "Fight:活动"].click()
            page.watch_boxes["MAA2"].click()
            enable(False)
            enable(True)
            self.assertNotIn("MAA1", page._task_selection())
            self.assertFalse(page.watch_boxes["MAA2"].isChecked())
            page._refresh_tasks(reset="MAA1")
            page.flush_settings()
            process_events()
            saved = load_config_file(base)
            self.assertEqual(saved["expected_tasks"]["MAA1"], {"Default": ["Fight:活动"]})
            self.assertFalse(saved["expected_task_watch"]["MAA2"])
            self.assertEqual(saved["expected_tasks"]["MAA2"], {"Default": ["Fight:活动"]})
            saved["schedule_day_start_time"] = "05:00"
            atomic_save_config_file(base, saved)
            page.task_boxes["MAA1", "Default", "Fight:活动"].click()
            page._save()
            page.task_boxes["MAA1", "Default", "Fight:活动"].click()
            page.close()
            process_events()
            saved = load_config_file(base)
            self.assertEqual(saved["schedule_day_start_time"], "05:00")
            self.assertIn("MAA1", saved["expected_tasks"])

    def test_autosave_rejects_invalid_edits_and_recovers(self):
        from gui.pages.settings.page import SettingsPage
        from gui.services.config_service import load_config_file
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            config = {"maa_instance_dirs": {"MAA1": str(base)}, "bark_retry_attempts": 60}
            atomic_save_config_file(base, config)
            page = SettingsPage(base, {}, "dark")
            page.service.wait()
            process_events()
            page._autosave.setInterval(10)
            edit = page._line_edits["bark_retry_attempts"]
            edit.setText("-1")
            edit.textEdited.emit("-1")
            process_events()
            self.assertIn("尚未保存", page.save_status.text())
            self.assertEqual(load_config_file(base), config)
            edit.setText("20")
            edit.textEdited.emit("20")
            process_events()
            page.service.wait()
            process_events()
            self.assertEqual(load_config_file(base)["bark_retry_attempts"], 20)
            page.close()

    def test_settings_syncs_proxy_toggles_hides_maa2_and_masks_keys(self):
        with tempfile.TemporaryDirectory() as temporary:
            base_dir = Path(temporary)
            (base_dir / "config").mkdir(parents=True)
            (base_dir / "state").mkdir()
            (base_dir / "metadata").mkdir()
            (base_dir / "metadata" / "VERSION").write_text("2.0.0", encoding="utf-8")
            config = {
                "setup_completed": True,
                "maa_instance_dirs": {"MAA1": "D:/MAA/one"},
                "maa_instance_aliases": {"MAA1": "主账号"},
                "maa_gui_config_paths": {"MAA1": "D:/custom/gui.json"},
                "maa_log_paths": ["D:/custom/asst.log"],
                "launch_paths": {"MAA1": "D:/custom/MAA.exe", "MuMu": "D:/MuMu.exe"},
                "auto_start_apps_with_agent": {"MAA1": False, "MuMu": False},
                "enable_proxy_healthcheck": True,
                "startup_process_grace_minutes": 10.0,
                "bark_key": "must-not-appear",
            }
            (base_dir / "config" / "config.json").write_text(json.dumps(config), encoding="utf-8")
            window = MainWindow(base_dir)
            window.show_page("settings")
            page = window._pages["settings"]
            page.service.wait()
            process_events(100)
            self.assertEqual(page.section_stack.count(), 6)
            section_names = [page.section_list.item(index).text() for index in range(page.section_list.count())]
            self.assertNotIn("全部配置", section_names)
            self.assertEqual(page.instance_count.currentIndex(), 0)
            self.assertTrue(page.instance_cards["MAA2"].isHidden())
            self.assertTrue(page.preview_buttons["MAA2 未运行"].isHidden())
            proxy_toggles = page._toggles["enable_proxy_healthcheck"]
            self.assertEqual(len(proxy_toggles), 2)
            proxy_toggles[0].toggled.emit(False)
            self.assertTrue(all(not toggle.isChecked() for toggle in proxy_toggles))
            self.assertEqual(page._line_edits["bark_key"].echoMode(), QLineEdit.EchoMode.Password)
            self.assertEqual(page._spin_boxes["startup_process_grace_minutes"].value(), 10)
            self.assertEqual(page._time_pickers["daily_report_time"].time(), "23:50")
            self.assertNotIn("schedule_day_start_time", page._time_pickers)
            self.assertEqual(page.memory_available.unit.currentText(), "GB")
            self.assertEqual(page.memory_available.megabytes(), 1536)
            page.memory_available.unit.setCurrentText("MB")
            self.assertEqual(page.memory_available.value.value(), 1536)
            page.memory_available.unit.setCurrentText("GB")
            self.assertEqual(page.memory_available.megabytes(), 1536)
            self.assertEqual([picker.time() for _row, picker in page._news_time_rows], ["00:05", "12:05"])
            self.assertEqual(
                next(label.text() for label in page.findChildren(QLabel) if "更改会自动保存" in label.text()),
                "更改会自动保存。后台会在下次检查时使用新设置。",
            )
            visible_copy = "\n".join(
                [widget.text() for widget in page.findChildren(QLabel)]
                + [widget.text() for widget in page.findChildren(QPushButton)]
                + section_names
            )
            for forbidden in (
                "config.json", "全部配置", "代理健康检查", "监督预期", "下一轮读取", "MAA 实例",
                "提交测试", "演习信号", "真实进程检测器", "报警链路",
            ):
                self.assertNotIn(forbidden, visible_copy)
            self.assertIn("测试以上功能是否正常运行并发送通知。", visible_copy)
            self.assertIn("测试以上功能", visible_copy)
            self.assertIn("代理连接异常时提醒我", visible_copy)
            self.assertNotIn("网络检查失败", visible_copy)
            self.assertTrue(any(label.text() == "版本 2.0.0" for label in page.findChildren(QLabel)))
            self.assertIn("Taylor Yu（@darkbrommd）", visible_copy)
            self.assertIn("MAA Agent 是独立的 MAA 配套工具", visible_copy)
            self.assertNotIn("正在试用的新界面", visible_copy)
            self.assertTrue(all(picker.hour.width() == TIME_COMBO_WIDTH for picker in page._time_pickers.values()))
            self.assertTrue(all(picker.minute.width() == TIME_COMBO_WIDTH for picker in page._time_pickers.values()))
            first_news_row = page._news_time_rows[0][0]
            page._remove_news_time(first_news_row)
            page._add_news_time("06:30")
            collected = page._collect()
            self.assertEqual(collected["launch_paths"]["MAA1"], "D:/custom/MAA.exe")
            self.assertEqual(collected["schedule_day_start_time"], "04:00")
            self.assertEqual(collected["memory_critical_available_mb"], 1536)
            self.assertEqual(collected["news_check_times"], ["12:05", "06:30"])
            self.assertIsInstance(collected["startup_process_grace_minutes"], int)
            self.assertEqual(collected["maa_gui_config_paths"]["MAA1"], "D:/custom/gui.json")
            self.assertEqual(collected["maa_log_paths"], ["D:/custom/asst.log"])
            page.instance_count.setCurrentIndex(1)
            self.assertFalse(page.instance_cards["MAA2"].isHidden())
            self.assertFalse(page.preview_buttons["MAA2 未运行"].isHidden())
            page._show_preview("内存不足")
            self.assertEqual(DIAGNOSTIC_CASES[page._selected_preview], ("memory", ""))
            memory_sample = SAMPLES_BY_LABEL["内存不足"]
            self.assertEqual(page.preview_text.toPlainText(), f"{memory_sample.title}\n\n{memory_sample.body}")
            with patch("gui.pages.settings.page.QMessageBox.question", return_value=QMessageBox.StandardButton.Yes), \
                    patch("gui.pages.settings.page.diagnostic_commands.enqueue", return_value="test-id") as enqueue:
                page._enqueue_real_test()
            enqueue.assert_called_once_with(base_dir, "memory", "")
            self.assertEqual(page.diagnostic_status.text(), "正在测试“内存不足”…")
            (base_dir / "state" / "diagnostic_last_result.json").write_text(
                json.dumps({
                    "id": "test-id",
                    "kind": "memory",
                    "ok": True,
                    "message": "已把演习信号送入真实进程检测器并执行报警链路。",
                }),
                encoding="utf-8",
            )
            page._poll_diagnostic_result()
            self.assertEqual(page.diagnostic_status.text(), "“内存不足”已测试，请检查手机是否收到通知。")
            self.assertNotIn("报警链路", page.diagnostic_status.text())
            page._diagnostic_timer.stop()
            window._allow_close = True
            window.process_timer.stop()
            window.process_service.wait()
            window.close()
            process_events(80)

    def test_tray_hide_pauses_all_ui_refresh_and_restore_resumes_current_page(self):
        with tempfile.TemporaryDirectory() as temporary:
            base_dir = Path(temporary)
            (base_dir / "config").mkdir(parents=True)
            (base_dir / "state").mkdir()
            (base_dir / "metadata").mkdir()
            (base_dir / "metadata" / "VERSION").write_text("2.0.0", encoding="utf-8")
            (base_dir / "config" / "config.json").write_text(
                json.dumps({"maa_instance_dirs": {}, "maa_schedule": {}}), encoding="utf-8"
            )
            window = MainWindow(base_dir)
            tray = _FakeTray()
            window.set_tray_controller(tray)
            self.assertTrue(window.process_timer.isActive())
            window.hide_to_tray()
            self.assertFalse(window.process_timer.isActive())
            self.assertTrue(all(not item.timer.isActive() for item in window.refresh_manager._registrations))
            window.show_from_tray()
            self.assertTrue(window.process_timer.isActive())
            active = [item for item in window.refresh_manager._registrations if item.timer.isActive()]
            self.assertTrue(active)
            self.assertTrue(all(item.page == window._current_page for item in active))
            window._allow_close = True
            window.process_timer.stop()
            window.process_service.wait()
            window.close()

    def test_failed_schedule_state_has_priority_and_next_is_unique(self):
        now = datetime(2026, 11, 24, 12, 0)
        failed_time = now - timedelta(hours=1)
        next_time = now + timedelta(hours=1)
        later_time = now + timedelta(hours=3)
        rows = [
            {"label": "MAA1", "datetime": failed_time, "config": "A", "skipped": False},
            {"label": "MAA1", "datetime": next_time, "config": "B", "skipped": False},
            {"label": "MAA1", "datetime": later_time, "config": "C", "skipped": False},
        ]
        records = {
            occurrence_key("MAA1", failed_time): {
                "status": "failed",
                "error": {"title": "任务失败"},
            }
        }
        decorated = decorate_schedule_rows(rows, records, {}, set(), now)
        self.assertEqual(decorated[0]["state"], "failed")
        self.assertEqual(decorated[0]["status_detail"], "任务失败")
        self.assertEqual([row["state"] for row in decorated].count("next"), 1)
        self.assertEqual(decorated[1]["state"], "next")

    def test_due_schedule_waits_for_start_evidence_during_grace(self):
        now = datetime(2026, 11, 26, 4, 5)
        due = {"label": "MAA1", "datetime": now - timedelta(minutes=5), "config": "A", "skipped": False}
        decorated = decorate_schedule_rows([due], {}, {}, set(), now, grace_minutes=15)
        self.assertEqual(decorated[0]["state"], "running")
        self.assertEqual(decorated[0]["status_title"], "等待启动确认")
        expired = decorate_schedule_rows([due], {}, {}, set(), now + timedelta(minutes=16), grace_minutes=15)
        self.assertEqual(expired[0]["state"], "off")

    def test_schedule_run_records_accepts_current_and_legacy_shapes(self):
        current = {"runs": {"MAA1|2026-11-25 08:00": {"status": "failed"}}, "version": 2}
        self.assertEqual(schedule_run_records(current), current["runs"])
        legacy = {"MAA1|2026-11-25 08:00": {"status": "completed"}}
        self.assertIs(schedule_run_records(legacy), legacy)

    def test_delegate_uses_one_shared_layout_for_error_hit_area(self):
        rect = QRect(0, 0, 920, 112)
        layout = compute_card_layout(rect, {"state": "failed", "override": {"id": "one"}})
        self.assertFalse(layout.error_button.isEmpty())
        self.assertFalse(layout.move_button.isEmpty())
        self.assertFalse(layout.clear_button.isEmpty())
        self.assertTrue(layout.card.contains(layout.error_button.center()))
        self.assertTrue(layout.card.contains(layout.toggle.center()))
        self.assertTrue(layout.card.contains(layout.state_badge.center()))
        self.assertGreaterEqual(layout.error_button.left(), layout.status.right())
        self.assertFalse(layout.error_button.intersects(layout.move_button))
        self.assertFalse(layout.move_button.intersects(layout.clear_button))
        for scaled_width in (920, 1150, 1380, 1610):
            scaled = compute_card_layout(QRect(0, 0, scaled_width, 140), {"state": "failed", "override": {"id": "one"}})
            self.assertTrue(scaled.card.contains(scaled.error_button.center()))
            self.assertTrue(scaled.card.contains(scaled.move_button.center()))
            self.assertTrue(scaled.card.contains(scaled.clear_button.center()))
            self.assertGreater(scaled.title.width(), 0)

    def test_day_navigation_strip_uses_one_shared_layout(self):
        rect = QRect(0, 0, 1200, 56)
        strip = compute_day_navigation_layout(rect)
        self.assertEqual(strip, QRectF(8, 6, 1184, 44))
        self.assertTrue(strip.contains(strip.center()))

    def test_timeline_cards_align_and_stop_growing_on_ultrawide_views(self):
        normal = compute_card_layout(QRect(0, 0, 1200, 122), {"state": "future"})
        wide = compute_card_layout(QRect(0, 0, 2500, 122), {"state": "future"})
        self.assertAlmostEqual(normal.toggle.center().y(), normal.time.center().y(), delta=4)
        self.assertAlmostEqual(normal.time.center().y(), normal.card.center().y(), delta=1)
        self.assertLess(wide.card.width(), 1800)
        self.assertGreater(wide.card.width(), normal.card.width())
        resource_card = responsive_card_rect(QRect(0, 0, 2500, 82))
        self.assertLess(resource_card.width(), 1800)

    def test_schedule_day_headers_add_space_without_shifting_card_hit_areas(self):
        plain = compute_card_layout(QRect(0, 0, 1200, 122), {"state": "future"})
        headed = compute_card_layout(QRect(0, 0, 1200, 153), {"state": "future", "show_date_header": True})
        self.assertGreater(headed.card.top(), plain.card.top() + 25)
        self.assertTrue(headed.card.contains(headed.toggle.center()))
        self.assertTrue(headed.card.contains(headed.move_button.center()))

    def test_timeline_toggle_animates_immediately_and_can_reverse(self):
        delegate = TimelineDelegate("dark")
        when = datetime(2026, 11, 25, 8, 0)
        item = {"label": "MAA1", "datetime": when, "original_datetime": when, "skipped": False}
        self.assertEqual(delegate.toggle_progress(item), 1.0)
        delegate.animate_toggle(item, False)
        self.assertTrue(wait_until(lambda: delegate.toggle_progress(item) < 0.99))
        self.assertTrue(wait_until(lambda: abs(delegate.toggle_progress(item)) < 0.02))
        delegate.animate_toggle(item, True)
        self.assertTrue(wait_until(lambda: delegate.toggle_progress(item) > 0.98))

    def test_schedule_model_replaces_rows_atomically(self):
        model = ScheduleModel()
        model.set_rows(({"label": "MAA1", "datetime": datetime.now()},))
        self.assertEqual(model.rowCount(), 1)
        self.assertEqual(model.item(0)["label"], "MAA1")
        model.set_rows(())
        self.assertEqual(model.rowCount(), 0)

    def test_schedule_model_extends_edges_without_reset(self):
        model = ScheduleModel()
        base = datetime(2026, 11, 24, 8, 0)

        def row(offset: int) -> dict:
            when = base + timedelta(hours=offset)
            return {"label": "MAA1", "datetime": when, "original_datetime": when, "state": "future"}

        model.set_rows((row(0), row(1)))
        resets = []
        inserts = []
        model.modelReset.connect(lambda: resets.append(True))
        model.rowsInserted.connect(lambda _parent, first, last: inserts.append((first, last)))
        self.assertEqual(model.append_rows((row(2),)), "append")
        self.assertEqual(model.prepend_rows((row(-1),)), "prepend")
        self.assertEqual(model.append_rows((row(2),)), "noop")
        self.assertEqual(resets, [])
        self.assertEqual(inserts, [(2, 2), (0, 0)])
        self.assertEqual(model.rowCount(), 4)
        self.assertEqual(model.item(0)["datetime"], base - timedelta(hours=1))
        duplicate_a = {**row(3), "timer_id": 1, "config": "A"}
        duplicate_b = {**row(3), "timer_id": 2, "config": "B"}
        self.assertNotEqual(schedule_row_key(duplicate_a), schedule_row_key(duplicate_b))

    def test_schedule_day_bounds_accept_four_and_normalize_twenty_four(self):
        selected = date(2026, 11, 27)
        start, end = schedule_day_bounds(selected, {"schedule_day_start_time": "04:30"})
        self.assertEqual(start, datetime(2026, 11, 27, 4, 30))
        self.assertEqual(end, datetime(2026, 11, 28, 4, 29, 59, 999999))
        midnight, _end = schedule_day_bounds(selected, {"schedule_day_start_time": "24:00"})
        self.assertEqual(midnight, datetime(2026, 11, 27, 0, 0))
        self.assertEqual(schedule_current_day(datetime(2026, 11, 27, 3, 59), {}), date(2026, 11, 26))
        self.assertEqual(schedule_current_day(datetime(2026, 11, 27, 4, 0), {}), date(2026, 11, 27))

    def test_schedule_run_day_has_only_one_heading_across_midnight(self):
        selected = date(2026, 11, 29)
        rows = (
            {"label": "MAA1", "datetime": datetime(2026, 11, 29, 22, 0), "show_date_header": True},
            {"label": "MAA2", "datetime": datetime(2026, 11, 30, 0, 0), "show_date_header": True},
        )
        marked = mark_schedule_run_day(rows, selected)
        self.assertTrue(marked[0]["show_date_header"])
        self.assertEqual(marked[0]["header_day"], selected)
        self.assertFalse(marked[1]["show_date_header"])
        self.assertNotIn("header_day", marked[1])

    def test_schedule_page_switches_exactly_one_day(self):
        with tempfile.TemporaryDirectory() as temporary:
            base_dir = Path(temporary)
            (base_dir / "config").mkdir(parents=True)
            (base_dir / "state").mkdir()
            (base_dir / "config" / "config.json").write_text(
                json.dumps({"maa_schedule": {}, "maa_instance_dirs": {}}), encoding="utf-8"
            )
            page = SchedulePage(base_dir, {})
            QThreadPool.globalInstance().waitForDone(3000)
            process_events(80)
            self.assertEqual(page.model.item(0)["direction"], -1)
            self.assertEqual(page.model.item(page.model.rowCount() - 1)["direction"], 1)
            self.assertEqual(page.list_view.currentIndex().row(), 1)
            original = page.selected_day
            selected = original + timedelta(days=1)
            page._change_day_from_list(1)
            context = page._request_contexts[page._active_request_id]
            self.assertEqual(context["mode"], "reset")
            self.assertEqual(context["selected_day"], selected)
            self.assertEqual(page.selected_day - original, timedelta(days=1))
            QThreadPool.globalInstance().waitForDone(3000)
            process_events(80)
            page.close()

    def test_schedule_page_saves_day_start_without_opening_settings(self):
        with tempfile.TemporaryDirectory() as temporary:
            base_dir = Path(temporary)
            (base_dir / "config").mkdir(parents=True)
            (base_dir / "state").mkdir()
            path = base_dir / "config" / "config.json"
            path.write_text(
                json.dumps({"maa_schedule": {}, "maa_instance_dirs": {}, "schedule_day_start_time": "04:00"}),
                encoding="utf-8",
            )
            page = SchedulePage(base_dir, {})
            QThreadPool.globalInstance().waitForDone(3000)
            process_events(100)
            self.assertEqual(page.day_start_picker.time(), "04:00")
            page.day_start_picker.hour.setCurrentIndex(24)
            page.day_start_picker.minute.setCurrentIndex(15)
            page._save_day_start()
            self.assertTrue(page.day_start_service.wait(3000))
            process_events(100)
            self.assertTrue(page.day_start_service.wait(3000))
            process_events(100)
            saved = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(saved["schedule_day_start_time"], "00:15")
            self.assertTrue(path.with_suffix(".json.bak").exists())
            self.assertEqual(page.day_start_apply.text(), "应用")
            QThreadPool.globalInstance().waitForDone(3000)
            page.close()

    def test_schedule_mouse_wheel_uses_short_fixed_step(self):
        with tempfile.TemporaryDirectory() as temporary:
            base_dir = Path(temporary)
            (base_dir / "config").mkdir(parents=True)
            (base_dir / "state").mkdir()
            (base_dir / "config" / "config.json").write_text(
                json.dumps({"maa_schedule": {}, "maa_instance_dirs": {}}), encoding="utf-8"
            )
            page = SchedulePage(base_dir, {})
            QThreadPool.globalInstance().waitForDone(3000)
            process_events(80)
            base = datetime(2026, 11, 24)
            rows = tuple({
                "label": "MAA1",
                "datetime": base + timedelta(hours=index),
                "original_datetime": base + timedelta(hours=index),
                "config": "任务",
                "state": "future",
                "status_title": "等待运行",
                "status_detail": "到点后会提醒",
                "skipped": False,
                "override": None,
            } for index in range(24))
            page.model.set_rows(rows)
            page.resize(900, 420)
            page.show()
            process_events(100)
            page._loading = False
            bar = page.list_view.verticalScrollBar()
            bar.setValue(bar.maximum() // 2)
            before = bar.value()
            event = QWheelEvent(
                QPointF(20, 20), QPointF(20, 20), QPoint(), QPoint(0, -120),
                Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
                Qt.ScrollPhase.NoScrollPhase, False,
            )
            QApplication.sendEvent(page.list_view.viewport(), event)
            self.assertEqual(bar.value() - before, page._wheel_step_px)
            page.close()

    def test_loading_keeps_existing_list_scrollable_without_replaying_wheel_tail(self):
        with tempfile.TemporaryDirectory() as temporary:
            base_dir = Path(temporary)
            (base_dir / "config").mkdir(parents=True)
            (base_dir / "state").mkdir()
            (base_dir / "config" / "config.json").write_text(
                json.dumps({"maa_schedule": {}, "maa_instance_dirs": {}}), encoding="utf-8"
            )
            page = SchedulePage(base_dir, {})
            QThreadPool.globalInstance().waitForDone(3000)
            process_events(100)
            base = datetime(2026, 11, 24)
            rows = tuple({
                "label": "MAA1",
                "datetime": base + timedelta(hours=index),
                "original_datetime": base + timedelta(hours=index),
                "config": "任务",
                "state": "future",
                "status_title": "等待运行",
                "status_detail": "到点后会提醒",
                "skipped": False,
                "override": None,
            } for index in range(24))
            page.model.set_rows(rows)
            page.resize(900, 420)
            page.show()
            process_events(100)
            bar = page.list_view.verticalScrollBar()
            bar.setValue(bar.maximum())
            page._loading = False
            before = bar.value()
            for _ in range(3):
                event = QWheelEvent(
                    QPointF(20, 20),
                    QPointF(20, 20),
                    QPoint(),
                    QPoint(0, -120),
                    Qt.MouseButton.NoButton,
                    Qt.KeyboardModifier.NoModifier,
                    Qt.ScrollPhase.NoScrollPhase,
                    False,
                )
                QApplication.sendEvent(page.list_view.viewport(), event)
            self.assertEqual(bar.value(), before)
            reverse = QWheelEvent(
                QPointF(20, 20), QPointF(20, 20), QPoint(), QPoint(0, 120),
                Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
                Qt.ScrollPhase.NoScrollPhase, False,
            )
            page._loading = True
            QApplication.sendEvent(page.list_view.viewport(), reverse)
            self.assertEqual(before - bar.value(), page._wheel_step_px)
            after_reverse = bar.value()
            page.model.append_rows(({**rows[-1], "datetime": base + timedelta(hours=24), "original_datetime": base + timedelta(hours=24)},))
            process_events(80)
            self.assertEqual(bar.value(), after_reverse)
            page.close()

    def test_schedule_card_toggle_worker_only_changes_supervision_override(self):
        with tempfile.TemporaryDirectory() as temporary:
            base_dir = Path(temporary)
            (base_dir / "config").mkdir(parents=True)
            (base_dir / "state").mkdir()
            (base_dir / "config" / "config.json").write_text(
                json.dumps({"schedule_override_file": "state/schedule_overrides.json"}), encoding="utf-8"
            )
            when = datetime(2026, 11, 25, 8, 0)
            item = {"label": "MAA1", "datetime": when, "original_datetime": when}
            _OverrideWorker(base_dir, item, "skip", None).run()
            override_path = base_dir / "state" / "schedule_overrides.json"
            saved = json.loads(override_path.read_text(encoding="utf-8"))
            self.assertEqual(saved["overrides"][0]["action"], "skip")
            stale_override = saved["overrides"][0]
            _OverrideWorker(base_dir, item, "move", when + timedelta(hours=1)).run()
            replaced = json.loads(override_path.read_text(encoding="utf-8"))["overrides"][0]
            self.assertNotEqual(replaced["id"], stale_override["id"])
            _OverrideWorker(base_dir, {**item, "override": stale_override}, "clear", None).run()
            cleared = json.loads(override_path.read_text(encoding="utf-8"))
            self.assertEqual(cleared["overrides"], [])
            messages = []
            missing = _OverrideWorker(base_dir, {**item, "override": stale_override}, "clear", None)
            missing.signals.done.connect(messages.append)
            missing.run()
            self.assertIn("已经不存在", messages[0])

    def test_refresh_manager_runs_only_visible_active_page(self):
        manager = RefreshManager()
        calls = []
        timer = manager.register("schedule", 100, lambda: calls.append("schedule"))
        manager.set_active_page("schedule")
        self.assertTrue(timer.isActive())
        manager.set_window_visible(False)
        self.assertFalse(timer.isActive())
        manager.trigger_active()
        self.assertEqual(calls, [])
        manager.set_window_visible(True)
        manager.trigger_active()
        self.assertEqual(calls, ["schedule"])

    def test_launch_uses_selected_executable_and_rechecks_live_processes(self):
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            target = base / "custom folder" / "MAA.exe"
            target.parent.mkdir()
            target.touch()
            cfg = {"maa_instance_dirs": {"MAA1": str(base / "one"), "MAA2": str(base / "two")},
                   "launch_paths": {"MAA2": str(target)}}
            (base / "config.json").write_text(json.dumps(cfg))
            other = SimpleNamespace(info={"name": "MAA.exe", "exe": str(base / "one" / "MAA.exe")})
            with patch("gui.services.process_service.psutil.process_iter", return_value=[other]), \
                    patch("gui.services.process_service.subprocess.Popen") as start:
                launch_instance(base, "MAA2")
                start.assert_called_once_with([str(target)], cwd=str(target.parent))
                other.info["exe"] = str(target)
                launch_instance(base, "MAA2")
                self.assertEqual(start.call_count, 1)
                with self.assertRaises(ValueError):
                    launch_instance(base, "MAA1")
                with self.assertRaises(ValueError):
                    launch_instance(base, "MAA3")
                cfg["launch_paths"]["MAA1"] = str(target)
                (base / "config.json").write_text(json.dumps(cfg))
                with self.assertRaisesRegex(ValueError, "各自"):
                    launch_instance(base, "MAA2")
                self.assertEqual(start.call_count, 1)

    def test_dashboard_launch_button_follows_snapshot_and_blocks_double_clicks(self):
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            cfg = {"maa_instance_dirs": {"MAA1": str(base)}, "maa_instance_aliases": {"MAA1": "主号"}}
            (base / "config.json").write_text(json.dumps(cfg))
            target = base / "MAA.exe"
            target.touch()
            page = DashboardPage(base, {})
            stopped = _build_snapshot(cfg, [])
            with patch("gui.services.process_service.present", return_value=True):
                page.update_process_snapshot(_build_snapshot(cfg, [], base))
                self.assertEqual(page.guard_pill.text(), "守护中")
                self.assertIn("意外退出", page.guard_pill.toolTip())
                self.assertFalse(page.guard_pill.isEnabled())
                self.assertEqual(page.guard_pill.property("status"), "running")
            page.update_process_snapshot(stopped)
            self.assertEqual(page.guard_pill.property("status"), "stopped")
            self.assertEqual(page.agent_pill.property("status"), "stopped")
            rows = [dict(name="MAA-Agent.exe", pid=123, memory=0, exe="MAA-Agent.exe",
                         cmdline=("--maa-agent-background",))]
            page.update_process_snapshot(_build_snapshot(cfg, rows))
            self.assertEqual(page.guard_pill.property("status"), "warning")
            self.assertEqual(page.agent_pill.property("status"), "running")
            with patch("gui.pages.dashboard.request_start", return_value="") as start_guard:
                page.guard_pill.click()
                page.guard_pill.click()
                start_guard.assert_called_once_with(base)
            page.update_process_snapshot(_build_snapshot(dict(cfg, enable_watchdog=False), rows))
            with patch("gui.pages.dashboard.request_start") as start_guard:
                page.guard_pill.click()
                start_guard.assert_not_called()
            button = page._maa_pills["MAA1"]
            self.assertIn("主号（MAA1） · 未运行（点击打开）", button.text())
            with patch("gui.services.process_service.psutil.process_iter", return_value=[]), \
                    patch("gui.services.process_service.subprocess.Popen") as start:
                button.click()
                button.click()
                QThreadPool.globalInstance().waitForDone(3000)
                process_events()
                page._sync_maa_pills(stopped)
                self.assertFalse(button.isEnabled())
                start.assert_called_once_with([str(target)], cwd=str(base))
                page._launch_deadlines["MAA1"] = 0
                page._sync_maa_pills(stopped)
                self.assertTrue(button.isEnabled())
                page._sync_maa_pills(_build_snapshot(cfg, [
                    {"pid": 1, "exe": str(target), "name": "MAA.exe", "cmdline": (), "memory": 0}
                ]))
                self.assertIn("运行中", button.text())
                button.click()
                self.assertEqual(start.call_count, 1)
                page._sync_maa_pills(stopped)
                self.assertTrue(button.isEnabled())
                page._sync_maa_pills(_build_snapshot({}, []))
                self.assertEqual(set(page._maa_pills), {""})
            page.close()

    def test_process_snapshot_maps_configured_instances_from_one_snapshot(self):
        cfg = {
            "maa_instance_dirs": {"MAA1": "D:/MAA/one"},
            "maa_instance_aliases": {"MAA1": "方舟主号"},
            "mumu_process_names": ["MuMuPlayer.exe"],
        }
        rows = [
            {"pid": 11, "name": "MAA.exe", "exe": "D:/MAA/one/MAA.exe", "memory": 100, "cmdline": ()},
            {"pid": 12, "name": "MuMuPlayer.exe", "exe": "D:/MuMu/MuMuPlayer.exe", "memory": 2048, "cmdline": ()},
            {"pid": 13, "name": "MAA-Agent.exe", "exe": "D:/Agent/MAA-Agent.exe", "memory": 1024, "cmdline": ("MAA-Agent.exe", "--maa-agent-background")},
        ]
        snapshot = _build_snapshot(cfg, rows)
        self.assertTrue(snapshot.agent_running)
        self.assertEqual(snapshot.agent_pid, 13)
        self.assertEqual(snapshot.maa_instances[0].pids, (11,))
        self.assertEqual(snapshot.maa_instances[0].display_name, "方舟主号（MAA1）")
        self.assertEqual(snapshot.mumu_count, 1)
        self.assertEqual([item.pid for item in snapshot.top_processes], [12, 13, 11])
        self.assertGreaterEqual(snapshot.disk_total_gb, 0)

    def test_process_snapshot_groups_apps_but_keeps_maa_instances_separate(self):
        cfg = {
            "maa_instance_dirs": {"MAA1": "D:/MAA/one", "MAA2": "D:/MAA/two"},
            "maa_instance_aliases": {"MAA1": "主号", "MAA2": "副号"},
        }
        rows = [
            {"pid": index, "name": "ChatGPT.exe", "exe": "C:/ChatGPT/ChatGPT.exe", "memory": 500 * 1048576, "cmdline": ()}
            for index in (1, 2, 3)
        ] + [
            {"pid": 11, "name": "MAA.exe", "exe": "D:/MAA/one/MAA.exe", "memory": 900 * 1048576, "cmdline": ()},
            {"pid": 12, "name": "MAA.exe", "exe": "D:/MAA/two/MAA.exe", "memory": 800 * 1048576, "cmdline": ()},
        ]
        snapshot = _build_snapshot(cfg, rows)
        self.assertEqual(snapshot.top_processes[0].name, "ChatGPT.exe")
        self.assertEqual(snapshot.top_processes[0].process_count, 3)
        self.assertEqual(snapshot.top_processes[0].memory_mb, 1500)
        self.assertEqual({item.name for item in snapshot.top_processes[1:]}, {"主号（MAA1）", "副号（MAA2）"})

    def test_process_snapshot_splits_svchost_by_service_instead_of_one_app(self):
        rows = [
            {"pid": 1, "name": "svchost.exe", "exe": "C:/Windows/System32/svchost.exe", "memory": 900 * 1048576, "cmdline": ("svchost.exe", "-k", "LocalService", "-s", "WpnUserService_123")},
            {"pid": 2, "name": "svchost.exe", "exe": "C:/Windows/System32/svchost.exe", "memory": 800 * 1048576, "cmdline": ("svchost.exe", "-k", "netsvcs", "-s", "BITS")},
            {"pid": 3, "name": "svchost.exe", "exe": "C:/Windows/System32/svchost.exe", "memory": 700 * 1048576, "cmdline": ("svchost.exe", "-k", "unknown")},
            {"pid": 4, "name": "ChatGPT.exe", "exe": "C:/ChatGPT/ChatGPT.exe", "memory": 750 * 1048576, "cmdline": ()},
        ]
        snapshot = _build_snapshot({}, rows)
        names = [item.name for item in snapshot.top_processes]
        self.assertEqual(names, ["Windows 服务：WpnUserService_123", "Windows 服务：BITS", "ChatGPT.exe"])
        self.assertNotIn("svchost.exe", names)
        self.assertTrue(all(item.process_count == 1 for item in snapshot.top_processes))

    def test_agent_control_refuses_duplicate_for_same_installation(self):
        with tempfile.TemporaryDirectory() as temporary, \
                patch.object(agent_control_service, "validated_agent_for_dir", return_value={"pid": 321}), \
                patch.object(agent_control_service.subprocess, "Popen") as launch:
            ok, message = agent_control_service.start_agent_process(Path(temporary))
        self.assertFalse(ok)
        self.assertEqual(message, "Agent 已经在运行。")
        launch.assert_not_called()

    def test_agent_autostart_accepts_an_existing_background_process(self):
        with (
            tempfile.TemporaryDirectory() as temporary,
            patch.object(agent_control_service, "validated_agent_for_dir", return_value={"pid": 321}),
            patch.object(agent_control_service, "request_stop") as stop,
            patch.object(agent_control_service.subprocess, "Popen") as launch,
        ):
            service = agent_control_service.AgentControlService(Path(temporary))
            results = []
            service.finished.connect(lambda ok, message: results.append((ok, message)))
            self.assertTrue(service.run("start_if_needed"))
            self.assertTrue(QThreadPool.globalInstance().waitForDone(5000))
            process_events()
        self.assertEqual(results, [(True, "Agent 已经在运行。")])
        stop.assert_not_called()
        launch.assert_not_called()

    def test_agent_autostart_uses_the_packaged_background_entry(self):
        with (
            tempfile.TemporaryDirectory() as temporary,
            patch.object(agent_control_service, "validated_agent_for_dir", return_value=None),
            patch.object(agent_control_service, "find_running_agents", return_value=[]),
            patch.object(agent_control_service, "request_stop") as stop,
            patch.object(agent_control_service.subprocess, "Popen") as launch,
        ):
            base_dir = Path(temporary)
            executable = base_dir / "MAA-Agent.exe"
            executable.touch()
            service = agent_control_service.AgentControlService(base_dir)
            self.assertTrue(service.run("start_if_needed"))
            self.assertTrue(QThreadPool.globalInstance().waitForDone(5000))
            process_events()
        stop.assert_not_called()
        launch.assert_called_once()
        self.assertEqual(launch.call_args.args[0], [str(executable.resolve()), "--maa-agent-background"])
        self.assertEqual(launch.call_args.kwargs["env"]["PYINSTALLER_RESET_ENVIRONMENT"], "1")

    def test_agent_restart_starts_only_after_normal_stop(self):
        with tempfile.TemporaryDirectory() as temporary, \
                patch.object(agent_control_service, "request_stop", return_value=SimpleNamespace(status="stopped", message="已停止")), \
                patch.object(agent_control_service, "start_agent_process", return_value=(True, "启动请求已发送。")) as start:
            worker = agent_control_service._AgentActionWorker(Path(temporary), "restart")
            results = []
            worker.signals.done.connect(lambda ok, message: results.append((ok, message)))
            worker.run()
        self.assertEqual(results, [(True, "启动请求已发送。")])
        start.assert_called_once()

    def test_log_tail_reads_only_appended_bytes_and_resets_after_truncate(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "agent.log"
            path.write_text("first\nsecond\n", encoding="utf-8")
            initial = read_log_chunk(path)
            self.assertTrue(initial.reset)
            self.assertEqual(initial.text.splitlines(), ["first", "second"])
            with path.open("a", encoding="utf-8") as handle:
                handle.write("third\n")
            appended = read_log_chunk(
                path,
                offset=initial.offset,
                identity=initial.identity,
                anchor=initial.anchor,
                initialized=True,
            )
            self.assertFalse(appended.reset)
            self.assertEqual(appended.text.splitlines(), ["third"])
            replacement_text = "replacement after a fast truncate is longer than the previous file\n"
            path.write_text(replacement_text, encoding="utf-8")
            replaced = read_log_chunk(
                path,
                offset=appended.offset,
                identity=appended.identity,
                anchor=appended.anchor,
                initialized=True,
            )
            self.assertTrue(replaced.reset)
            self.assertEqual(replaced.text.splitlines(), [replacement_text.strip()])
            path.write_text("new\n", encoding="utf-8")
            truncated = read_log_chunk(
                path,
                offset=replaced.offset,
                identity=replaced.identity,
                anchor=replaced.anchor,
                initialized=True,
            )
            self.assertTrue(truncated.reset)
            self.assertEqual(truncated.text.splitlines(), ["new"])
            path.unlink()
            missing = read_log_chunk(
                path,
                offset=truncated.offset,
                identity=truncated.identity,
                anchor=truncated.anchor,
                initialized=True,
            )
            self.assertTrue(missing.reset)
            self.assertFalse(missing.exists)
        self.assertTrue(line_matches("ERROR task failed", "错误与警告"))
        self.assertFalse(line_matches("INFO normal", "错误与警告"))
        self.assertTrue(line_matches("INFO 已恢复", "事故与恢复", "恢复"))

    def test_news_model_and_page_keep_selected_cid_when_rows_refresh(self):
        model = NewsModel()
        model.set_rows((
            {"cid": "one", "title": "第一条公告", "display_time": "11月28日"},
            {"cid": "two", "title": "第二条公告", "display_time": "11月29日"},
        ))
        self.assertEqual(model.row_for_cid("two"), 1)
        self.assertEqual(model.data(model.index(0, 0)), "第一条公告\n11月28日")
        with tempfile.TemporaryDirectory() as temporary:
            base_dir = Path(temporary)
            (base_dir / "config").mkdir()
            (base_dir / "state").mkdir()
            (base_dir / "config" / "config.json").write_text("{}", encoding="utf-8")
            page = NewsPage(base_dir, {"selected_cid": "two"})
            first = NewsSnapshot(
                ({"cid": "one", "title": "A"}, {"cid": "two", "title": "B"}),
                "now",
                "local",
                total=2,
            )
            page._apply_snapshot(first)
            page.list.setCurrentIndex(page.model.index(1, 0))
            second = NewsSnapshot(
                ({"cid": "new", "title": "N"}, {"cid": "two", "title": "B2"}),
                "later",
                "local",
                total=2,
            )
            page._apply_snapshot(second)
            self.assertEqual(page.model.item(page.list.currentIndex().row())["cid"], "two")
            QThreadPool.globalInstance().waitForDone(3000)
            process_events(80)
            page.close()

    def test_dashboard_clear_only_changes_display_cutoff(self):
        with tempfile.TemporaryDirectory() as temporary:
            base_dir = Path(temporary)
            (base_dir / "logs").mkdir()
            path = base_dir / "logs" / "agent.log"
            original = "2026-11-25 12:00:00 INFO keep me\n"
            path.write_text(original, encoding="utf-8")
            state = {}
            page = DashboardPage(base_dir, state)
            page._log_lines = original.splitlines()
            page._render_logs()
            page._clear_home_log()
            self.assertIn("log_cutoff", state)
            self.assertEqual(path.read_text(encoding="utf-8"), original)
            self.assertEqual(page.log_view.toPlainText(), "")
            page.close()

    def test_dashboard_empty_event_message_distinguishes_natural_empty_from_cutoff(self):
        with tempfile.TemporaryDirectory() as temporary:
            state = {}
            page = DashboardPage(Path(temporary), state)
            page._log_lines = []
            page._render_logs()
            self.assertEqual(page.log_view.placeholderText(), "（最近没有事故、异常或恢复记录）")
            page._clear_home_log()
            self.assertIn("此前记录已从主页隐藏", page.log_view.placeholderText())
            page.close()

    def test_dashboard_schedule_uses_day_header_and_fixed_height_cards(self):
        with tempfile.TemporaryDirectory() as temporary:
            page = DashboardPage(Path(temporary), {})
            when = datetime(2026, 11, 26, 4, 0)
            rows = (
                {"label": "MAA1", "display_label": "主号（MAA1）", "datetime": when, "state": "running", "status_title": "正在进行", "status_detail": "当前：任务队列", "show_date_header": True},
                {"label": "MAA2", "display_label": "副号（MAA2）", "datetime": when + timedelta(hours=2), "state": "future", "status_title": "等待运行", "status_detail": "到点后会提醒", "show_date_header": False},
            )
            page.resize(1200, 700)
            page.show()
            page._apply_dashboard(DashboardSnapshot(rows, (), when.date()))
            process_events(50)
            page.resize(848, 650)
            page.main_splitter.setSizes([350, 490])
            process_events(100)
            self.assertEqual(page.schedule_list.count(), 3)
            self.assertEqual(page.schedule_list.item(0).sizeHint().height(), 34)
            self.assertEqual(page.schedule_list.item(1).sizeHint().height(), 88)
            self.assertFalse(any("到点后会提醒" in label.text() for label in page.findChildren(QLabel)))
            self.assertTrue(any(label.text() == "等待运行" for label in page.findChildren(QLabel)))
            card_widths = [
                page.schedule_list.itemWidget(page.schedule_list.item(index)).width()
                for index in range(page.schedule_list.count())
            ]
            self.assertTrue(all(width <= page.schedule_list.viewport().width() for width in card_widths))
            page.close()

    def test_dashboard_snapshot_keeps_recently_due_occurrence(self):
        now = datetime(2026, 11, 26, 4, 5)
        due_time = datetime(2026, 11, 26, 4, 0)
        due = {"label": "MAA1", "datetime": due_time, "original_datetime": due_time, "config": "A", "skipped": False}
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            (base / "config").mkdir()
            (base / "config" / "config.json").write_text("{}", encoding="utf-8")
            with patch("gui.services.dashboard_service.effective_occurrences", return_value=([due], {})) as occurrences, \
                    patch("gui.services.dashboard_service.resource_history.load_calendar_day", return_value=[]):
                snapshot = load_dashboard_snapshot(base, now)
        self.assertEqual(snapshot.schedule_rows[0]["status_title"], "等待启动确认")
        self.assertEqual(occurrences.call_args.args[2], now - timedelta(hours=2))

    def test_logs_page_uses_user_facing_names_without_changing_filenames(self):
        with tempfile.TemporaryDirectory() as temporary:
            page = LogsPage(Path(temporary), {"file": "decision.log"})
            self.assertEqual(page.file.currentText(), "决策日志（decision.log）")
            self.assertEqual(page._current_filename(), "decision.log")
            page.file.setCurrentIndex(page.file.findData("agent.log"))
            self.assertEqual(page.page_state["file"], "agent.log")
            QThreadPool.globalInstance().waitForDone(3000)
            page.close()

    def test_log_font_size_is_bounded_and_persisted_without_toolbar_button(self):
        with tempfile.TemporaryDirectory() as temporary:
            state = {"font_size": 15}
            page = LogsPage(Path(temporary), state)
            self.assertEqual(page.view.font_size, 15)
            page.view.set_font_size(40)
            self.assertEqual(page.view.font_size, 24)
            self.assertEqual(state["font_size"], 24)
            page.view.set_font_size(1)
            self.assertEqual(page.view.font_size, 9)
            page.close()

    def test_shared_toggle_and_structured_detail_dialogs_render_offscreen(self):
        toggle = ToggleSwitch(False)
        toggle.setChecked(True, animate=False)
        self.assertTrue(toggle.isChecked())
        when = datetime(2026, 11, 26, 4, 0)
        schedule = ScheduleErrorDialog({
            "label": "MAA1", "display_label": "主号（MAA1）", "datetime": when,
            "error": {"title": "任务执行失败", "summary": "连接超时", "task": "StartUp"},
        })
        self.assertEqual(schedule.windowTitle(), "任务执行失败")
        resource = ResourceDetailDialog({
            "epoch": when.timestamp(), "ram": 92, "memory_used_mb": 30000,
            "memory_available_mb": 2000, "memory_total_mb": 32000, "abnormal": True,
            "abnormal_reasons": ["内存达到阈值"], "top_apps": [{"name": "Game.exe", "mb": 4096, "count": 1}],
        })
        self.assertEqual(resource.windowTitle(), "内存占用详情")
        self.assertTrue(any(label.text() == "占用内存较多的程序" for label in resource.findChildren(QLabel)))
        schedule.close()
        resource.close()

    def test_news_body_html_preserves_sections_and_bullets(self):
        rendered = format_news_body_html("更新内容：\n◆ 第一项\n◆ 第二项\n补偿范围：所有玩家")
        self.assertIn("<h3>更新内容</h3>", rendered)
        self.assertIn("<ul>", rendered)
        self.assertIn("<li>第一项</li>", rendered)
        self.assertIn("<h3>补偿范围</h3>", rendered)
        self.assertEqual(format_update_time("2026-11-27T00:05:17"), "2026年11月27日 00:05")

    def test_dashboard_signature_changes_only_when_sources_change(self):
        with tempfile.TemporaryDirectory() as temporary:
            base_dir = Path(temporary)
            (base_dir / "config").mkdir()
            (base_dir / "state").mkdir()
            path = base_dir / "config" / "config.json"
            path.write_text("{}", encoding="utf-8")
            now = datetime(2026, 11, 25, 12, 34, 10)
            first = dashboard_source_signature(base_dir, now)
            self.assertEqual(first, dashboard_source_signature(base_dir, now + timedelta(seconds=20)))
            path.write_text('{"operational_day_start_hour": 5}', encoding="utf-8")
            self.assertNotEqual(first, dashboard_source_signature(base_dir, now))

    def test_whitelist_save_is_atomic_and_keeps_backup(self):
        with tempfile.TemporaryDirectory() as temporary:
            base_dir = Path(temporary)
            config_dir = base_dir / "config"
            config_dir.mkdir(parents=True)
            path = config_dir / "config.json"
            original = {"bark_key": "keep-me", "resource_whitelist": []}
            path.write_text(json.dumps(original), encoding="utf-8")
            rows = ({"name": "GTA 系列", "process_name": "", "process_regex": ".*GTAV.*", "path": "", "enabled": True},)
            results = []
            worker = _WhitelistSaveWorker(base_dir, rows)
            worker.signals.done.connect(lambda ok, message: results.append((ok, message)))
            worker.run()
            saved = json.loads(path.read_text(encoding="utf-8"))
            backup = json.loads(path.with_suffix(".json.bak").read_text(encoding="utf-8"))
            self.assertEqual(results[0][0], True)
            self.assertEqual(saved["bark_key"], "keep-me")
            self.assertEqual(saved["resource_whitelist"][0]["process_regex"], ".*GTAV.*")
            self.assertEqual(backup, original)

    def test_resource_chart_renders_offscreen(self):
        chart = ResourceChart("dark")
        chart.resize(900, 360)
        base = datetime(2026, 11, 24)
        rows = [
            {"epoch": (base + timedelta(minutes=index * 30)).timestamp(), "ram": 50 + index % 30, "cpu": 20 + index % 50, "used_mb": 8000, "available_mb": 8000}
            for index in range(48)
        ]
        chart.set_data(rows, base.date())
        image = QImage(chart.size(), QImage.Format.Format_ARGB32)
        chart.render(image)
        self.assertFalse(image.isNull())
        self.assertEqual(len(chart._rows), 48)

    def test_main_window_lazily_creates_and_preserves_pages(self):
        with tempfile.TemporaryDirectory() as temporary:
            base_dir = Path(temporary)
            (base_dir / "config").mkdir(parents=True)
            (base_dir / "state").mkdir(parents=True)
            (base_dir / "metadata").mkdir(parents=True)
            (base_dir / "metadata" / "VERSION").write_text("2.0.0", encoding="utf-8")
            (base_dir / "config" / "config.json").write_text(
                json.dumps({"maa_instance_dirs": {}, "maa_schedule": {}, "operational_day_start_hour": 4}),
                encoding="utf-8",
            )
            window = MainWindow(base_dir)
            self.assertEqual(set(window._pages), {"schedule"})
            self.assertTrue(window.status_bar.isHidden())
            schedule = window._pages["schedule"]
            self.assertFalse(hasattr(schedule, "status"))
            self.assertFalse(any(label.text().startswith(("正在读取", "已加载")) for label in schedule.findChildren(QLabel)))
            window.show()
            process_events(80)
            schedule_title = next(label for label in schedule.findChildren(QLabel) if label.objectName() == "PageTitle")
            schedule_header_children = schedule.header.findChildren(
                QWidget, options=Qt.FindChildOption.FindDirectChildrenOnly
            )
            self.assertEqual(schedule_header_children, [schedule.header.title])
            self.assertEqual(schedule.schedule_options.height(), SCHEDULE_OPTION_HEIGHT)
            self.assertEqual(schedule.day_start_apply.height(), SCHEDULE_OPTION_HEIGHT)
            self.assertEqual(schedule.day_start_picker.height(), SCHEDULE_OPTION_HEIGHT)
            self.assertEqual(schedule.day_start_picker.hour.width(), TIME_COMBO_WIDTH)
            combo_option = QStyleOptionComboBox()
            schedule.day_start_picker.hour.initStyleOption(combo_option)
            combo_text_rect = schedule.day_start_picker.hour.style().subControlRect(
                QStyle.ComplexControl.CC_ComboBox,
                combo_option,
                QStyle.SubControl.SC_ComboBoxEditField,
                schedule.day_start_picker.hour,
            )
            combo_text_width = schedule.day_start_picker.hour.fontMetrics().horizontalAdvance(
                schedule.day_start_picker.hour.currentText()
            )
            self.assertGreaterEqual(combo_text_rect.width(), combo_text_width + 2)
            combo_arrow_rect = schedule.day_start_picker.hour.style().subControlRect(
                QStyle.ComplexControl.CC_ComboBox,
                combo_option,
                QStyle.SubControl.SC_ComboBoxArrow,
                schedule.day_start_picker.hour,
            )
            self.assertEqual(combo_arrow_rect.width(), 22)
            widest_time_text = max(
                schedule.day_start_picker.hour.fontMetrics().horizontalAdvance(text)
                for picker in (schedule.day_start_picker.hour, schedule.day_start_picker.minute)
                for text in (picker.itemText(index) for index in range(picker.count()))
            )
            self.assertGreaterEqual(combo_text_rect.width(), widest_time_text + 2)
            self.assertEqual(
                schedule.date_navigation.geometry().top() - schedule.header.geometry().bottom() - 1,
                SCHEDULE_HEADER_TO_NAV_GAP,
            )
            self.assertEqual(
                schedule.schedule_options.geometry().top() - schedule.date_navigation.geometry().bottom() - 1,
                SCHEDULE_NAV_TO_OPTIONS_GAP,
            )
            self.assertEqual(
                schedule.list_view.geometry().top() - schedule.schedule_options.geometry().bottom() - 1,
                SCHEDULE_OPTIONS_TO_LIST_GAP,
            )
            self.assertEqual(
                {
                    schedule.hint.geometry().center().y(),
                    schedule.day_start_label.geometry().center().y(),
                    schedule.day_start_picker.geometry().center().y(),
                    schedule.day_start_end_label.geometry().center().y(),
                    schedule.day_start_apply.geometry().center().y(),
                },
                {(schedule.schedule_options.height() - 1) // 2},
            )
            self.assertGreater(schedule.schedule_options.geometry().top(), schedule.date_picker.geometry().bottom())
            self.assertLess(schedule.schedule_options.geometry().bottom(), schedule.list_view.geometry().top())
            expanded_collapse_x = window.navigation.collapse_button.geometry().x()
            self.assertGreater(
                window.navigation.collapse_button.geometry().top(),
                window.navigation.product.geometry().bottom(),
            )
            self.assertFalse(any(label.text().startswith("v2.0") for label in window.navigation.findChildren(QLabel)))
            window.navigation._toggle_collapsed()
            self.assertEqual(window.navigation.width(), 68)
            self.assertEqual(window.navigation.collapse_button.geometry().x(), expanded_collapse_x)
            window.navigation._toggle_collapsed()
            self.assertEqual(window.navigation.width(), 192)
            self.assertEqual(window.navigation.collapse_button.geometry().x(), expanded_collapse_x)
            window.show_page("resources")
            resources = window._pages["resources"]
            self.assertEqual(resources.layout().contentsMargins().top(), 20)
            resource_title = next(label for label in resources.findChildren(QLabel) if label.objectName() == "PageTitle")
            resource_history = next(button for button in resources.findChildren(QPushButton) if button.text() == "历史趋势")
            self.assertLess(resource_title.height(), HEADER_ACTION_HEIGHT)
            self.assertEqual(resource_history.height(), HEADER_ACTION_HEIGHT)
            resource_header_children = resources.header.findChildren(
                QWidget, options=Qt.FindChildOption.FindDirectChildrenOnly
            )
            self.assertEqual(resource_header_children, [resources.header.title, resources.history_button, resources.whitelist_button])

            def page_top(widget):
                return widget.mapTo(resources, widget.rect().topLeft()).y()

            def page_bottom(widget):
                return widget.mapTo(resources, widget.rect().bottomLeft()).y()

            def page_right(widget):
                return widget.mapTo(resources, widget.rect().topRight()).x()

            self.assertTrue(resources.history_button.isCheckable())
            self.assertTrue(resources.history_button.isChecked())
            self.assertFalse(resources.whitelist_button.isChecked())
            self.assertEqual(resources.history_button.width(), resources.history_button.sizeHint().width())
            self.assertEqual(resources.whitelist_button.width(), resources.whitelist_button.sizeHint().width())
            self.assertEqual(page_right(resources.whitelist_button), page_right(resources.uptime_label))
            self.assertEqual(page_bottom(resources.history_button), page_bottom(resources.header))
            self.assertGreater(page_top(resources.uptime_label), page_bottom(resources.history_button))
            self.assertEqual(page_bottom(resources.uptime_label), page_bottom(resources.summary))
            self.assertGreater(page_top(resources.summary), page_bottom(resources.date_picker))
            self.assertEqual(
                page_top(resources.history_splitter) - page_bottom(resources.summary) - 1,
                6,
            )
            schedule_navigation = (
                schedule.previous_day_button,
                schedule.date_picker,
                schedule.next_day_button,
                schedule.today_button,
            )
            resource_navigation = (
                resources.previous_day_button,
                resources.date_picker,
                resources.next_day_button,
                resources.today_button,
            )
            self.assertEqual(
                [widget.width() for widget in resource_navigation],
                [widget.width() for widget in schedule_navigation],
            )
            for widgets in (schedule_navigation, resource_navigation):
                self.assertEqual(
                    [widgets[index + 1].x() - widgets[index].geometry().right() - 1 for index in range(3)],
                    [DATE_NAV_SPACING] * 3,
                )
            self.assertEqual(schedule.list_view.horizontalScrollBarPolicy(), Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            self.assertEqual(resources.anomalies.horizontalScrollBarPolicy(), Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            self.assertEqual(resources.history_splitter.count(), 2)
            with patch("gui.pages.resources.time.monotonic", return_value=90061):
                resources.refresh_uptime()
            self.assertEqual(resources.uptime_label.text(), "系统已运行 · 1天 1小时 1分钟 1秒")
            self.assertFalse(hasattr(resources, "day_label"))
            resources._switch_segment(1)
            process_events(20)
            self.assertFalse(resources.history_controls.isVisible())
            self.assertFalse(resources.uptime_label.isVisible())
            self.assertEqual(resources.header.height(), HEADER_HEIGHT)
            resources._switch_segment(0)
            process_events(20)
            self.assertTrue(resources.history_controls.isVisible())
            self.assertTrue(resources.uptime_label.isVisible())
            self.assertEqual(page_bottom(resources.uptime_label), page_bottom(resources.summary))
            chosen = date(2026, 11, 20)
            resources.request_day(chosen)
            self.assertEqual(resources.date_picker.date(), chosen)
            resources._whitelist_rows = [{
                "name": "测试程序", "process_name": "Test.exe", "path": "", "enabled": True,
            }]
            resources._render_whitelist()
            self.assertEqual(len(resources._whitelist_switches), 1)
            self.assertFalse(any(button.text() == "启用 / 停用" for button in resources.findChildren(QPushButton)))
            with patch.object(resources, "_save_whitelist") as save_whitelist:
                whitelist_switch = resources._whitelist_switches[0]
                whitelist_switch.setChecked(False, animate=False)
                whitelist_switch.toggled.emit(False)
                self.assertFalse(resources._whitelist_rows[0]["enabled"])
                save_whitelist.assert_called_once()
            window.show_page("schedule")
            window.show_page("resources")
            self.assertIs(window._pages["schedule"], schedule)
            self.assertIs(window._pages["resources"], resources)
            self.assertEqual(resources.selected_day, chosen)
            window.show_page("dashboard")
            self.assertFalse(window.status_bar.isHidden())
            dashboard = window._pages["dashboard"]
            self.assertEqual(dashboard.log_view.lineWrapMode(), QPlainTextEdit.LineWrapMode.WidgetWidth)
            self.assertIsNotNone(dashboard.log_mode.menu())
            self.assertEqual(dashboard.log_mode.objectName(), "MenuButton")
            self.assertEqual(dashboard.clear_home_log.text(), "清除首页日志")
            self.assertTrue(dashboard.log_panel.isAncestorOf(dashboard.clear_home_log))
            window.resize(1040, 700)
            dashboard.main_splitter.setSizes([1, 9999])
            process_events(50)
            splitter_sizes = dashboard.main_splitter.sizes()
            self.assertGreaterEqual(splitter_sizes[0], 350)
            self.assertGreaterEqual(splitter_sizes[1], 400)
            self.assertGreaterEqual(len(dashboard.findChildren(QLabel, "StatusPill")), 2)
            window.show_page("news")
            process_events(50)
            news_page = window._pages["news"]
            news_title = next(label for label in news_page.findChildren(QLabel) if label.objectName() == "PageTitle")
            news_refresh = next(button for button in news_page.findChildren(QPushButton) if button.text() == "检查新公告")
            news_header_children = news_page.header.findChildren(
                QWidget, options=Qt.FindChildOption.FindDirectChildrenOnly
            )
            self.assertEqual(news_header_children, [news_page.header.title])
            self.assertLess(news_title.height(), HEADER_ACTION_HEIGHT)
            self.assertEqual(news_refresh.height(), HEADER_ACTION_HEIGHT)
            self.assertEqual(news_page.action_row.height(), HEADER_ACTION_HEIGHT)
            self.assertEqual(
                {
                    news_page.status.geometry().center().y(),
                    news_page.incremental.geometry().center().y(),
                    news_page.full.geometry().center().y(),
                },
                {(news_page.action_row.height() - 1) // 2},
            )
            self.assertGreater(news_page.action_row.geometry().top(), news_page.header.geometry().bottom())
            self.assertGreater(news_page.splitter.geometry().top(), news_page.action_row.geometry().bottom())
            self.assertTrue(window.status_bar.isHidden())
            window.show_page("logs")
            self.assertIsInstance(window._pages["dashboard"], DashboardPage)
            self.assertIsInstance(window._pages["news"], NewsPage)
            self.assertEqual(window._pages["logs"].view.maximumBlockCount(), 5000)
            window.process_timer.stop()
            window.process_service.wait()
            window.close()
            process_events(100)
        QThreadPool.globalInstance().waitForDone(3000)

    def test_navigation_collapse_uses_icons_and_page_state_is_persisted(self):
        with tempfile.TemporaryDirectory() as temporary:
            base_dir = Path(temporary)
            state = AppState(base_dir)
            page_state = state.page_state("resources")
            page_state["splitter_sizes"] = [420, 260]
            state.flush()
            restored = AppState(base_dir)
            self.assertEqual(restored.page_state("resources")["splitter_sizes"], [420, 260])
            restored.flush()

        with tempfile.TemporaryDirectory() as temporary:
            base_dir = Path(temporary)
            (base_dir / "config").mkdir(parents=True)
            (base_dir / "state").mkdir(parents=True)
            (base_dir / "metadata").mkdir(parents=True)
            (base_dir / "metadata" / "VERSION").write_text("2.0.0", encoding="utf-8")
            (base_dir / "config" / "config.json").write_text(
                json.dumps({"maa_instance_dirs": {}, "maa_schedule": {}}), encoding="utf-8"
            )
            window = MainWindow(base_dir)
            window.navigation._toggle_collapsed()
            for button in window.navigation._buttons.values():
                self.assertEqual(button.text(), "")
                self.assertFalse(button.icon().isNull())
                self.assertTrue(button.toolTip())
            window.process_timer.stop()
            window.process_service.wait()
            window.close()


if __name__ == "__main__":
    unittest.main()
