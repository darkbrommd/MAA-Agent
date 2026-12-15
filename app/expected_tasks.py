"""Read-only checks of named MAA WPF queue items, independent of Qt."""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

ANY_FIGHT = "@any:任意理智作战"
NAMES = {
    "StartUp": "开始唤醒", "Recruit": "自动公招", "Infrast": "基建换班",
    "Mall": "信用收支", "Fight": "理智作战", "Award": "领取奖励",
    "OperProgress": "干员培养", "Roguelike": "自动肉鸽", "UserDataUpdate": "更新数据",
    "DepotMaintain": "库存保持", "SwitchTheme": "更换主题", "Custom": "自定任务",
}
DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
OFFSETS = {"Official": 8, "Bilibili": 8, "Txwy": 8, "EN": -7, "JP": 9, "KR": 9}


def config_file(cfg, label):
    custom = (cfg.get("maa_gui_config_paths") or {}).get(label)
    return Path(custom) if custom else Path(cfg["maa_instance_dirs"][label]) / "config" / "gui.new.json"


def read_profiles(path):
    root = json.loads(path.read_text(encoding="utf-8-sig"))
    profiles = {}
    for name, profile in root["Configurations"].items():
        tasks = {}
        for task in profile.get("TaskQueue", []):
            kind = task.get("TaskType") or task.get("$type", "").removesuffix("Task")
            title = task.get("Name") or NAMES.get(kind, kind)
            if kind and title:
                tasks.setdefault(f"{kind}:{title}", []).append(task)
        fights = [row for key, rows in tasks.items() if key.startswith("Fight:") for row in rows]
        if fights:
            tasks[ANY_FIGHT] = fights
        profiles[name] = tasks
    return root, profiles


def expected_today(tasks, profile, when):
    client = profile.get("Gui", {}).get("RuntimeSettings", {}).get("ClientType", "Official")
    server = when.astimezone(timezone.utc) + timedelta(hours=OFFSETS.get(client, 8) - 4)
    day = DAYS[server.weekday()]
    return any(not t.get("UseWeeklySchedule") or
               (t.get("WeeklySchedule") or {}).get(day, True) for t in tasks)


LINE = re.compile(r"^\[([\d :-]+)(?:\.\d+)?\]\[INF\]\[(TaskQueueViewModel|AsstProxy)\]\s+<(\d+)>\s+(.*)")
INDEX = re.compile(r'Index \d+, Type "([^"]+)", Name (.*), IsEnable (\w+)')
CHAIN = re.compile(r"Start Task Chain: (\w+), Task ID: (\d+)")


def queue_evidence(text, started, finished, ids):
    """Require a timer-bound LinkStart and the same core task IDs, even near a manual run."""
    timer = None
    active = False
    for line in text.splitlines():
        if "TaskQueueViewModel]" not in line and "AsstProxy]" not in line:
            continue
        match = LINE.match(line)
        if not match:
            continue
        stamp, source, thread, msg = match.groups()
        msg = msg.replace("\xa0", " ")
        if stamp > finished:
            break
        trigger = re.fullmatch(r"Scheduled start: Timer Index: (\d+)", msg)
        if trigger:
            timer = (stamp, thread, int(trigger[1]))
            active = False
        elif msg.startswith("Scheduled start skipped"):
            timer = None
        elif msg == "LinkStart Enter":
            active = bool(timer and timer[1] == thread and
                          0 <= (datetime.fromisoformat(stamp) - datetime.fromisoformat(timer[0])).total_seconds() <= 5)
            if active:
                when, _, index = timer
                listed, ran, skipped, seen = {}, set(), set(), []
                name = ""
            timer = None
        elif active:
            item = INDEX.fullmatch(msg)
            chain = CHAIN.fullmatch(msg)
            if item:
                listed[f"{item[1]}:{item[2]}"] = item[3]
            elif msg.endswith(" 任务跳过"):
                skipped.add(msg.split(": ", 1)[-1].removesuffix(" 任务跳过"))
            elif source == "TaskQueueViewModel" and msg.startswith(("开始任务: ", "Start task: ")):
                name = msg.split(": ", 1)[1]
            elif chain:
                if not seen and abs((datetime.fromisoformat(stamp) - started).total_seconds()) > 3:
                    active = False
                    continue
                seen.append(int(chain[2]))
                if not name:
                    return None
                matches = [key for key in listed if name == key.partition(":")[2]]
                if not matches:
                    matches = [key for key in listed if name.startswith(key.partition(":")[2] + " (")]
                if len(matches) > 1:
                    matches = [key for key in matches if key.partition(":")[0] == chain[1]]
                if len(matches) != 1:
                    return None
                ran.add(matches[0])
                name = ""
                if seen == ids:
                    return datetime.fromisoformat(when), index, listed, ran, skipped
    return None


def missing_tasks(cfg, label, path, rec, payload):
    if not (cfg.get("expected_task_watch") or {}).get(label, True):
        return []
    rules = (cfg.get("expected_tasks") or {}).get(label)
    ids = payload.get("finished_tasks")
    if not rules or not ids or set(ids) != set(rec.get("completed_ids", [])):
        return []
    with path.with_name("gui.log").open("rb") as stream:
        stream.seek(max(0, stream.seek(0, 2) - 4 * 1024 * 1024))
        text = stream.read().decode("utf-8", errors="replace")
    evidence = queue_evidence(text, datetime.fromisoformat(rec["started_at"]), rec["completed_at"], ids)
    if not evidence:
        return []
    when, index, listed, ran, skipped = evidence
    root, profiles = read_profiles(config_file(cfg, label))
    timers = root["Timers"]
    profile = timers["List"][index]["Config"] if timers.get("CustomConfig") else root["Current"]
    if timers.get("CustomConfig") and profile != root["Current"]:
        return []
    tasks = profiles[profile]
    result = []
    selected = rules.get(profile, [])
    specific_fight_missing = False
    for key in selected:
        if key == ANY_FIGHT or key not in tasks:
            continue
        # A localized default title can differ from the Chinese fallback in the picker.
        logged = key
        if key not in listed and all(not row.get("Name") for row in tasks[key]):
            alternatives = [k for k in listed if k.partition(":")[0] == key.partition(":")[0] and k not in tasks]
            if len(alternatives) == 1:
                logged = alternatives[0]
        if logged not in listed or logged in ran:
            continue
        if not expected_today(tasks[key], root["Configurations"][profile], when):
            continue
        name = logged.partition(":")[2]
        reason = "未勾选" if listed[logged] == "false" else "已跳过" if name in skipped else "没看到运行记录"
        result.append(f"{name}（{reason}）")
        specific_fight_missing |= key.startswith("Fight:")
    if (ANY_FIGHT in selected and ANY_FIGHT in tasks and not specific_fight_missing
            and any(k.startswith("Fight:") for k in listed)
            and not any(k.startswith("Fight:") for k in ran)
            and expected_today(tasks[ANY_FIGHT], root["Configurations"][profile], when)):
        result.append("理智作战（没有作战任务运行）")
    return result
