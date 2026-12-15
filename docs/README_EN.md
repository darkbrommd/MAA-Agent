<div align="center">
  <img src="../assets/app_icon.png" width="112" alt="MAA Agent app icon">
  <h1>MAA Agent</h1>
  <p>
    <strong>Let MAA run unattended. Get alerted when it needs attention.</strong><br>
    A Windows monitoring companion for long-running MAA setups
  </p>
  <p>
    <a href="https://github.com/darkbrommd/MAA-Agent/actions/workflows/ci.yml"><img src="https://github.com/darkbrommd/MAA-Agent/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
    <a href="https://github.com/darkbrommd/MAA-Agent/releases/latest"><img src="https://img.shields.io/github/v/release/darkbrommd/MAA-Agent?display_name=tag&amp;style=flat-square" alt="Latest release"></a>
    <a href="https://github.com/darkbrommd/MAA-Agent/releases/latest"><img src="https://img.shields.io/badge/Windows-10%20%7C%2011-0078D4?style=flat-square&amp;logo=windows" alt="Windows 10 / 11"></a>
  </p>
  <p>
    <strong><a href="https://github.com/darkbrommd/MAA-Agent/releases/latest">Download latest release</a></strong> ·
    <a href="https://maa.plus/">MAA website</a> ·
    <a href="README_FULL.md">Full guide (中文)</a> ·
    <a href="../README.md">简体中文</a>
  </p>
  <img src="../assets/screenshots/overview.png" width="820" alt="MAA Agent dashboard showing Agent, MAA and MuMu status, system memory and upcoming runs">
</div>

MAA Agent is an independent companion app and is unaffiliated with the MAA project. The screenshots show the Chinese interface.

## Why use MAA Agent?

You set up your MAA timers and leave the PC running. A frozen app, a configuration problem, or a PC running low on resources can still leave tasks unfinished. A few days later, your Sanity has capped, you’ve missed event rewards, and some of your Monthly Card Orundum has gone unclaimed.

MAA Agent is built for a PC you leave running, a spare machine, or a headless Windows host. It checks whether MAA runs start on time and finish. Set up phone alerts to find out when something goes wrong, then use the schedule and resource history to see what happened.

## What it does

| Feature | What you can do |
| --- | --- |
| 🗓️ Schedule monitoring | Compare scheduled and actual runs. See what’s pending, running, complete, or failed. |
| 🔔 Alerts | Set up Bark to get iPhone alerts for missed runs, confirmed failures, low memory, or low disk space. |
| 📊 Resource monitoring | Review CPU and memory trends, high-memory events, and resource-heavy apps. The Agent also monitors free disk space. |
| 📝 Daily reports & AI analysis | Get a daily summary of runs, resources, and open issues. Deliver it via Bark and enable AI analysis if you need it. |
| 📰 Official notices & maintenance | Read official Arknights CN notices and skip missed-run alerts during detected maintenance windows. |
| 🧰 Agent controls | Start and stop the Agent from the desktop or tray. Monitor one or two MAA installations and click a stopped instance on the dashboard to launch it. |

## iPhone notifications

**Know what to check, even when you’re away from the PC.** Install Bark on your iPhone and enable it in MAA Agent to get task and resource alerts, maintenance notices, and a daily summary.

When a run hasn’t started on time, for example, the alert names the affected run and prompts you to check MAA, MuMu, and the timer.

<p align="center">
  <a href="../assets/screenshots/bark-notifications.png"><img src="../assets/screenshots/bark-notifications.png" width="270" alt="Bark on the iPhone lock screen with test notifications for a late run, maintenance, and low disk space, plus an Agent startup notification"></a><br>
  <sub>Select the image to zoom in.</sub>
</p>

## Feature tour

### Schedule

See planned runs and their results by day. In the screenshot, the 04:00 run stopped during the Credit Store task. Open the error details to see possible causes and what to check next. Skipping or rescheduling a run here changes how the Agent monitors and alerts for that occurrence. MAA keeps its own timers.

![Schedule showing a failed run and a dialog with the interrupted Credit Store task, possible causes, and next steps](../assets/screenshots/schedule-management.png)

### Resource monitoring

Review CPU and memory graphs by date and check when high-memory events started. Memory climbs to 98% in this example. When investigating a possible leak or unusual load, you can compare the trend with resource-heavy processes to decide what to inspect and whether a restart is worth trying.

![Resource history showing a late-night rise in memory use to 98% and several high-memory events](../assets/screenshots/resource-monitoring.png)

### Notice center

MAA Agent fetches official Arknights CN notices automatically. With the default settings, when a new notice gives a maintenance window that hasn’t ended, the Agent skips missed-run alerts for tasks scheduled within that window. MAA keeps its own timers.

![Notice center showing an official Arknights CN downtime notice with the maintenance hours in the article](../assets/screenshots/announcement-center.png)

### Daily reports and optional AI analysis

The Agent builds the basic report locally from task activity, resource trends, and open issues. Enable daily reports and configure Bark to get the summary on your iPhone. The basic report works without AI.

AI analysis is off by default. To enable it, configure an OpenAI-compatible Chat Completions service in Settings with a model, API key, and endpoint URL if needed. By default, it runs at most once a day when there’s an unresolved issue or sustained CPU or memory pressure. It adds a short assessment and suggested next steps to the report.

## Quick start

[What’s new in v2.2.0](RELEASE_NOTES_v2.2.0.md) · Check for missing tasks after scheduled runs, choose what to monitor per account, and save settings automatically.

First, [install and configure MAA](https://docs.maa.plus/en-us/manual/install.html). Run a task manually to make sure it works.

1. [Download the latest Windows ZIP](https://github.com/darkbrommd/MAA-Agent/releases/latest) and extract the entire archive to a permanent folder.
2. Double-click `MAA-Agent.exe`. The release package runs without a Python installation.
3. Follow the setup wizard and select your MAA folder. You can add a second installation or configure Bark for iPhone notifications there.

The manager starts the background Agent by default. To start it manually, open **总览** (Overview) in the sidebar and click **启动 Agent** (Start Agent).

## Docs and support

- [Full guide (中文)](README_FULL.md) · [Operations manual (中文)](GUI_AND_OPERATIONS.md) · [Deployment and migration (中文)](README_DEPLOY.md)
- [FAQ (中文)](README_FULL.md#常见问题) · [Report an issue](https://github.com/darkbrommd/MAA-Agent/issues) · [简体中文](../README.md)

## Author and acknowledgements

Created by [Taylor Yu](https://github.com/darkbrommd)<br>Original app icon by **kataokasan** (Pixiv ID **84325201**).
