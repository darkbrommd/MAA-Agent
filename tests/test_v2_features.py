import json
import os
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
APP_DIR = ROOT / "app"
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

import agent
import diagnostic_commands
import news_monitor
import resource_history
import resource_whitelist
import maa_agent_gui
import first_run_setup
import project_paths


class NewsMonitorTests(unittest.TestCase):
    def test_parses_official_flash_update_window(self):
        text = "将于09月20日16:00 ~ 16:10 期间进行服务器闪断更新。"
        start, end = news_monitor.parse_maintenance_window(text, datetime(2026, 9, 20, 15).timestamp())
        self.assertEqual(start, datetime(2026, 9, 20, 16, 0))
        self.assertEqual(end, datetime(2026, 9, 20, 16, 10))

    def test_parses_official_midnight_written_as_24(self):
        text = "将于09月22日16:00 ~ 24:00期间进行维护。"
        start, end = news_monitor.parse_maintenance_window(text, datetime(2026, 9, 22, 12).timestamp())
        self.assertEqual(start, datetime(2026, 9, 22, 16, 0))
        self.assertEqual(end, datetime(2026, 9, 23, 0, 0))

    def test_due_slot_is_stable_between_runs(self):
        now = datetime(2026, 9, 20, 21, 43)
        self.assertEqual(news_monitor.current_due_slot(now, ["00:05", "12:05"]), "2026-09-20T12:05")

    def test_due_slot_accepts_24_hour_notation(self):
        now = datetime(2026, 9, 21, 0, 6)
        self.assertEqual(news_monitor.current_due_slot(now, ["24:05"]), "2026-09-21T00:05")

    def test_article_cleanup_removes_site_navigation_and_builds_complete_summary(self):
        title = "09月22日维护公告"
        raw = (
            f"{title} - 明日方舟 公告 {title} 2026 // 09 / 22 "
            + "第一句用于介绍公告。" * 8
            + "第二部分说明具体内容。" * 20
            + " INFO 返回列表 GO BACK 返回首页 HOMEPAGE ARKNIGHTS INFORMATION"
        )
        cleaned = news_monitor.clean_article_text(raw)
        summary = news_monitor.article_summary(cleaned, "被截断的摘要")
        self.assertNotIn("返回列表", cleaned)
        self.assertNotIn("HOMEPAGE", cleaned)
        self.assertFalse(cleaned.startswith(title))
        self.assertTrue(summary.endswith(("。", "！", "？", "；")))

    def test_article_cleanup_keeps_body_when_navigation_precedes_it(self):
        cleaned = news_monitor.clean_article_text("INFO 返回列表 GO BACK 正文第一句。正文最后一句。")
        self.assertIn("正文第一句", cleaned)
        self.assertTrue(cleaned.endswith("正文最后一句。"))


class GuiFormattingTests(unittest.TestCase):
    def test_packaged_about_version_prefers_embedded_executable_version(self):
        with patch.object(maa_agent_gui.sys,"frozen",True,create=True), \
             patch.object(maa_agent_gui,"windows_executable_version",return_value="9.8.7"):
            self.assertEqual(maa_agent_gui.application_version(),"9.8.7")

    def test_new_config_layout_prefers_config_directory_and_keeps_legacy_compatible(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            legacy = root / "config.json"
            preferred = root / "config" / "config.json"
            legacy.write_text("{}", encoding="utf-8")
            self.assertEqual(project_paths.config_path(root), legacy)
            preferred.parent.mkdir()
            preferred.write_text("{}", encoding="utf-8")
            self.assertEqual(project_paths.config_path(root), preferred)

    def test_legacy_ai_settings_keep_their_provider_endpoint_when_saved(self):
        legacy = {"use_deepseek": True, "deepseek_api_key": "key", "deepseek_model": "model"}
        self.assertEqual(maa_agent_gui.ai_config_value(legacy,"base_url",""),"https://api.deepseek.com")
        current = {**legacy, "ai_base_url": "https://example.test/v1"}
        self.assertEqual(maa_agent_gui.ai_config_value(current,"base_url",""),"https://example.test/v1")

    def test_public_release_metadata_and_portable_copilot_scripts(self):
        version = (ROOT / "metadata" / "VERSION").read_text(encoding="utf-8").strip()
        self.assertRegex(version, r"^\d+\.\d+\.\d+$")
        self.assertEqual(maa_agent_gui.APP_VERSION, version)
        self.assertEqual(maa_agent_gui.AUTHOR_NAME, "Taylor Yu")
        self.assertEqual(maa_agent_gui.AUTHOR_URL, "https://github.com/darkbrommd")
        self.assertEqual(maa_agent_gui.APP_DISPLAY_NAME, "MAA Agent")
        self.assertEqual(maa_agent_gui.BASE_DIR, ROOT)
        self.assertEqual(agent.BASE_DIR, ROOT)
        self.assertEqual(agent.agent_process_info.__module__, "agent_runtime")
        self.assertTrue((APP_DIR / "agent.py").is_file())
        requirements = (ROOT / "requirements" / "gui.txt").read_text(encoding="utf-8").lower()
        for package in ("psutil", "requests", "pywin32", "openai", "pystray", "pillow"):
            self.assertIn(package, requirements)
        for name in (
            "disable_copilot_notify.bat",
            "enable_copilot_notify_once.bat",
            "enable_copilot_notify_always.bat",
        ):
            script = (ROOT / "tools" / "windows" / name).read_text(encoding="utf-8")
            self.assertIn("PROJECT_ROOT", script)
            self.assertNotIn("D:\\MAA-Agent", script)
        root_scripts = sorted(path.name for path in ROOT.glob("*.bat"))
        self.assertEqual(root_scripts, ["MAA-Agent-GUI.bat"])
        launcher = (ROOT / "MAA-Agent-GUI.bat").read_text(encoding="utf-8")
        self.assertIn("tools\\windows\\setup.ps1", launcher)
        self.assertIn("tools\\windows\\maa_agent_gui_hidden.vbs", launcher)
        self.assertIn("WindowsPowerShell\\v1.0\\powershell.exe", launcher)
        vbs_launcher = (ROOT / "tools" / "windows" / "maa_agent_gui_hidden.vbs").read_text(encoding="utf-8")
        self.assertIn("app\\launcher.py", vbs_launcher)
        python_launcher = (APP_DIR / "launcher.py").read_text(encoding="utf-8")
        self.assertIn('GUI_V1_FLAG = "--gui-v1"', python_launcher)
        self.assertLess(python_launcher.index("if PACKAGED_AGENT_FLAG"), python_launcher.index("from gui.main import main"))
        self.assertTrue((ROOT / "docs" / f"RELEASE_NOTES_v{version}.md").is_file())
        user_readme = ROOT / "Readme（使用前请阅读）.txt"
        self.assertTrue(user_readme.is_file())
        self.assertIn("MAA-Agent.exe", user_readme.read_text(encoding="utf-8"))
        build_script = (ROOT / "scripts" / "build_exe.ps1").read_text(encoding="utf-8")
        self.assertIn("StringStruct('FileDescription', 'MAA Agent')", build_script)
        self.assertNotIn("Manager and Monitor", build_script)
        self.assertIn("app\\gui\\themes\\dark.qss", build_script)
        self.assertIn("app\\gui\\themes\\light.qss", build_script)
        self.assertIn("Packaged GUI theme is missing", build_script)
        release_script = (ROOT / "scripts" / "build_release.ps1").read_text(encoding="utf-8")
        self.assertIn("core.quotepath=false", release_script)
        self.assertIn("$forbiddenRootDirectories", release_script)
        self.assertIn("$item.Parent.FullName -eq $stageRoot", release_script)

    def test_shortcut_names_are_migrated_to_short_app_name(self):
        with tempfile.TemporaryDirectory() as td, patch.dict(
            os.environ, {"USERPROFILE": td, "APPDATA": str(Path(td) / "AppData")}
        ):
            old_paths = (
                maa_agent_gui.legacy_startup_shortcut_path(),
                maa_agent_gui.desktop_shortcut_path(legacy=True),
                maa_agent_gui.start_menu_shortcut_path(legacy=True),
            )
            for path in old_paths:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.touch()
            with patch.object(maa_agent_gui, "create_windows_shortcut") as create:
                maa_agent_gui.migrate_legacy_shortcuts()
            targets = [call.args[0].name for call in create.call_args_list]
            self.assertEqual(targets, ["MAA Agent.lnk"] * 3)
            self.assertTrue(all(not path.exists() for path in old_paths))

    def test_windows_launchers_use_crlf(self):
        scripts = [ROOT / "MAA-Agent-GUI.bat"]
        scripts.extend((ROOT / "tools" / "windows").glob("*.bat"))
        scripts.extend((ROOT / "tools" / "windows").glob("*.cmd"))
        scripts.extend((ROOT / "tools" / "windows").glob("*.vbs"))
        for script in scripts:
            data = script.read_bytes()
            self.assertNotIn(b"\n", data.replace(b"\r\n", b""), script)

    def test_background_agent_uses_hidden_console_python(self):
        fake_python = ROOT / ".venv" / "Scripts" / "python.exe"
        with patch.object(maa_agent_gui, "validated_agent_for_dir", return_value=None), \
             patch.object(maa_agent_gui, "find_running_agents", return_value=[]), \
             patch.object(maa_agent_gui, "agent_entry_path", return_value=APP_DIR / "agent.py"), \
             patch.object(maa_agent_gui, "_agent_python", return_value=fake_python), \
             patch.object(maa_agent_gui.subprocess, "Popen") as popen:
            ok, _message = maa_agent_gui.start_agent_process()
        self.assertTrue(ok)
        command = popen.call_args.args[0]
        self.assertEqual(Path(command[0]), fake_python)
        self.assertEqual(Path(command[1]), APP_DIR / "agent.py")
        self.assertTrue(popen.call_args.kwargs["creationflags"] & maa_agent_gui.NO_WINDOW)
        self.assertFalse(popen.call_args.kwargs["creationflags"] & maa_agent_gui.DETACHED)

    def test_packaged_manager_reuses_executable_for_background_agent(self):
        with tempfile.TemporaryDirectory(prefix="MAA-Agent-test-") as td:
            base = Path(td)
            executable = base / "MAA-Agent.exe"
            executable.touch()
            with patch.object(maa_agent_gui, "BASE_DIR", base), \
                 patch.object(maa_agent_gui, "validated_agent_for_dir", return_value=None), \
                 patch.object(maa_agent_gui, "find_running_agents", return_value=[]), \
                 patch.object(maa_agent_gui.subprocess, "Popen") as popen:
                ok, _message = maa_agent_gui.start_agent_process()
        self.assertTrue(ok)
        command = popen.call_args.args[0]
        self.assertEqual(Path(command[0]).resolve(), executable.resolve())
        self.assertEqual(command[1:], ["--maa-agent-background"])
        self.assertEqual(popen.call_args.kwargs["env"]["PYINSTALLER_RESET_ENVIRONMENT"], "1")

    def test_dashboard_log_cutoff_does_not_change_source_text(self):
        text = "[2026-09-22 00:10:00] old\n[2026-09-22 00:11:00] new"
        filtered = maa_agent_gui.log_text_after(text, datetime(2026, 9, 22, 0, 10, 30))
        self.assertEqual(filtered, "[2026-09-22 00:11:00] new")
        self.assertIn("old", text)

    def test_first_run_defaults_to_one_maa_and_optional_bark(self):
        template = json.loads((ROOT / "config" / "config.example.json").read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as td:
            maa = Path(td) / "MAA"
            maa.mkdir()
            config = first_run_setup.build_first_run_config(template, [maa])
        self.assertEqual(list(config["maa_instance_dirs"]), ["MAA1"])
        self.assertEqual(first_run_setup.configured_maa_labels(config), ["MAA1"])
        self.assertEqual(
            first_run_setup.configured_maa_labels({
                "maa_instance_dirs": {"MAA1": "one"},
                "maa_instance_aliases": {"MAA2": "stale"},
            }),
            ["MAA1"],
        )
        self.assertFalse(config["enable_bark"])
        self.assertEqual(config["bark_key"], "")
        self.assertNotIn("MAA2", config["launch_paths"])
        self.assertTrue(config["setup_completed"])

    def test_first_run_can_configure_two_maa_and_bark(self):
        template = json.loads((ROOT / "config" / "config.example.json").read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as td:
            first = Path(td) / "one"; second = Path(td) / "two"
            first.mkdir(); second.mkdir()
            config = first_run_setup.build_first_run_config(
                template, [first, second], enable_bark=True, bark_key="device-key"
            )
        self.assertEqual(first_run_setup.configured_maa_labels(config), ["MAA1", "MAA2"])
        self.assertEqual(len(config["maa_log_paths"]), 2)
        self.assertTrue(config["enable_bark"])
        self.assertEqual(config["bark_key"], "device-key")

    def test_first_run_rejects_zero_or_more_than_two_maa(self):
        with self.assertRaises(ValueError):
            first_run_setup.build_first_run_config({}, [])
        with self.assertRaises(ValueError):
            first_run_setup.build_first_run_config({}, ["one", "two", "three"])

    def test_only_earliest_future_occurrence_is_marked_next(self):
        now=datetime(2026,9,26,20,0)
        rows=[
            {"label":"MAA1","datetime":now+timedelta(hours=2)},
            {"label":"MAA2","datetime":now+timedelta(hours=4)},
            {"label":"MAA1","datetime":now-timedelta(hours=2)},
        ]
        self.assertEqual(
            maa_agent_gui.next_schedule_keys(rows,now),
            {maa_agent_gui.schedule_occurrence_key("MAA1",now+timedelta(hours=2))},
        )

    def test_schedule_card_uses_terminal_run_state(self):
        app=object.__new__(maa_agent_gui.ManagerApp)
        app.cfg={"gui_dark_mode":True}; app.palette=maa_agent_gui.PALETTES["dark"]
        app._daily_state=lambda _day: {}
        now=datetime(2026,9,26,20,0); row={"label":"MAA1","datetime":now}
        key=maa_agent_gui.schedule_occurrence_key("MAA1",now)
        failed={key:{"status":"failed","error":{"title":"自动清理智失败"}}}
        self.assertEqual(app._schedule_card_state(row,now,{},failed)[2],"failed")
        running={key:{"status":"running","updated_at":now.strftime("%Y-%m-%d %H:%M:%S"),"current_task":"基建"}}
        self.assertEqual(app._schedule_card_state(row,now,{},running)[0],"正在进行")
        self.assertNotEqual(app._card_background("failed"),app._card_background("running"))

    def test_dark_mode_switch_applies_and_persists_only_theme_immediately(self):
        class Variable:
            def __init__(self, value): self.value=value
            def get(self): return self.value
            def set(self, value): self.value=value

        app=object.__new__(maa_agent_gui.ManagerApp)
        app.cfg={"gui_dark_mode":False,"unsaved_ui_value":"keep"}
        app.dark_mode_var=Variable(True); app.root=object()
        app._apply_runtime_theme=Mock(); app.refresh_dashboard=Mock(); app.refresh_schedule=Mock()
        app.refresh_resources=Mock(); app._set_footer=Mock()
        with patch.object(maa_agent_gui,"load_config",return_value={"gui_dark_mode":False,"disk_value":"keep"}), \
             patch.object(maa_agent_gui,"atomic_save_config") as save:
            app._on_dark_mode_changed()
        saved=save.call_args.args[0]
        self.assertEqual(saved,{"gui_dark_mode":True,"disk_value":"keep"})
        self.assertEqual(app.cfg["unsaved_ui_value"],"keep")
        app._apply_runtime_theme.assert_called_once_with()
        app.refresh_schedule.assert_called_once_with(force=True)


class PersistentDetectorTests(unittest.TestCase):
    def test_agent_restart_same_windows_boot_preserves_missing_timer(self):
        with tempfile.TemporaryDirectory() as td:
            state = Path(td)
            old = (agent.PROCESS_HEALTH_FILE, agent.RESOURCE_PRESSURE_FILE, agent.HUNG_STATE_FILE,
                   agent.NETWORK_HEALTH_FILE, agent.GENERIC_ISSUE_DIR)
            try:
                agent.PROCESS_HEALTH_FILE = state / "process_health.json"
                agent.RESOURCE_PRESSURE_FILE = state / "resource_pressure.json"
                agent.HUNG_STATE_FILE = state / "hung.json"
                agent.NETWORK_HEALTH_FILE = state / "network.json"
                agent.GENERIC_ISSUE_DIR = state / "issues"; agent.GENERIC_ISSUE_DIR.mkdir()
                agent.save_process_health_state({"windows_boot_time": 1000, "missing": {"instance:MAA1": {"since": 123}}})
                with patch.object(agent.psutil, "boot_time", return_value=1000), patch.object(agent, "LOG_DIR", state):
                    agent.reset_transient_session_state()
                saved = json.loads(agent.PROCESS_HEALTH_FILE.read_text(encoding="utf-8"))
                self.assertEqual(saved["missing"]["instance:MAA1"]["since"], 123)
            finally:
                (agent.PROCESS_HEALTH_FILE, agent.RESOURCE_PRESSURE_FILE, agent.HUNG_STATE_FILE,
                 agent.NETWORK_HEALTH_FILE, agent.GENERIC_ISSUE_DIR) = old

    def test_windows_reboot_clears_missing_timer(self):
        with tempfile.TemporaryDirectory() as td:
            state = Path(td)
            old = (agent.PROCESS_HEALTH_FILE, agent.RESOURCE_PRESSURE_FILE, agent.HUNG_STATE_FILE,
                   agent.NETWORK_HEALTH_FILE, agent.GENERIC_ISSUE_DIR)
            try:
                agent.PROCESS_HEALTH_FILE = state / "process_health.json"
                agent.RESOURCE_PRESSURE_FILE = state / "resource_pressure.json"
                agent.HUNG_STATE_FILE = state / "hung.json"
                agent.NETWORK_HEALTH_FILE = state / "network.json"
                agent.GENERIC_ISSUE_DIR = state / "issues"; agent.GENERIC_ISSUE_DIR.mkdir()
                agent.save_process_health_state({"windows_boot_time": 900, "missing": {"instance:MAA1": {"since": 123}}})
                with patch.object(agent.psutil, "boot_time", return_value=1000), patch.object(agent, "LOG_DIR", state):
                    agent.reset_transient_session_state()
                saved = json.loads(agent.PROCESS_HEALTH_FILE.read_text(encoding="utf-8"))
                self.assertEqual(saved["missing"], {})
            finally:
                (agent.PROCESS_HEALTH_FILE, agent.RESOURCE_PRESSURE_FILE, agent.HUNG_STATE_FILE,
                 agent.NETWORK_HEALTH_FILE, agent.GENERIC_ISSUE_DIR) = old


class UtilityTests(unittest.TestCase):
    def test_resource_whitelist_migrates_legacy_names_and_honours_enabled_state(self):
        legacy=resource_whitelist.normalize_resource_whitelist({"expected_heavy_process_names":["Game.exe"]})
        self.assertEqual(legacy,[{"name":"Game","process_name":"Game.exe","path":"","enabled":True}])
        current={"resource_whitelist":[
            {"name":"Game","process_name":"Game.exe","path":"D:\\Games\\Game.exe","enabled":False},
            {"name":"Editor","process_name":"Editor.exe","path":"D:\\Tools\\Editor.exe","enabled":True},
        ]}
        self.assertEqual(resource_whitelist.enabled_process_names(current),{"editor.exe"})
        self.assertTrue(resource_whitelist.process_matches(current["resource_whitelist"][1],"Editor.exe","D:\\Tools\\Editor.exe"))

    def test_resource_whitelist_regex_matches_only_full_process_name(self):
        entry = {"name": "GTA", "process_name": "", "process_regex": ".*GTAV.*", "path": "", "enabled": True}
        config = {"resource_whitelist": [entry]}
        normalized = resource_whitelist.normalize_resource_whitelist(config)
        self.assertEqual(normalized[0]["process_regex"], ".*GTAV.*")
        self.assertTrue(resource_whitelist.process_matches(entry, "GTAVLauncher.exe", "D:\\Games\\GTAVLauncher.exe"))
        self.assertFalse(resource_whitelist.process_matches(entry, "RockstarLauncher.exe", "D:\\GTAV\\RockstarLauncher.exe"))
        self.assertEqual(resource_whitelist.enabled_process_names(config), set())
        self.assertEqual(len(resource_whitelist.enabled_process_patterns(config)), 1)

    def test_invalid_resource_whitelist_regex_is_safe(self):
        entry = {"name": "坏规则", "process_regex": "[", "enabled": True}
        self.assertFalse(resource_whitelist.process_matches(entry, "Game.exe"))
        self.assertEqual(resource_whitelist.enabled_process_patterns({"resource_whitelist": [entry]}), ())

    def test_diagnostic_queue_round_trip(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            command_id = diagnostic_commands.enqueue(base, "maa_missing", "MAA1")
            rows = diagnostic_commands.consume(base)
            self.assertEqual(rows[0]["id"], command_id)
            self.assertEqual(rows[0]["target"], "MAA1")
            self.assertEqual(diagnostic_commands.consume(base), [])

    def test_operational_day_starts_at_four(self):
        self.assertEqual(resource_history.operational_date(datetime(2026, 9, 20, 3, 59), 4), date(2026, 9, 19))
        self.assertEqual(resource_history.operational_date(datetime(2026, 9, 20, 4, 0), 4), date(2026, 9, 20))

    def test_calendar_day_merges_legacy_operational_files(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            directory = base / "state" / "resource_history"
            directory.mkdir(parents=True)
            def row(moment):
                return json.dumps({"time": moment.isoformat(), "epoch": moment.timestamp(), "ram": 50})
            (directory / "2026-09-20.jsonl").write_text("\n".join([
                row(datetime(2026, 9, 20, 23, 59)), row(datetime(2026, 9, 21, 2, 0))
            ]) + "\n", encoding="utf-8")
            (directory / "2026-09-21.jsonl").write_text("\n".join([
                row(datetime(2026, 9, 21, 4, 0)), row(datetime(2026, 9, 22, 0, 1))
            ]) + "\n", encoding="utf-8")
            rows = resource_history.load_calendar_day(base, date(2026, 9, 21), 4)
            self.assertEqual([datetime.fromtimestamp(x["epoch"]).hour for x in rows], [2, 4])

    def test_legacy_memory_row_can_show_used_and_available(self):
        used, available, total = resource_history.memory_values({"ram": 75, "available_mb": 8192})
        self.assertAlmostEqual(available, 8192)
        self.assertAlmostEqual(total, 32768, places=0)
        self.assertAlmostEqual(used, 24576, places=0)
        text = maa_agent_gui.memory_text(total, available, 75)
        self.assertIn("已用", text)
        self.assertIn("可用", text)

    def test_stable_abnormal_resource_samples_are_spaced_out(self):
        cfg = {
            "resource_sample_abnormal_minutes": 1,
            "resource_sample_abnormal_steady_minutes": 5,
            "resource_sample_normal_minutes": 5,
        }
        last = {
            "ram": 93.0,
            "cpu": 35.0,
            "maa_count": 2,
            "mumu_count": 8,
            "abnormal": True,
            "sample_state": {"memory": True, "cpu": False, "missing_maa": False},
        }
        stable = {**last, "ram": 93.8, "cpu": 39.0}
        changed = {**last, "ram": 96.2}
        recovered = {**last, "ram": 70.0, "abnormal": False, "sample_state": {"memory": False, "cpu": False, "missing_maa": False}}
        self.assertEqual(resource_history.adaptive_sample_interval(last, stable, cfg), 5)
        self.assertEqual(resource_history.adaptive_sample_interval(last, changed, cfg), 1)
        self.assertEqual(resource_history.adaptive_sample_interval(last, recovered, cfg), 0)

    def test_mumu_nx_is_grouped_as_mumu(self):
        category, name = resource_history._category("MuMuNxMain.exe", [], {"maa.exe"}, {"mumuplayer.exe"}, set())
        self.assertEqual((category, name), ("mumu", "MuMu"))

    def test_sleep_poll_executes_diagnostic_without_waiting_full_loop(self):
        with patch.object(agent, "stop_requested", return_value=False), \
             patch.object(Path, "exists", return_value=True), \
             patch.object(agent, "execute_diagnostic_commands") as execute, \
             patch.object(agent.time, "time", side_effect=[0, 0, 0, 2]), \
             patch.object(agent.time, "sleep"):
            agent.sleep_with_stop(1)
        execute.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
