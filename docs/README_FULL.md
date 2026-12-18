<div align="center">
  <img src="../assets/app_icon.png" width="128" alt="MAA Agent 图标">
  <h1>MAA Agent</h1>
  <p>专为 MAA 长期无人值守运行设计的 Windows 监控助手</p>

  [![Release](https://img.shields.io/github/v/release/darkbrommd/MAA-Agent?display_name=tag&style=flat-square)](https://github.com/darkbrommd/MAA-Agent/releases/latest)
  [![CI](https://github.com/darkbrommd/MAA-Agent/actions/workflows/ci.yml/badge.svg)](https://github.com/darkbrommd/MAA-Agent/actions/workflows/ci.yml)
  [![Windows](https://img.shields.io/badge/Windows-10%20%7C%2011-0078D4?style=flat-square&logo=windows)](https://github.com/darkbrommd/MAA-Agent/releases/latest)
  [![Tests](https://img.shields.io/badge/tests-passing-2ea44f?style=flat-square)](#开发与测试)

  [下载最新版](https://github.com/darkbrommd/MAA-Agent/releases/latest) · [MAA 官网](https://maa.plus/) · [MAA 安装说明](https://docs.maa.plus/zh-cn/manual/install.html) · [项目首页](../README.md) · [English](README_EN.md)
</div>

---

MAA Agent 持续检查 MAA 有没有按计划开跑和完成任务，并在同一个窗口展示任务状态、资源趋势、官网公告和最近日志。Agent 在本地生成基础日报。配置 Bark 后，可将异常提醒和日报推送到 iPhone。接入兼容 AI 服务并启用分析后，默认在有未解决异常或资源压力持续达到设定条件时，为日报补充分析和建议。

默认管理 **一个 MAA**，大多数用户跟着首次向导选择 MAA 文件夹即可。如果你同时运行两个 MAA，也可以在向导中选择双实例。

> MAA Agent 是独立的配套工具，不属于 MAA 官方。开始前，请先从 [MAA 官网](https://maa.plus/) 下载 MAA，并按 [安装说明](https://docs.maa.plus/zh-cn/manual/install.html) 完成配置。

## 它能做什么

| | 功能 | 说明 |
|---|---|---|
| 🗓️ | 看日程 | 集中查看接下来要运行的任务，以及运行中、完成或失败的状态。 |
| 🔔 | 发提醒 | MAA 没有运行、任务没有按时开始或电脑资源不足时，通过 Bark 提醒。 |
| 📊 | 看资源 | 查看 CPU 和内存历史趋势及内存过高记录，监控磁盘可用空间，并可调整内存报警阈值和资源白名单。 |
| 📝 | 自动日报与 AI 分析 | 每天汇总计划任务、资源趋势和待处理异常。接入兼容 AI 服务后，会在出现值得关注的问题或资源压力时自动生成分析，给出结论和建议；配置 Bark 后，日报会把这些内容推送到手机。 |
| 📰 | 看公告 | 增量读取明日方舟国服官网公告。默认对新识别的维护时段内的计划跳过漏跑提醒。 |
| 🧰 | 管理运行 | 从桌面窗口或托盘启动、停止和查看 Agent，也支持一个或两个 MAA。 |

## 四步开始使用

1. **先准备好 MAA。** [安装 MAA](https://docs.maa.plus/zh-cn/manual/install.html)，完成基础配置，并手动运行一次确认正常。
2. **下载 MAA Agent。** 从 [Releases](https://github.com/darkbrommd/MAA-Agent/releases/latest) 下载最新版 ZIP，完整解压到固定文件夹，例如 `D:\MAA-Agent`。
3. **双击 `MAA-Agent.exe`。** 不需要安装 Python；第一次运行会直接打开配置向导。
4. **跟着向导完成设置。** 选择一个或两个 MAA、指定 MAA 文件夹；想收手机提醒就填写 Bark Key，不需要可以跳过。

配置完成后会进入主界面，管理器默认会自动启动后台 Agent。也可以在「总览」点击「启动 Agent」手动启动。以后仍然双击 `MAA-Agent.exe`，也可以在设置中创建快捷方式和开机启动。同一个 EXE 也负责运行后台 Agent。

### 源码/BAT 备用方式

如果 EXE 无法使用，或需要从源码排查问题，可以双击 `MAA-Agent-GUI.bat`。这种方式需要 Windows 10/11 和 Python 3.11 或更高版本；BAT 会自动创建 `.venv` 并安装依赖。

仍想手动配置时，可按下面的兼容流程操作：

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements\gui.txt
Copy-Item config\config.example.json config\config.json
```

编辑 `config\config.json` 后再次打开 `MAA-Agent-GUI.bat`。旧版本根目录中的 `config.json` 仍可继续使用，不会重新进入向导。

## 日常使用

- 主界面显示 MAA/MuMu 状态、未来计划、最近事件和资源趋势。
- “日程时间轴”可以为某一次运行设置跳过或改时；它只改变提醒预期，不会修改 MAA 自己的定时器。
- “设置”可调整开机启动、深色模式、实例别名、程序路径、Bark/AI 接口、内存报警阈值和资源白名单。
- “通知测试”可以确认 Bark 与各项提醒是否正常，不会关闭或修改 MAA。
- 关闭窗口后可以留在系统托盘，后台 Agent 会继续运行。

更完整的操作说明见 [`GUI_AND_OPERATIONS.md`](GUI_AND_OPERATIONS.md)，迁移说明见 [`README_DEPLOY.md`](README_DEPLOY.md)。

## 项目结构

| 路径 | 作用 |
|---|---|
| [`app/`](../app/) | Agent、桌面界面、首次配置、日程、资源和公告等程序源码。 |
| `tools/windows/` | 首次安装、启停、测试等 Windows 辅助入口。 |
| `tools/diagnostics/` | 会访问真实 Bark 或外部 AI API 的手动诊断工具。 |
| `config/config.example.json` | 默认单实例配置模板；手动配置时复制为 `config/config.json`。 |
| `tests/` | 自动回归测试。 |

本机的 `config.json`、密钥、日志、运行状态、备份和虚拟环境不会进入 Git 或 Release 包。

## 可选功能

- **第二个 MAA：** 首次向导中选择“两个”，或之后在完整配置中添加 MAA2。
- **Bark：** iPhone 手机提醒，可在首次向导跳过，之后再到设置中补充。
- **AI 日报分析：** 默认关闭。支持 OpenAI Chat Completions 兼容接口，在“设置”中填写 API 地址、模型和 API Key 即可。地址留空时使用 OpenAI SDK 默认接口；启用后默认只在出现未解决异常，或内存、CPU 长时间偏高时调用，每天最多一次。
- **资源白名单：** 在设置页选择可执行文件。勾选的程序会被视为预期重负载，避免普通持续高内存提醒；可用内存达到严重条件时仍会报警。
- **外部 heartbeat：** 用于覆盖整机断电或完全断网等本机无法发送提醒的情况，默认不配置。

## 常见问题

| 情况 | 怎么查 |
| --- | --- |
| 首次运行找不到 MAA | 确认所选文件夹直接包含 `MAA.exe`，并先独立运行 MAA 一次。 |
| Windows 提示 EXE 来源未知 | 核对下载来源与对应 Release 的 SHA-256 文件。 |
| BAT 安装失败 | 确认 Python 3.11 或更高版本已加入 PATH，再打开 BAT。 |
| 调整 MAA 定时后仍显示旧时间 | 刷新管理器，让它重新读取 MAA 配置。只想临时调整一次监控时间时，可用日程管理的「修改时间」。 |
| 收不到提醒或日报 | 确认 Bark 已启用且 Key 正确，用「通知测试」验证。收不到日报时，再检查日报开关和时间设置。 |
| 关闭管理器后 Agent 仍在运行 | 如需停止监控，请在管理器或托盘中选择「停止 Agent」。 |

## 计划与模拟器提醒

- 如果 Agent 在计划时间前看到你取消勾选 MAA 定时器，到点后再勾回去，当天这次不会补报漏跑。提前勾回仍会检查，次日正常监督。请让 Agent 有时间读取设置。
- 开启进程提醒后，Agent 检测到 MuMu 运行过，随后所有受监测的模拟器设备持续退出（默认 3 分钟），就会提醒一次。手动退出也会提醒，重新运行后再次监测，重复通知遵循现有冷却设置。后台管理器和服务不算运行中的设备。

## 定时任务漏跑提醒

如果你在 Agent 里勾选了「理智作战日常」，却忘了在 MAA 里勾选，定时任务正常结束后，Agent 会按当天的周计划检查并提醒你。手动补跑和已跳过监督的计划不参与这项检查。

MAA 短时间写入大量日志时，Agent 会按顺序分批读取。若任务完成记录仍对不上，Agent 会在 `logs/decision.log` 里记录缺少或多出的任务编号，方便排查。

## 程序意外退出提醒

请把 `MAA-Watchdog.exe` 与 `MAA-Agent.exe` 放在同一文件夹。正常打开管理器即可，总览中，Agent 右边的「守护中」表示保护正常。守护停止时，点击「启动守护」即可恢复，无需重启 Agent。若显示「守护已关闭」，点击可前往设置。开启 Bark 后，管理器或后台意外退出、后台连续多轮没有响应（默认约 5 分钟）时可收到提醒。守护不会重启程序。电脑断电、网络中断或所有进程同时被结束时，提醒可能无法送达。

只退出管理器，后台仍受保护。只停止后台，守护会留意管理器。两者都关闭后，守护发送完最后的提醒就退出，网络超时也会退出。后台发现守护启动失败或明确崩溃时，会通过 Bark 提醒一次。无法区分手动结束和系统终止时，只显示当前状态，不自动重启。要暂停本次守护，可在任务管理器结束 `MAA-Watchdog.exe`。要长期关闭或重新开启，请到「设置 → 常规与程序 → 程序意外退出时提醒我」。

## 开发与测试

打包需要 Visual Studio x64 C++ 工具和 Windows SDK。构建脚本会编译守护程序，并用临时目录和本地 HTTP 接口测试。运行发布包无需安装开发工具。

当前稳定版本为 **v2.4.1**，版本号以 [`metadata/VERSION`](../metadata/VERSION) 为准。

```powershell
.\.venv\Scripts\python.exe -m compileall -q .
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

贡献代码请先阅读 [`CONTRIBUTING.md`](CONTRIBUTING.md)；AI 助手和维护者另见 [`AGENTS.md`](../AGENTS.md)，安全问题见 [`SECURITY.md`](SECURITY.md)。发布包由 `scripts\build_release.ps1` 生成。

GitHub Actions 会在 Push 和 Pull Request 上使用 Windows + Python 3.11/3.14 运行测试；`Release` 工作流可在 Actions 页面手动输入版本号，完成测试、构建、SHA-256、来源证明和 GitHub Release 发布。

## 作者与致谢

作者：[Taylor Yu](https://github.com/darkbrommd)

感谢应用图标原作者 **kataokasan**（Pixiv ID：**84325201**）。
