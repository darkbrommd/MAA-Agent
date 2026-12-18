<div align="center">
  <img src="assets/app_icon.png" width="112" alt="MAA Agent 图标">
  <h1>MAA Agent</h1>
  <p>
    <strong>放心挂机，异常主动通知。</strong><br>
    专为 MAA 长期无人值守运行设计的 Windows 监控助手
  </p>
  <p>
    <a href="https://github.com/darkbrommd/MAA-Agent/actions/workflows/ci.yml"><img src="https://github.com/darkbrommd/MAA-Agent/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
    <a href="https://github.com/darkbrommd/MAA-Agent/releases/latest"><img src="https://img.shields.io/github/v/release/darkbrommd/MAA-Agent?display_name=tag&amp;style=flat-square" alt="最新版本"></a>
    <a href="https://github.com/darkbrommd/MAA-Agent/releases/latest"><img src="https://img.shields.io/badge/Windows-10%20%7C%2011-0078D4?style=flat-square&amp;logo=windows" alt="Windows 10 / 11"></a>
  </p>
  <p>
    <strong><a href="https://github.com/darkbrommd/MAA-Agent/releases/latest">下载最新版</a></strong> ·
    <a href="https://maa.plus/">MAA 官网</a> ·
    <a href="docs/README_FULL.md">完整说明</a> ·
    <a href="docs/README_EN.md">English</a>
  </p>
  <img src="assets/screenshots/overview.png" width="820" alt="MAA Agent 总览，显示 Agent、MAA 和 MuMu 状态、系统内存及未来计划">
</div>

MAA Agent 是独立配套工具，非 MAA 官方项目。

## 为什么需要 MAA Agent？

给 MAA 设好了定时任务，程序卡死、配置出错或电脑资源不足，都可能让任务漏跑。挂机电脑几天没人看，等到发现时，可能已经理智溢出、忘了活动收菜，连小月卡的合成玉也少领了几天。

MAA Agent 适合长期挂机的主力电脑、备用机或无头 Windows 主机。它持续核对 MAA 有没有按时开跑、有没有跑完。配置手机通知后，出问题时能及时知道，回到管理器还能沿着日程和资源记录查原因。

## 它能做什么？

| 功能 | 能帮你做什么 |
| --- | --- |
| 🗓️ 日程与任务监控 | 对照 MAA 的计划和实际执行，查看未开始、运行中、已完成或失败的任务。 |
| 🔔 异常提醒 | 配置 Bark 后，任务漏跑、明确失败或内存、磁盘空间不足等情况可推送到 iPhone。 |
| 📊 系统资源监控 | 查看 CPU 和内存趋势、内存过高记录及高占用程序。Agent 也会监控磁盘可用空间。 |
| 📝 自动日报与 AI 分析 | 每天汇总任务、资源与待处理异常。Bark 可推送摘要，AI 分析可按需启用。 |
| 📰 官方公告与维护识别 | 查看明日方舟国服官网公告，根据识别到的维护时段跳过相应的漏跑提醒。 |
| 🧰 Agent 运行管理 | 在桌面或托盘启停 Agent。默认监控一个 MAA，最多两个。点击总览中未运行的实例即可打开。 |

## 手机推送

**不用守在电脑前，也能知道该查哪里。** 在 iPhone 上安装 Bark，再在 MAA Agent 中启用并配置手机通知，即可收到任务与资源异常提醒、官网维护通知和每日运行摘要。

以任务未按时开始为例，通知会指出哪次计划没跑，并提示你检查 MAA、MuMu 和定时任务。

<p align="center">
  <a href="assets/screenshots/bark-notifications.png"><img src="assets/screenshots/bark-notifications.png" width="270" alt="iPhone 锁屏上的 Bark 通知，包含任务未按时开始、官网维护、磁盘空间不足三条测试通知，以及一条 Agent 启动通知"></a><br>
  <sub>点击可放大。</sub>
</p>

## 功能展示

### 日程管理

按天查看计划和执行结果。截图里的 04:00 任务在「信用商店」环节中止，点「查看错误」就能看到失败环节、可能原因和建议操作。临时改时或跳过只影响 Agent 对这一次计划的监控和提醒，MAA 仍按自己的定时器执行。

![日程管理中的失败任务及详情，显示信用商店任务中止、可能原因和建议操作](assets/screenshots/schedule-management.png)

### 资源监控

按日期回看 CPU 和内存曲线，结合内存过高记录查看压力何时出现。图中内存持续攀升，最高达到 98%。排查内存泄漏或其他占用异常时，可以结合高占用进程判断该先查哪个程序、是否需要重启。

![资源监控历史曲线，显示内存在深夜升至 98% 及多次超过阈值的记录](assets/screenshots/resource-monitoring.png)

### 公告中心

自动获取明日方舟国服官网公告。默认设置下，Agent 从新公告识别到尚未结束的维护时段后，会停止对该时段内的计划发出漏跑提醒，避免把例行维护当成 MAA 故障。MAA 的定时器照常运行。

![公告中心打开一条明日方舟国服停机维护公告，正文列出维护时间](assets/screenshots/announcement-center.png)

### 自动日报与可选 AI 分析

基础日报由 Agent 本地生成，汇总任务运行、资源趋势和待处理异常。启用日报并配置 Bark 后，iPhone 会收到每日摘要，无需接入 AI。

AI 分析默认关闭。要启用它，请在设置中配置 OpenAI Chat Completions 兼容服务的模型和 API Key，按需填写接口地址。默认只在有未解决异常，或 CPU、内存压力持续达到设定条件时调用，每天最多一次。分析结果会加入日报，给出结论和处理建议。

## 快速开始

[v2.4.1 更新说明](docs/RELEASE_NOTES_v2.4.1.md) · 修复干员识别等任务产生大量日志时，可能收不到漏跑提醒的问题。

先[安装并配置 MAA](https://docs.maa.plus/zh-cn/manual/install.html)，手动跑一次任务确认正常。

1. [下载最新版 Windows ZIP](https://github.com/darkbrommd/MAA-Agent/releases/latest)，完整解压到常用文件夹。
2. 双击 `MAA-Agent.exe`。使用发布包无需安装 Python。
3. 跟随首次运行向导选择 MAA 文件夹。默认配置一个 MAA，可添加第二个。需要 iPhone 通知时可在这里配置 Bark。

管理器默认会自动启动后台 Agent。也可以从左侧进入「总览」，点击「启动 Agent」手动启动。

## 文档与支持

- [完整中文说明](docs/README_FULL.md) · [操作手册](docs/GUI_AND_OPERATIONS.md) · [部署与迁移](docs/README_DEPLOY.md)
- [常见问题](docs/README_FULL.md#常见问题) · [反馈问题](https://github.com/darkbrommd/MAA-Agent/issues) · [English](docs/README_EN.md)

## 作者与致谢

作者 [Taylor Yu](https://github.com/darkbrommd)<br>图标原作者 **kataokasan**（Pixiv ID **84325201**）。
