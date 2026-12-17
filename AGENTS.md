# MAA Agent 开发指南

MAA Agent 是一个 Windows 桌面工具，用来查看 MAA 的计划任务、资源占用和官网公告，并在需要时通过 Bark 提醒用户。默认管理一个 MAA，也支持可选的第二个实例。

## 接手项目时先读这里

新窗口、换人或上下文压缩后，先核对工作目录和当前版本。先读完本文件，如果本机有 `docs/internal/AGENTS.local.md`，接着读顶部交接说明，按索引读相关章节。该文件仅供本机使用，不提交或打包。无需通读历史对话。动手前用一句话说明本次适用的具体约束和验证方法。遇到记录与现场不符，先核实并标明差异，不凭记忆覆盖现状。

可复制给其他 AI 的提示词：

> 接手 MAA Agent 时，请先读仓库根目录 AGENTS.md，再按 docs/internal/AGENTS.local.md（如有）的索引查本次涉及的规则、现状和历史教训。先说明你要保护的行为、怎么验证，再按用户授权工作。只讨论时不要实施。交付前同步重要决定、行为变化和防复发检查，明确哪些已验证、哪些仍待确认。不要依赖我重述上次对话。

## 开始修改前

1. 运行 `git status --short`，了解并保留工作区中已有的改动。
2. 阅读相关模块和测试；历史日志只在排查问题时查看。
3. 如果用户只要求分析或评审，先给出结论，不修改代码。
4. 将改动控制在任务范围内；行为变化应同时更新测试和相关文档。

## 项目结构

| 路径 | 作用 |
|---|---|
| `app/` | Agent、默认的 PySide6 2.0 GUI，以及保留用于回退的旧 Tk GUI。 |
| `tools/windows/` | Windows 辅助入口；根目录只保留日常启动器。 |
| `tests/` | 自动回归测试。 |
| `docs/` | 部署、操作、测试和历史说明。 |
| `config/` | 可提交的配置模板，以及不入 Git 的本机配置。 |
| `requirements/` | 源码运行所需的依赖清单。 |
| `metadata/` | 稳定版本号等发布元数据。 |
| `scripts/build_exe.ps1` | 使用 PyInstaller 生成带图标和版本信息的单文件 `MAA-Agent.exe`。 |

Agent 是后台监控主体，GUI 是控制和观察界面。隐藏或关闭 GUI 不等于停止 Agent。

## 需要保持的行为

### 任务与提醒

- 明确的任务链终态失败需要提醒。证据不足时按失败处理，避免把真实失败静默掉。
- `SubTaskError` 通常是可恢复的内部重试；先等待所属任务链终态，再决定是否提醒。
- `TaskChainError` 和非收尾任务的 `TaskChainStopped` 属于失败信号。明确失败只有在同一任务链随后报告 `TaskChainCompleted` 时才视为恢复。
- `OfflineConfirm` 只有在 callback 确认进入该节点，或出现明确登录失败并以失败终态结束时，才作为掉线证据。
- 同一批失败可以合并和冷却通知，但各任务的失败状态仍需保留。
- 修改这些规则时，先阅读 `tests/test_revision2.py`，并为新行为补充回归用例。

### 界面与时间轴

- 周期刷新应保留当前页面、滚动位置、分栏比例和已经呈现的数据，避免整块闪烁或重建。
- 时间轴按需加载并设置边界与防重入；滚轮只作用于指针所在的可滚动区域。
- 设置页在小窗口下仍应能滚动到全部选项和按钮。
- 时间轴上的跳过或改时只改变 Agent 的监督预期，不修改 MAA 自己的定时器。
- 官网或配置中的 `24:00` 需要规范化为次日 `00:00`。

### 配置与本地状态

- 默认配置一个 MAA；菜单、托盘、设置和通知测试都要能处理没有 MAA2 的情况。
- 新版生产配置来自 `config/config.json`；升级用户原有的根目录 `config.json` 仍受支持。首次运行向导只在两处均无配置时启动，不覆盖已有配置。
- AI 日报使用 OpenAI Chat Completions 兼容接口；`ai_*` 是当前配置名，旧版供应商专用键仍作为只读回退，避免升级后失效。
- `state/` 中的 offset、计划状态、资源历史和通知队列需要兼容 Agent 重启；写入状态时优先沿用“临时文件 + replace”的原子方式。
- 不同安装目录的配置、`state/` 和 `logs/` 不应混用。

## 隐私与安全

- `config/config.json`（及旧版根目录 `config.json`）、`.venv/`、`state/`、`logs/`、`backups/` 和 `disabled_alerts/` 都是本机数据，不进入版本库或 Release。
- Bark Key、AI API Key、GitHub token、真实日志和用户的本机路径不要写入受跟踪文件、测试样例或提交信息。
- 示例配置使用明显占位符；日志和异常中不要输出密钥值。
- 不改动用户的 VPN、代理、DNS、TUN、防火墙或其他系统网络设置。连接失败时保留现场并报告结果。
- 停止进程前使用 `app/agent_runtime.py` / `app/stop_agent.py` 的身份校验，避免根据模糊命令行误伤其他 Python 进程。

## 实现习惯

- 目标环境是 Windows 10/11 和 Python 3.11+。
- 默认桌面入口是 PySide6 2.0 GUI；旧 Tk 界面仅作为回退，可通过 `launcher.py --gui-v1` 或 `MAA_AGENT_GUI=v1` 打开。
- 后台 `--maa-agent-background` 分支必须保持零 PySide6 导入，不能因为默认界面切换而增加 Agent 内存。
- 优先做边界清楚的小修改。需要重构时，先用测试固定现有行为。
- 保持现有用户配置向后兼容；新增配置应提供安全、可理解的默认值。
- 面向用户的文字尽量直接说明“发生了什么、会做什么”，少使用内部函数名和防御性话术。

## 验证

相关修改先运行对应测试，合并或发布前运行完整测试：

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests
.\.venv\Scripts\python.exe -m compileall -q .
```

测试分工：

| 文件 | 主要覆盖 |
|---|---|
| `tests/test_revision2.py` | Agent 生命周期、日志终态、提醒、计划、资源与队列。 |
| `tests/test_v2_features.py` | GUI 格式、公告时间、首次配置和公开发布元数据。 |
| `tests/test_gui_widgets.py` | 自定义 Tk 控件、颜色和滚轮。 |
| `tests/test_news_center.py` | 公告缓存、增量读取、正文清理和维护监督。 |
| `tests/test_z_gui_v2.py` | PySide6 Model/View、主题、懒加载、状态保留、离屏渲染与后台零导入。 |
| `tests/test_z_resource_service.py` | 资源历史防抖、请求版本、签名缓存、LRU 与相邻日期预取。 |

`tools/windows/test_all_notifications.bat` 和 `tools/diagnostics/test_bark.py` 会真实发送 Bark；`tools/diagnostics/test_ai.py` 会访问外部 AI API。它们只在明确需要验证对应通道时运行，不属于普通回归测试。

## 如何保持交接文档简短

- 重要决定写清原因、影响和验证方法。行为变化就地更新对应手册与测试，版本差异写进发布说明。未实施的建议明确标为待确认。
- 开发或交付流程出错且可能重犯时，在对应规则下保留一条教训和一项可执行检查。例如曾经代码已合入，首页却仍提供旧版。发布验收必须从首页下载入口反查实际版本和附件。
- 日常运行故障、机器路径、现场证据留在本机记录。只把通用结论写进公开指南。修改已有规则优先于追加，同一规则只维护一处。收尾时检查本次新增信息能否从入口找到。

## 文档、提交与发布

- 用户操作变化同步更新根目录简明 `README.md`、`docs/README_EN.md` 或 `docs/` 中对应页面。
- 保持提交聚焦，并在交付说明中列出验证结果。
- 人类贡献流程见 `docs/CONTRIBUTING.md`。
- `metadata/VERSION` 是稳定版本号的唯一来源，使用 `MAJOR.MINOR.PATCH`。
- 发布版本时同步更新中英文 README、`docs/RELEASE_NOTES_vX.Y.Z.md`、Git 标签和 GitHub Release，并上传 ZIP 与 SHA-256。
- `.github/workflows/ci.yml` 是远端 Windows 测试与构建基线；`.github/workflows/release.yml` 是正式发布入口，版本输入必须与 `metadata/VERSION` 和 Release Notes 一致。
- 已发布的标签保持不动；修复已经发布的内容时创建新版本。

### 用户可见改动的交付标准

**强制同步发布。** 每轮合入 `main` 的用户可见改动（包括新功能、修复、界面、通知、默认配置和打包变化）必须在同一轮交付中同步发布正式 GitHub Release。普通用户必须能从首页「下载最新版」取得包含本轮改动、解压即可运行的 Windows 包。只更新源码、CI 构建产物或本机 EXE 均不算完成。漏发、错发或下载入口仍指向旧版，按重大交付事故处理，优先补发并记录原因。

1. 发布前核对上个正式标签以来的全部用户可见变化，递增版本，更新双语主页、完整说明和发布说明，运行完整回归并核对远端提交。
2. 通过 `release.yml` 发布新标签。核对标签指向预期提交，`releases/latest` 指向该正式版，非草稿、非预发布，Windows ZIP 内包含 `MAA-Agent.exe`，ZIP 和 SHA-256 文件均已上传且摘要一致。
3. 在开发记录和交付报告中列出提交、版本、下载入口及验证结果。发布失败或验证受阻时明确写出缺口，保留待办并优先补齐，禁止要求用户自行编译。同步完成后再进行用户授权的本机替换。
4. 纯文档、测试或不影响分发内容的内部维护无需单独发版。用户明确要求暂缓发布时遵从指示，记录未发布范围。
