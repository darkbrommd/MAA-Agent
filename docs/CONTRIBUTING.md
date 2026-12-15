# 参与 MAA Agent 开发

感谢你愿意改进 MAA Agent。小型修复、文档补充、测试和界面改进都很欢迎。

## 准备环境

- Windows 10/11
- Python 3.11 或更高版本
- 已安装并能独立运行的 MAA（涉及运行联调时）

克隆仓库后，可以直接双击 `MAA-Agent-GUI.bat` 创建本地环境，也可以手动执行：

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements\gui.txt
```

复制 `config\config.example.json` 为 `config\config.json` 只用于本机运行。请不要提交本机配置、密钥、日志或状态目录。

## 建议流程

1. 从最新的 `main` 创建分支。
2. 先阅读 `AGENTS.md` 中与修改相关的行为约定。
3. 保持改动聚焦，并为行为修复或新功能补充测试。
4. 更新会受影响的 README 或 `docs/` 页面。
5. 提交 Pull Request，说明改动目的、验证方式和用户可见影响。

Push 和 Pull Request 会触发 GitHub Actions，在 Windows 上分别使用 Python 3.11 与 3.14 运行编译和回归测试。正式版本由维护者在 Actions 页面手动运行 `Release` 工作流；工作流会核对 `metadata/VERSION`、Release Notes、测试、构建产物和 SHA-256。

## 验证

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests
.\.venv\Scripts\python.exe -m compileall -q .
```

普通回归测试不会发送 Bark。以下入口具有外部影响，请仅在确实需要时使用：

- `tools/windows/test_all_notifications.bat` 和 `tools/diagnostics/test_bark.py`：发送真实 Bark 通知；
- `tools/diagnostics/test_ai.py`：访问并消耗外部 AI API；
- `tools/windows/emergency_stop_agent.bat`：停止本目录中经过身份校验的 Agent。

## 提交内容

- 不提交 `config.json`、`.venv/`、`state/`、`logs/`、`backups/` 或真实密钥。
- 示例路径和凭据使用明显占位符。
- 用户界面文字优先使用清楚、日常的表达；技术细节放在日志或开发文档中。
- 如果修改任务终态、提醒、时间轴或进程停止逻辑，请在 Pull Request 中明确列出相应测试。

## 版本与发布

维护者以 `metadata/VERSION` 为版本来源。正式发布还需要对应 Release Notes、Git 标签、GitHub Release、ZIP 和 SHA-256；普通 Pull Request 不需要自行创建版本标签。

如果发现安全问题或意外包含敏感信息，请先联系维护者，不要在公开 Issue 中粘贴密钥、真实配置或完整日志。

### 用户可见改动的交付标准

**强制同步发布。** 每轮合入 `main` 的用户可见改动（包括新功能、修复、界面、通知、默认配置和打包变化）必须在同一轮交付中同步发布正式 GitHub Release。普通用户必须能从首页「下载最新版」取得包含本轮改动、解压即可运行的 Windows 包。只更新源码、CI 构建产物或本机 EXE 均不算完成。漏发、错发或下载入口仍指向旧版，按重大交付事故处理，优先补发并记录原因。

1. 发布前核对上个正式标签以来的全部用户可见变化，递增版本，更新双语主页、完整说明和发布说明，运行完整回归并核对远端提交。
2. 通过 `release.yml` 发布新标签。核对标签指向预期提交，`releases/latest` 指向该正式版，非草稿、非预发布，Windows ZIP 内包含 `MAA-Agent.exe`，ZIP 和 SHA-256 文件均已上传且摘要一致。
3. 在开发记录和交付报告中列出提交、版本、下载入口及验证结果。发布失败或验证受阻时明确写出缺口，保留待办并优先补齐，禁止要求用户自行编译。同步完成后再进行用户授权的本机替换。
4. 纯文档、测试或不影响分发内容的内部维护无需单独发版。用户明确要求暂缓发布时遵从指示，记录未发布范围。
