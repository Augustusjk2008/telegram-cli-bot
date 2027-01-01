<p align="center">
  <img src="front/public/assets/app-logo.svg" width="112" alt="Orbit Safe Claw Logo">
</p>

<p align="center">
  <strong>简体中文</strong> · <a href="README.en.md">English</a>
</p>

<h1 align="center">Orbit Safe Claw</h1>

<p align="center">
  <strong>在浏览器中统一操控 Codex、Claude、Antigravity、DeepSeek Harness、OpenCode 的多工作区 AI 开发控制台。</strong>
</p>

<p align="center">
  Chat · Files · Git · Terminal · Debug · Plugins · Multi-agent Cluster
</p>

<p align="center">
  <a href="#快速开始">快速开始</a> ·
  <a href="https://github.com/Augustusjk2008/telegram-cli-bot/releases/latest">下载最新版</a> ·
  <a href="#功能导览">功能导览</a> ·
  <a href="#高级配置">高级配置</a> ·
  <a href="#开源协议品牌与贡献">开源协议</a> ·
  <a href="https://github.com/Augustusjk2008/telegram-cli-bot/issues">反馈问题</a>
</p>

<p align="center">
  <a href="https://github.com/Augustusjk2008/telegram-cli-bot/releases/latest"><img src="https://img.shields.io/github/v/release/Augustusjk2008/telegram-cli-bot?display_name=tag&amp;sort=semver&amp;style=flat-square&amp;color=5865f2" alt="Latest Release"></a>
  <img src="https://img.shields.io/badge/platform-Windows%20%7C%20Linux%20%7C%20macOS-20b8cd?style=flat-square" alt="Supported Platforms">
  <img src="https://img.shields.io/badge/Python-3.10%2B-3776ab?style=flat-square&amp;logo=python&amp;logoColor=white" alt="Python 3.10+">
  <img src="https://img.shields.io/badge/self--hosted-local--first-16a085?style=flat-square" alt="Self-hosted and local-first">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-Apache--2.0-3b82f6?style=flat-square" alt="Apache License 2.0"></a>
</p>

> [!NOTE]
> Orbit Safe Claw 把本机 AI CLI、工作区和开发工具接入一个可远程访问的 Web 工作台，让多个仓库、Bot、会话和子 Agent 统一管理。模型服务及其认证由所选 CLI 配置提供，可在[智能体接入](#智能体接入)页面设置。

## 一眼看懂

```mermaid
flowchart LR
    Browser["🖥️ 浏览器 / 移动端"] --> Orbit["Orbit Safe Claw"]
    Orbit --> Agents["🤖 Codex · Claude · Antigravity · DeepSeek · OpenCode"]
    Orbit --> Workbench["💻 Chat · Files · Git · Terminal · Debug"]
    Orbit --> Cluster["🧭 子 Agent · Cluster"]
    Orbit --> Extend["🧩 Plugins · Admin"]

    classDef orbit fill:#11162c,stroke:#49d8ff,color:#ffffff,stroke-width:2px;
    classDef node fill:#f5f8ff,stroke:#6a79ff,color:#172033;
    class Orbit orbit;
    class Browser,Agents,Workbench,Cluster,Extend node;
```

<table>
  <tr>
    <td width="33%" valign="top"><strong>🤖 多 Bot 与多会话</strong><br><br>每个 Bot 绑定自己的 CLI、工作目录、执行模式和会话；Agent 作用域相互隔离，获准访问同一 Bot 的 Web 账号共享对话。</td>
    <td width="33%" valign="top"><strong>🧰 一体化开发工作台</strong><br><br>在同一页面完成聊天、文件编辑、Git、终端、调试和插件预览，减少窗口与上下文切换。</td>
    <td width="33%" valign="top"><strong>🧭 子 Agent 与集群</strong><br><br>通过子 Agent、路由和集群模式拆分审查、实现与验证任务，并统一回收结果。</td>
  </tr>
  <tr>
    <td valign="top"><strong>⚡ CLI 执行</strong><br><br>Codex、Claude、Antigravity、DeepSeek Harness 和 OpenCode 使用 CLI 流，保留工具调用、执行过程和上下文用量。</td>
    <td valign="top"><strong>🧩 可扩展插件运行时</strong><br><br>通过 <code>plugin.json</code> 扩展文件视图、配置页和后台进程，支持重型 session 视图。</td>
    <td valign="top"><strong>🔒 本地优先、自主管理</strong><br><br>工作区、会话、配置和运行数据保留在自己的设备上，并提供用户权限、公告和更新管理。</td>
  </tr>
</table>

## 快速开始

### Windows：推荐使用绿色版

> [!TIP]
> Windows 绿色版内置 Python、Node.js、Git 和前端产物；解压即可启动。Codex、Claude、Antigravity、DeepSeek Harness 和 OpenCode 不在包内，启动后在「管理中心 → [智能体接入](#智能体接入)」中安装和登录；本机已有的 CLI 可以直接使用。

1. 在 [GitHub Releases](https://github.com/Augustusjk2008/telegram-cli-bot/releases) 中选择最近提供 Windows 包的版本。
2. 下载 `orbit-safe-claw-windows-x64-<version>.zip` 并解压到可写目录。
3. 双击 `start.bat`，或在终端执行：

   ```powershell
   .\start.bat
   ```

4. 按控制台输出打开 Web 地址，默认为 `http://127.0.0.1:8765`。直接从本机回环地址访问可使用本地管理员身份，在 Admin Center 创建注册码或指定唯一的管理员账号。登录页使用用户名和密码，注册需要注册码，也提供 guest 只读入口。生成注册码时选择注册者获得的账号能力和可操作 Bot，注册后立即生效，无需再单独授权；生成后提供的注册链接会自动填入注册码。

需要传统安装流程时，下载 `orbit-safe-claw-windows-x64-installer-<version>.zip`，解压后运行 `install.bat`。安装过程中可传入 `-AdminUsername <用户名>`，安装器会交互式创建管理员账号；非交互安装同时传入 `-AdminPassword <密码>`。

### Linux x64 离线绿色版

从 Linux 版本的 Release 下载 `orbit-safe-claw-linux-x64-portable-<version>.tgz` 和对应的 `.sha256`。此版本面向 Ubuntu 24.04 x86-64（glibc），内置 Python、后端依赖、Node.js/npm、Git 和与 Windows 绿色版相同的 Web 界面。

```bash
version="<version>"  # 替换为下载的版本号
archive="orbit-safe-claw-linux-x64-portable-${version}.tgz"
sha256sum -c "${archive}.sha256"
mkdir -p orbit-safe-claw
tar -xzf "$archive" -C orbit-safe-claw
cd orbit-safe-claw
bash start.sh
```

在本机浏览器打开 `http://127.0.0.1:8765`。首次启动支持断网和普通用户权限；AI CLI 在联网后从「[智能体接入](#智能体接入)」安装，或使用本机已有的。绿色版更新使用 `.tgz`，Linux 源码安装使用 `.tar.gz`。

### Linux / macOS 源码安装包

| 平台 | 安装方式 |
|---|---|
| Linux x64 | 下载 `orbit-safe-claw-linux-x64-<version>.tar.gz`，解压后运行 `bash install.sh` |
| macOS | 下载 `orbit-safe-claw-macos-universal-<version>.tar.gz`，解压后运行 `bash install.sh` |

推荐解压到独立目录：

```bash
mkdir orbit-safe-claw
tar -xzf orbit-safe-claw-<platform>-<version>.tar.gz -C orbit-safe-claw
cd orbit-safe-claw
bash install.sh
bash start.sh
```

安装时创建管理员账号：

```bash
bash install.sh --admin-username admin
```

安装器会交互式读取密码。非交互安装可同时传入 `--admin-password <密码>`，或设置 `TCB_ADMIN_USERNAME` / `TCB_ADMIN_PASSWORD`。

Linux/macOS 源码安装需要 Python 3.10+、Git 和 Node.js 22.13+。安装器会检查这些运行时版本。

源码版 `start.bat`、`start.ps1` 和 `start.sh` 启动时直接使用现有的前端产物，不会自动重建前端。修改前端后请在 `front` 目录手动运行 `npm run build` 再重启服务，或在 Admin Center 选择“重启并重建前端”（见[管理与扩展](#管理与扩展)）。

### 交互启动与后台服务

默认 start.bat / start.ps1 保留托盘和浏览器行为；python -m bot 仍可直接运行。需要无人值守运行时，Windows 使用任务计划程序：

    powershell -ExecutionPolicy Bypass -File .\scripts\install-service.ps1 -Repository $PWD -User "$env:USERDOMAIN\$env:USERNAME" -WhatIf
    powershell -ExecutionPolicy Bypass -File .\scripts\install-service.ps1 -Repository $PWD -User "$env:USERDOMAIN\$env:USERNAME"
    powershell -ExecutionPolicy Bypass -File .\scripts\service-status.ps1 -Repository $PWD
    powershell -ExecutionPolicy Bypass -File .\scripts\uninstall-service.ps1 -Repository $PWD -WhatIf
    powershell -ExecutionPolicy Bypass -File .\scripts\uninstall-service.ps1 -Repository $PWD

任务以拥有所用 AI CLI 和消息网关凭据的用户运行；LocalSystem 不是默认账户。任务调用 start.ps1 -ServiceProcess -Mode service，同一任务名使用 IgnoreNew，并在崩溃后有限次数重试。服务模式默认不会打开浏览器，也不会阻止系统睡眠；需要时显式设置 WEB_AUTO_OPEN_BROWSER=true 或 TCB_KEEP_AWAKE=true。TCB_SERVICE_LOG_ENABLED=true 可启用轮转服务日志；默认位置是运行数据目录 logs/orbit-safe-claw-service.log，也可用 TCB_SERVICE_LOG_PATH 指定外部路径。

Linux 安装阶段会根据当前 checkout 路径和执行账户，自动生成并安装 `/etc/systemd/system/orbit-safe-claw.service`；它通过 `start.sh` 和同一个 `scripts/update_runner.py` 运行，不要另起 watchdog。安装脚本只写入 unit，不会自动启动服务；`--check-only` 不会写入。若需要手动维护 unit，再把 `User`、`Group`、`WorkingDirectory` 和 `ExecStart` 改为目标用户及 checkout 路径：

    sudo systemd-analyze verify /etc/systemd/system/orbit-safe-claw.service
    sudo systemctl daemon-reload
    sudo systemctl enable --now orbit-safe-claw.service

服务入口等待 network-online.target，使用 KillMode=control-group，并把退出 78 标记为需要恢复，避免自动重启循环。/api/health 的 ok 表示进程存活，ready 和 readiness 表示迁移、Web 和前端资源均可用；健康响应继续保留更新任务身份字段，更新探针必须提供临时令牌才会看到令牌值。退出码 0 是人工停止，75 请求普通重启，76 交接已确认的更新，78 保留恢复现场并等待人工处理。崩溃或强制停止时，内存中的 CLI、隧道、终端和 Agent 进程会被宿主进程树一起清理；已持久化的聊天历史仍可在下次启动后使用。

unit 中的 `Delegate=cpu memory pids` 和 `DelegateSubgroup=host`（systemd 254 及以上）让每个智能体和 Web 终端各有自己的资源上限，失控的命令只会停掉自己，不会拖垮整个服务。单个智能体最多使用服务上限的一半进程和三分之二内存，所有智能体合计不超过八分之七；服务上限由 unit 的 `TasksMax` 和 `MemoryMax` 决定，未设 `MemoryMax` 时按物理内存计算。安装脚本会沿用已有的 unit，旧安装需要手动加入这两行并重启服务。`systemctl status orbit-safe-claw` 会按智能体列出进程。

服务日志按大小轮转，并过滤授权头、Token、API key、密码和凭据。更新日志保存在对应的更新任务目录中，随该目录一起清理。

<details>
<summary><strong>从源码快照安装</strong></summary>

Windows：

```powershell
$zip="$env:TEMP\orbit-safe-claw.zip"
Invoke-WebRequest "https://github.com/Augustusjk2008/telegram-cli-bot/archive/refs/heads/master.zip" -OutFile $zip
Expand-Archive $zip -DestinationPath . -Force
Set-Location .\telegram-cli-bot-master
.\install.bat
```

Linux/macOS：

```bash
curl -L https://github.com/Augustusjk2008/telegram-cli-bot/archive/refs/heads/master.tar.gz \
  | tar -xz
cd telegram-cli-bot-master
bash install.sh
```

</details>

## 功能导览

### 多工作区 Agent 控制

- 主 Bot 与托管 Bot 可绑定不同仓库、CLI 和工作目录。
- Web session 按 Bot、共享用户域和 Agent 隔离；获准访问同一 Bot 的 Web 账号共享对应 Agent 对话。
- Codex（exec / app-server）、Claude、Antigravity、DeepSeek Harness 和 OpenCode 的 CLI 会话保留流式正文、状态、trace 和完成态；模型列表及参数按 CLI 类型独立保存。

### 智能体接入

管理员在「管理中心 → 智能体接入」安装智能体，并设置它们使用官方账号还是第三方供应商。左侧是账号和供应商，右侧是智能体，连线表示谁在使用谁；某个服务暂时不能用时连线断开，并写明原因，例如额度用尽、余额不足或 Key 不可用。窄屏上显示为列表。

- **安装**：本机没有的智能体显示为「未安装」，点击「安装」后选择来源。Claude Code、Codex、OpenCode 和 DeepSeek Harness 可选官方源或国内镜像（registry.npmmirror.com）；Antigravity 没有国内镜像，可选官方源或 GitHub。窗口显示每个来源从本机测得的下载速度，并默认选中明显更快的一个。智能体能够启动才算安装成功，取消或失败后不会留下装到一半的程序。Codex 和 DeepSeek Harness 需要本机有 Node.js，在 Windows 上 Claude Code 和 OpenCode 也需要；绿色版已内置。程序放在厂商安装器使用的位置或 npm 的全局目录，普通终端中同样可用；Linux 和 macOS 上需要 `~/.local/bin` 在 `PATH` 中。绿色版内置的 Node.js 只供 Orbit 使用，要在普通终端中运行上述需要它的智能体，请自行安装 Node.js。
- **官方账号**：Codex 用链接和验证码登录，在手机上也能完成；Claude 和 Antigravity 在页面内的终端运行各自的官方登录命令。
- **第三方供应商**：RNN Code、DeepSeek、智谱 GLM、Kimi、OpenRouter、OpenAI API 和 Anthropic API 只需填写 API Key，其他服务填写接口地址和 Key。Orbit 会查出它的接口、模型和能使用它的智能体，再通过真实的智能体，用价格表中最便宜的可用模型发一个短问题测试。Codex 需要 Responses 接口，Claude 需要 Anthropic 接口，OpenCode 和 DeepSeek Harness 还支持 Chat Completions 接口，Antigravity 只能使用 Google 账号。OpenCode 自己登录过同一服务，或环境变量里有它的 Key 时，会优先使用那个 Key；保存供应商时页面会说明怎样改用这里填写的。
- **默认供应商**：写入智能体自己的配置文件，因此在普通终端里启动的智能体同样使用它。没有单独选择的 Bot 随默认一起改变，OpenCode 项目自己的模型设置优先于默认。新添加的供应商只会自动成为还不能工作的智能体的默认，例如尚未登录的智能体。OpenCode 自己的配置里没有设置模型时由它自行选择：先用最近一次指定过的模型，否则通常是所有供应商里最新的模型，也可能选中刚接入的供应商；选定默认供应商后即固定。
- **单独选择**：每个 Bot 可在聊天输入框下方选择「供应商」，集群的每个档位也可以单独选择，只影响由 Orbit 启动的任务。
- **出错时**：回答因额度、余额、登录、Key 或模型失败时，消息下方给出处理按钮，例如重新登录、更换 Key 或改用另一个供应商继续。Orbit 不会自动切换供应商。
- **切换后继续对话**：Claude、OpenCode 和 DeepSeek Harness 沿用原会话。Codex 的会话不能更换供应商，Orbit 会在同一聊天中新建会话，带上已有消息和最近三次回答的执行步骤。
- **恢复**：删除供应商后恢复原来的配置，之后手动改过的其他内容保持不变；选用它的 Bot、集群档位、提交信息和翻译设置改用默认供应商；无法自动移除或恢复的设置会在页面上列出。每次改动前的配置文件备份在应用数据目录的 `agent_providers/backups/` 中。

### 无尽模式

在可继续的回答操作中选择「无尽模式」后，Orbit 会在可重试的未完成或错误结果后按配置间隔自动发送 `Continue`。遇到不可重试错误或用户终止后，自动续接会结束。

每次续接的错误和 `Continue` 事件都会写入同一个持久化 turn；重新加载历史时直接返回这条回答并保留继续次数，旧数据中的分组 turn 也会在数据库中整理。运行期间会显示执行状态和当前次数，也可以使用「终止任务」停止。默认续接间隔为 120 秒，可通过 `ENDLESS_CONTINUE_DELAY_SECONDS`（单位：秒）调整。

### 定时任务

管理员可以在 Admin Center 的「定时任务」中为 Bot 设置计划。到点后，宿主为该 Bot 的主 Agent 新建会话并发送固定指令，效果与在微信中先发 `/new` 再发消息相同：该 Bot 当前的活动会话会切换到新会话，旧历史保留。

- 触发方式支持每天或每周指定星期的固定时间、按分钟间隔（最少 5 分钟）和一次性执行，时间按所选 IANA 时区计算。
- Bot 忙碌时可以选择等待空闲（默认最多 15 分钟）或直接跳过。同一计划不会重叠运行，全局最多同时运行 2 个计划任务。
- 宿主停机期间错过的计划，在补跑窗口（默认 10 分钟）内只补跑一次，超出窗口则记为「已错过」。宿主更新、重启或迁移存储期间不会启动新运行；宿主停止时，运行中的任务记为「已中断」。
- 只有具备 `run_unsafe_cli` 能力的账号才能让计划使用不安全的 CLI 参数。每次运行前会重新校验授权账号，权限被收回后自动改用安全参数。
- 计划和运行记录保存在应用数据目录的 `scheduler/scheduler.sqlite3`。回答写入普通聊天记录，Telegram 和微信的完成广播与普通对话一致。

### SSH 远程工作区

创建智能体时选择「远程 SSH」，在连接表单选择远程系统（Linux / POSIX 或 Windows），填写 SSH 连接信息，核对首次连接的主机密钥指纹，再浏览并选择远程目录。远程设备更换后，SSH 重新登录会显示新指纹，确认后可替换原连接绑定并继续使用同一个智能体。支持聊天、文件树、UTF-8 文本读写、文件上传和下载，以及独立的 SSH 终端标签；远程主机需要 SSH/SFTP；AI CLI 在 Orbit 宿主机运行，通过 `tcb-remote` MCP 操作远程主机。

本地控制目录默认位于 `~/.tcb/orbit-safe-claw/remote-workspaces/`（遵循 `TCB_DATA_DIR`），自动生成 `AGENTS.md` 和 `CLAUDE.md`。项目文件留在远程主机；聊天工具、文件操作和终端复用 SSH 连接。Agent 可批量运行命令、读取指定行范围及精确替换文本，减少反复登录和大段内容传输。

文件面板可向远程工作区上传文件，也可重命名、复制、拖动移动和删除远程文件或文件夹。这些操作在远程主机上执行，不会覆盖已有的同名项；删除文件夹会删除其中全部内容且无法撤销，中断或超时后可能已删除一部分，请刷新后再确认。Windows 远程目录含只读内容（如 Git 对象）时，与本地一样先确认再取消只读并删除。远程工作区暂不支持压缩文件夹。聊天附件保存在本地控制目录的 `attachments/` 中，供本地 Agent 处理。

密码登录可勾选「记住密码」，连接成功后密码加密保存在应用数据目录的 `remote-ssh/` 下，并绑定该连接及已验证的主机身份，服务重启后可自动恢复连接。「SSH 重新登录」会显示密码保存状态，留空可使用已保存的密码，输入新密码可更新；取消勾选并成功连接后会清除已保存的密码。默认不保存密码；未保存的密码和私钥口令只保留在连接内存，关闭连接时清除。密码不会返回浏览器，私钥文件路径指向运行 Orbit 的电脑。文本文件上限为 2 MiB。当前远程界面不提供语言服务、插件和调试。远程目标与会话绑定，使用另一个目录时新建智能体。文件 API 限制在选定目录内，终端和命令使用 SSH 账号自身权限；CLI 的本地工具仍受其原有权限设置约束。

远程 Git 面板支持 Linux 和 Windows 上的仓库。已存在仓库时，所选远程目录必须是仓库顶层目录；空工作区可直接绑定远端并拉取仓库。Git 页面与本地使用相同的工作台入口和 API 语义，可查看状态、文件树 Git 状态、当前分支、提交图、文件差异（包括未跟踪文件），逐文件暂存、取消暂存并手动提交；也支持初始化、丢弃改动、分支创建 / 切换 / 重置、Stash 列表 / 应用 / 删除 / 弹出、Fetch、Pull、Merge、Push、远端添加 / 修改 / 移除、分支发布、Git 身份配置、提交说明生成和智能提交。Stash 创建当前通过能力矩阵标记为不可用。提交和智能提交使用远程仓库的状态与 Diff，实际 Git 操作在远程 SSH 主机执行；提交身份来自远程 Git 配置，请在远程端配置 `user.name` 和 `user.email`。

远程仓库、upstream 或 Git 凭据不可用时，操作返回诊断信息；Fetch、Pull、Merge、Push 和分支发布禁止交互式凭据提示。Pull 只做快进；本地与远端各有新提交时使用 Merge 合并 upstream，出现冲突会自动撤销本次合并并列出冲突文件，仓库保持合并前的状态。远程项目使用自身的 Git 仓库历史。

Git 必须在远程 SSH 账号的**非交互会话 PATH** 中可用；本地安装 Git 不会提供远程 Git 能力。缺少 Git 时，面板显示安装 / PATH 指引和重试入口，应用不会通过 SSH 安装软件。请按官方 [Linux 安装指引](https://git-scm.com/install/linux) 或 [Windows 安装指引](https://git-scm.com/install/windows) 准备与远程系统兼容的 Git，确认该账号通过 SSH 能执行 `git --version`，再重试。写操作超时或断线后应先刷新状态核对结果，再决定是否重试。

Windows 远程端需要启用 SSH/SFTP，并能通过 SSH 执行 `powershell.exe`（Windows PowerShell 5.1）；无需 PowerShell 7。命令与终端显式使用 Windows PowerShell，批量命令遇到失败会停止并返回退出码。Git、rg、编译器等项目工具需要在远程账号的 PATH 中。可输入 `C:\Projects\demo`、`C:/Projects/demo` 或 `/C:/Projects/demo`，浏览器统一显示 `/C:/Projects/demo`；切换盘符时直接输入另一个盘符的路径。文件 API 支持本地盘符，拒绝 UNC、设备路径、备用数据流及路径中的 junction / symlink；路径应保持所选根目录的大小写。Windows 7 长路径不在兼容范围内。

Windows 7 SP1 作为远程目标按兼容方式支持：先准备 [.NET Framework 4.5.2+ 与 WMF 5.1](https://devblogs.microsoft.com/powershell/windows-management-framework-wmf-5-1-released/)，再安装并验证适用于该机器的 [Win32-OpenSSH](https://github.com/PowerShell/Win32-OpenSSH/wiki/Install-Win32-OpenSSH)。这不表示 Orbit 宿主应用可在 Windows 7 上运行。自动化测试在 Windows PowerShell 5.1 上验证命令和文件操作；Windows 7 的具体 SSH 版本仍需实机确认连接、中文输出、终端缩放、Ctrl+C、关闭标签和超时后的进程清理。旧系统的交互终端依赖 SSH 服务的 [PTY 实现](https://github.com/PowerShell/Win32-OpenSSH/wiki/TTY-PTY-support-in-Windows-OpenSSH)。

Windows 文本保存保留 UTF-8 BOM / CRLF 和内容冲突检查，使用同目录临时文件及 .NET 文件替换，保留目标文件 ACL。文件锁定或权限不足会报错；替换失败或连接中断后可能保留 `.orbit-*.tmp` 和 `.bak` 恢复文件，错误数据中包含对应路径。先核对目标与恢复文件，再决定是否重试保存。

### Desktop Workbench

- **Chat**：CLI 对话、历史恢复、过程详情和上下文状态。过程详情把命令显示成终端，把文件修改显示成红绿差异；浏览器标签页的图标和标题会提示有智能体正在运行或已经完成。
- **Files**：文件树、编辑器、预览、多标签和语言服务导航。编辑器提供缩进参考线、顶部固定的作用域行（sticky scroll）、光标所在符号的路径导航和右键菜单；启用语言服务（`TCB_LSP_ENABLED=true`）后，C/C++（clangd）、Python（pyright）和 JS/TS 文件还有语义着色、悬停说明、诊断、补全、大纲、查找引用（`Shift+F12`）与转到定义（`F12` / `Ctrl+点击`）。语言服务找不到定义时，会列出按名称匹配的文本搜索结果并标明其并非语义分析。clangd 需要工作区根目录或常见构建目录下的 `compile_commands.json`（或根目录的 `.clangd` / `compile_flags.txt`）才能正确解析头文件；缺少时状态栏显示「默认编译参数」。
- **跟随智能体**：没有打开文件时，编辑器会打开智能体正在查看或修改的文件，滚动到对应位置并点亮改动的行，光标旁标出它的名字。点进文件或打开其他文件就停止跟随。已经打开文件时，用编辑器右上角的箭头按钮跟随；空编辑器里的「跟随智能体」开关决定是否自动开始。
- **Git** 支持查看状态、Diff 和提交历史，以及工作区操作、远端管理与 GitHub 关联。从 Git 面板或文件树打开并排 Diff，拖选代码后点击「引用到聊天」，即可把仓库相对路径、所选侧的行号和完整改动行追加到当前 Bot 的草稿。可以继续输入问题，再自行发送。
- **Terminal** 提供持久化多标签 Web 终端，每个标签使用独立的 shell 和 owner。在本地或 SSH 终端中，按住 Ctrl 并用鼠标左键点击 `src/app.ts:42:7` 可跳到第 42 行第 7 列，省略列号时定位到第 1 列。相对路径以该标签的启动目录为准，手动 `cd` 后可使用工作区内的绝对路径。
- **Debug**：面向 Python、C/C++、Godot 和通用 DAP 的调试入口。
- **Plugins** 提供 PDF、Word、PPTX、CSV、Vivado waveform 等可扩展视图。Word 预览提供左侧章节目录，可直接打开 DOCX。主机缺少 LibreOffice Writer 时，使用内置转换器预览 Word 97–2003 的 `.doc` 文件。遇到加密或不兼容的文件时，错误信息显示在该文件的预览中。
- **对话工具**：插件还可以为本地 Codex 对话提供工具，展开插件即可查看。这些工具在 Codex 沙箱之外运行，只提供给具备 `run_unsafe_cli` 能力的账号；标有「需绕过审批」的工具还要求对话开启「绕过审批和沙箱」。声明方式见[插件 SDK 模板](examples/plugins/plugin-sdk-template/README.md#tools-for-codex-chats)。
- **布局**：顶部「窗口布局」提供经典、底部通栏、四列并排、右侧堆叠预设，可拖动交换窗口位置，设置按浏览器保存。
- **使用教程**：点击桌面工作台左上角的图标，打开应用内使用教程，按章节用截图说明各项功能的用法。

已完成回答下方的「朗读回答」按钮使用浏览器语音合成，支持暂停、继续和停止，无需配置 API 密钥。朗读当前显示的回答（包括切换后的译文），跳过代码块和执行详情；同一页面只播放一条回答，切换会话或进入实时语音时停止。语音和语言支持取决于浏览器及系统，部分语音需要联网；不支持语音合成的浏览器会禁用该按钮。

### GitHub 账号与远端仓库

Git 页面「远端」分区可查看、添加、修改和移除远端，并把当前分支发布（推送并设置 upstream）到指定远端。非 Git 工作区也可输入远端地址直接绑定并拉取仓库。修改地址会同时更新 fetch 与 push 地址。新建远端只接受 https、http、ssh、git、file 地址或 `user@host:path`，地址中不能包含密码或令牌；已有地址中的凭据在界面中隐藏。

GitHub 账号按 Orbit 登录账号分别连接，可在「远端 → 关联 GitHub 仓库」或「设置 → GitHub 账号」中操作：

- **浏览器授权**：在 `.env` 或管理中心设置 `GITHUB_OAUTH_CLIENT_ID`（已勾选 Enable Device Flow 的 GitHub OAuth App 客户端 ID，无需 client secret），页面显示授权码，在 github.com 确认即可。
- **个人访问令牌**：经典令牌需要 `repo` 和 `read:org`；细粒度令牌需要目标仓库的 Contents 读写，创建仓库还需要 Administration 写权限。

连接后可在自己或所属组织下创建空仓库（默认私有，不初始化 README，以保留本地历史），也可选择已有仓库；非 Git 工作区选择已有仓库时会直接绑定并拉取；关联时可选 HTTPS 或 SSH 地址，并可在关联后直接发布当前分支。

令牌使用安装级密钥加密保存在应用数据目录的 `github/` 下，不会返回浏览器。本地工作区对 `https://github.com/` 的 Fetch、Pull、Merge、Push 和发布通过 Git 子进程环境变量使用当前账号的令牌，不出现在命令行参数中，并对该主机停用其他凭据助手和交互提示；SSH 地址继续使用本机 SSH 密钥。SSH 远程工作区的 GitHub API 操作在 Orbit 宿主执行，Git 同步仍使用远程主机自己的凭据，Orbit 不会把令牌发送到远程主机。断开账号只删除本地保存的令牌；彻底撤销请在 GitHub 设置中操作。GitHub API 请求遵循系统代理环境变量（如 `HTTPS_PROXY`），Git 同步使用 Git 自身的代理配置。

### 竖屏文件预览

竖屏版的「文件」、「聊天」和「插件」共用一个整页预览。首次点按就会占用预览位置，加载中或出错时也会保留。再次点按同一文件可回到已有预览。要打开另一个文件或插件视图，请先关闭当前预览，再点按目标。切换到其他标签后仍可回来继续查看。点「返回」或使用浏览器返回，会回到原来的目录、聊天或插件页，并保留滚动位置和聊天草稿。

本地工作区可使用已安装且有权限运行的插件。有多种打开方式时，先选择查看器再加载文件。HTML 被转换插件匹配时，也可以选择普通交互预览。SSH 工作区使用内置查看器，HTML 以静态页面展示。

竖屏版底部导航的「插件」页提供与横屏版插件侧边栏相同的功能：搜索、启用、配置、卸载和从目录安装插件，以及「插件市场」。点按一行可展开详情，并在其中修改设置或卸载插件；行内的操作（例如 Repo Outline 的「选择文件夹大纲」）会在整页预览中打开插件视图。账号没有 `run_plugins` 能力时插件页为只读；SSH 工作区不显示插件页。

### 本地 HTML 预览

从桌面工作台、聊天文件链接或移动端文件列表打开 HTML，即可预览选中的页面，也可以直接打开静态站点或 Vite 构建产物中的子页面。HTML、CSS、模块导入和本地 JavaScript 请求都可以使用 `/assets/site.css` 这样的站点根路径。页面内的相对链接仍按所在位置解析，`/contact/` 这样的目录链接会打开该目录的首页。预览支持图片、字体、JSON 请求和 hash 路由。

Orbit 从所选文件的目录逐级向上，根据页面引用的资源、首页文件以及 `dist/` 等构建目录推断站点根目录，并在本次预览期间固定使用。预览窗口的实际网址包含票据路径，直接读取 `location.pathname` 的路由需要考虑这个前缀。服务端渲染页面和未经构建的框架源码需要相应的运行环境。远程 SSH 工作区使用静态 HTML 预览。

HTML 文件上限为 1 MiB，其他单个资源上限为 16 MiB；只提供允许的 Web 资源，不开放隐藏目录、敏感配置或目录枚举。页面运行在隔离沙箱中，不能访问控制台 DOM、登录凭据或管理 API。表单可由页面脚本处理，服务端提交不开放；外部网站、开发服务器代理、热更新、持久存储和 Service Worker 不在支持范围内。

工具栏可刷新当前页、返回入口和失败重试。资源不缓存，修改文件后刷新即可看到变化。预览票据有效期为 15 分钟，关闭预览会撤销票据；过期或工作区变化后点击「重试」重新创建预览。

### 子 Agent 与集群协作

- 在本地 Bot 的 Agent 选择器中，可以新建独立 Agent 或切回已有 Agent。每个 Agent 有自己的聊天记录（历史会话）和原生 CLI 线程。手机上点聊天栏顶部的模型摘要，打开「聊天选项」即可选择 Agent、模型和思考深度。模型和思考深度列表没有「默认」项，选「自定义…」后可输入任意名称，留空表示使用 CLI 自己的默认值。有权访问该 Bot 的账号共享这些 Agent。创建时可选择本机已安装的 AI 工具，例如在同一工作区中用 Codex 实现功能，用 Claude 审查改动。Agent 选择器会显示各 Agent 使用的工具，以及「处理中」或「空闲」状态。智能体列表列出正在处理任务的主 Agent、独立 Agent 和子 Agent，多个任务并行时可分别查看。刷新页面、重启服务或更改 Bot 默认工具后，已选择工具的 Agent 仍使用原工具和原生线程。标有「Bot 默认」的主 Agent 和仅用名称创建的旧 Agent 跟随 Bot 当前的工具。每轮使用 Bot 为该工具配置的模型和思考深度；是否绕过审批和沙箱则跟随主 Agent，即 Bot 当前工具的设置，且发送消息的账号仍需具备 `run_unsafe_cli` 能力。切换 Agent 时任务继续运行，停止按钮只影响选中的 Agent。选中独立 Agent 后，可在选择器中选「删除当前 Agent…」，连同其聊天记录和收藏一并删除；处理中的 Agent 需先停止，主 Agent 不能删除。同时运行的本地文字任务数受 Bot 的并行上限约束。主 Agent 和独立 Agent 都能使用集群协作：集群开关对该 Bot 的所有 Agent 生效，各 Agent 组建自己的编组，子任务共用 Bot 的集群槽位。同一槽位一次只运行一个子任务，另一个 Agent 委派到该槽位的任务会排队等待。在独立 Agent 的集群编组面板中点击子 Agent，会只读打开该 Agent 自己委派给这个子 Agent 的会话，不受同一槽位上其他 Agent 任务的影响；它委派的子任务仍在运行时不能删除。语音和消息网关仅支持主 Agent。
- 聊天页支持**会话内搜索**（工具栏搜索按钮或聊天区内 `Ctrl/Cmd+F`）和**当前 Bot 跨会话全局搜索**（`Ctrl/Cmd+K` 或「历史会话 → 全局搜索」），统一检索会话标题、用户提问、AI 回复正文及已完成译文；会话内搜索会自动展开早期折叠轮次并高亮定位匹配项，跨会话搜索点击结果可自动切换目标 Agent 与历史会话并滚动到命中消息。
- 聊天工具栏的「下载对话」按钮（手机上在「聊天选项」中）会把当前会话的全部问答保存为 Markdown 文件，包括聊天页尚未加载的早期轮次。文件只含用户提问和 Agent 的最终回答，不含工具调用等执行过程；提问使用用户原文，回答有已完成的译文时使用译文。
- 集群开关、并发规模、子 Agent 写入策略、默认超时和模型档位在设置页的「集群模式」或智能体管理中配置。
- 集群工具覆盖动态编组、状态查询、子 Agent 新会话、异步任务创建、按 `task_id` 精确取消、轮询和消息等待；主 Agent 取消一个子任务时不会停止同一 run 中的其他子任务。
- 所有 CLI 共用 1–20 个并发槽位和低、中、高、专业四个子 Agent 档位。每档可分别设置 CLI 类型、供应商、模型和思考深度，留空时继承所选后端的配置。CLI 类型留空的档位使用委派方的工具：主 Agent 委派时用 Bot 当前的工具，独立 Agent 委派时用它自己的工具和可执行文件，是否绕过审批和沙箱也与它一致。独立 Agent 的工具与 Bot 不同时，该档为 Bot 工具设置的路径、供应商和模型不生效，思考深度照常沿用（DeepSeek 不支持的名称除外）。只有用户明确要求使用专业档时，主 Agent 才会用它委派任务。
- 子 Agent 只收到任务正文，不能再创建子 Agent：宿主不给它挂载集群工具，并关闭各 CLI 自带的子代理工具。Antigravity 没有按单次运行关闭自带子代理的开关。
- 在聊天里可以让主 Agent “列出各档使用的 CLI、模型和思考深度”，或“把低档改为 Claude，思考深度设为 low”。主 Agent 通过 `get_agent_tiers` 查询当前配置和可选值，通过 `update_agent_tier` 保存用户要求的 Bot 级档位修改。在工具与 Bot 不同的独立 Agent 中修改 CLI 类型留空的档位时，模型或思考深度须连同 CLI 类型一起指定，否则这项设置也会作用于其他 Agent 的工具。宿主检查实际可执行程序、模型、可用思考深度和配置版本。新入队的任务使用新配置，已排队和运行中的任务沿用原配置。
- 启用 Bot 级集群后，主 Agent 通过统一的 `tcb-cluster` 工具面委派子任务。Codex（exec / app-server）和 Claude 自动注入 stdio MCP；Antigravity 自动配置工作区 MCP；DeepSeek Harness 和 OpenCode 分别在集群轮次通过 `--patch` 和 `OPENCODE_CONFIG_CONTENT` 环境变量加载 MCP，不修改用户配置。
- 上述入口均支持本地集群。在 SSH 远程工作区中，Antigravity 暂不支持集群，其他 CLI 在同一轮同时加载 `tcb-cluster` 和 `tcb-remote`。Antigravity 工作区已有用户管理的同名 `tcb-cluster` 配置时会提示冲突，需要先处理该配置。
- 同一主会话的普通轮次沿用当前编组和 `run_id`；实际调整编组时切换到返回的新 ID。集群任务和进度保存在内存中，宿主重启后不会恢复正在执行的子任务。

### Telegram 单 Bot 接入

Telegram 接入由一个 Bot 路由到已启用的 Web Bot 别名。在 Admin Center 的「消息网关」页配置，或编辑项目 `.env`：

```env
TELEGRAM_ENABLED=true
TELEGRAM_BOT_TOKEN=<从 BotFather 获取的 Token>
TELEGRAM_ALLOWED_USER_IDS=123456789,987654321
TELEGRAM_BROADCAST_COMPLETIONS=false
```

`TELEGRAM_BOT_TOKEN` 在该页按敏感字段处理；`TELEGRAM_ALLOWED_USER_IDS` 使用 Telegram 数字用户 ID，独立于 Web 的 `ALLOWED_USER_IDS`。保存后重启应用，空白白名单会关闭接入。网关只处理白名单用户的私聊文本，不会把 Token 写入日志或 Telegram 状态库。

默认使用会话绑定模式：Telegram 用户选择 Bot 和 Agent、发送消息或打开面板后，会将当前会话绑定到该 Telegram 私聊。Web 在相同 `alias + agent_id + conversation_id` 会话中发送消息时，Telegram 会收到一次最终答复；中间状态、trace 和集群子任务过程不会推送。Web 切换会话不会自动迁移 Telegram 绑定，Telegram 通过“新会话”或再次打开面板后才会绑定新会话。

将 `TELEGRAM_BROADCAST_COMPLETIONS` 设为 `true` 并重启后，Web 或 Telegram 的最终答复会发送给 `TELEGRAM_ALLOWED_USER_IDS` 中的所有 Telegram 私聊用户。原始 Telegram 聊天只收到一次直接答复；其他接收者收到完成通知，长回复先显示摘要，可点击“展开全文”或回复该消息发送 `/expand`。已绑定当前会话的用户还可使用“继续聊 / 新会话 / 打开 Web”按钮。广播发送失败按用户单独重试，展开读取已保存的全文，两者都不会重新执行智能体任务。

最终答复支持标题、粗体、斜体、删除线、列表、引用、链接和代码块等 Markdown 内容，转换为 Telegram 富文本并按消息长度分段。投递进度与全文保存在本地，服务重启后可继续发送尚未完成的片段。

常用命令如下：

| 命令 | 作用 |
|---|---|
| `/start`、`/help` | 展示智能体列表和快捷操作 |
| `to dev 帮我分析这个问题` | 向 `dev` 当前共享会话发送消息 |
| `to dev /new` | 新建并切换会话，旧历史保留 |
| `/config dev` | 查询 `dev` 当前执行模式、模型、思考强度和集群开关 |
| `/config dev model <值>` | 设置当前执行模式使用的模型 |
| `/config dev reasoning <值>` | 设置当前执行模式的思考强度 |
| `/config dev cluster on\|off` | 开启或关闭 Bot 级集群 |
| `/expand` | 回复摘要时展开对应全文；单独发送时展开最近一条摘要 |
| `/host` | 查看后端和公网入口（frp/隧道）状态，可重连 frp/隧道或确认后重启后端 |

底部键盘提供智能体、发消息、新会话、状态、停止任务、配置、宿主和帮助入口。配置页会根据当前会话执行模式列出可用模型和思考强度；没有当前会话时使用 Bot 默认执行模式。列表只提供候选值，用 `/config` 也可以填写列表外的名称，是否可用由对应 CLI 判断。模型、思考强度和集群开关保存到 Bot 配置，正在运行的任务继续使用启动时的配置，下一轮生效。

`/host`（或底部“宿主”）用于公网入口故障时的应急处理。Telegram 通过出站 HTTPS 长轮询 `api.telegram.org`，不经过 frp 或隧道。面板显示版本、PID、运行中的任务、公网入口状态、Hub 心跳和最近错误；“重连 frp/重启隧道”与 Admin Center 的重启隧道相同。“重启后端”需要二次确认，会中断运行中的任务，升级交接期间会被拒绝，恢复在线后向发起者发送通知。网关运行在宿主进程内，宿主卡死或退出时 Telegram 也会离线，无法用它恢复。

Telegram 与 Web 共用 `(Bot, shared user, agent)` 会话和聊天历史。Telegram 新会话会同步切换 Web 当前会话；停止任务沿用 Web 的主任务和集群子任务取消语义。最终答复带有 `context left`、继续聊、新会话和打开 Web 操作；打开 Web 需要配置 `WEB_PUBLIC_URL` 或固定公网转发地址，并保留 `/node/<节点 ID>/` 前缀。

常见连接问题包括：Token 格式错误、用户 ID 未加入白名单、应用未重启、Bot 被其他轮询实例占用，以及公网地址或 WebSocket 反向代理未配置。遇到轮询冲突时先停止同一 Bot 的其他 `getUpdates` 客户端；遇到公网按钮不可用时先检查 `WEB_PUBLIC_URL`、固定转发配置和 `/node/<节点 ID>/` 路径。

### 个人微信 iLink 接入

Orbit Safe Claw 支持通过 Tencent iLink Bot 接入个人微信账号。企业微信使用独立适配器。管理员可以在 Admin Center 的「消息网关」页开始扫码，成功后服务会把 Bot 账号 ID、敏感 Token 和 API 地址保存到项目 `.env`；如果私聊白名单为空，扫码用户的 iLink ID 会自动加入白名单。配置变更后需要重启应用：

```env
WEIXIN_ENABLED=true
WEIXIN_ACCOUNT_ID=<扫码返回的 iLink Bot 账号 ID>
WEIXIN_TOKEN=<扫码返回的 iLink Bot Token>
WEIXIN_BASE_URL=https://ilinkai.weixin.qq.com
WEIXIN_ALLOWED_USER_IDS=<微信私聊用户 ID，逗号分隔>
```

网关使用 HTTP 长轮询，不需要公网 Webhook，只接收白名单用户的个人私聊文本。微信与 Web、Telegram 共用 `(bot_id, shared_user_id, agent_id)` 会话和历史，最终答复按会话绑定投递。命令、支持范围和常见问题见[《个人微信 iLink 使用说明》](docs/user-guide/weixin-ilink-guide.md)。

`WEIXIN_TOKEN` 不会显示在 API 响应、前端页面、服务日志或微信 SQLite 状态库中；状态库只保存同步游标、context token、会话绑定和可恢复的投递记录。微信与 Telegram 的白名单相互独立。

### 管理与扩展

- Admin Center 管理用户权限、唯一管理员账号、邀请码、公告、更新和运行状态，也可以请求重启后端；确认框中的“重启并重建前端”会先在宿主上运行 `npm run build`（需要已安装前端依赖和 Node.js 22.13+），产物写入暂存目录，构建成功后才替换 `front/dist` 并重启，构建失败时保留现有前端且不重启。邀请码携带注册者的账号能力和可操作 Bot，修改只影响此后的注册；邀请码不能授予「邀请码/用户」管理能力，持有该能力的非管理员只能授予自己拥有的能力和 Bot，且不能修改管理员账号或账号角色。本地 `127.0.0.1` 登录可在没有指定管理员账号时把一个已有账号设为管理员；已有管理员时不能再指定第二个。
- 「管理中心 → 用户 / 邀请」可单独授予「运行模型评测」（`run_benchmarks`）。管理员拥有此权限，访客和所有邀请码预设默认不包含它。评测还需要聊天权限，不需要选择或授权 Bot。授权本身不会调用模型或消耗额度。评测记录、作品评分和天梯由所有账号共享：登录账号都可以查看（访客除外），发起、继续、停止、删除评测以及评分和调整天梯需要此权限。每道题都在新的会话和临时目录中作答，得出结果后即删除；出错或中断的题目最多保留 7 天，以便继续。评测调用与普通对话一样计入费用和额度统计，在费用页显示为「模型评测」。在「智能体切换 → 模型评测」中选择题集和本机已安装的 CLI、模型，检查通过后即可发起评测，查看进度与历史，并对比不同模型。中断、出错或停止的评测可以继续，只补做没有答案的题目，并可选择在原会话中接着做，还是新开会话重新开始，CLI 换了版本也可以。已结束的记录可以导出为一个 ZIP 文件，再导入到另一台 Orbit：题目结果、回答和作品评分都会带上，已存在的记录不会重复导入，是否加入天梯仍需手动选择。导出对所有可查看的账号开放，导入需要「运行模型评测」权限。新建评测时可以用「去掉已测题目」勾选以前的记录，已有答案的题目会取消选择，换过题集的题目也能认出。成绩在「天梯」中手动挑选加入：推理、编程、视觉空间、指令、知识、注意力和挑战七个分榜各 10000 分，设计榜 5000 分，总分是八个分榜之和，满分 75000 分；第一名显示为 100%，其余按得分比例显示。天梯用一张表列出每个模型的各项能力，五道挑战题分别计入所属的单项，点击表头按该项排序，单项前三名有金、银、铜牌；点开一个模型可以看能力雷达图，第一名与第二名比，其余与第一名比。名次不并列，同分时输出 token 少的在前；同名模型合为一个，不论 CLI 和思考深度，每题取最高分，并标明成绩来自哪些 CLI 和思考深度；测完全部题目才有总名次。注意力题集让模型不用工具，在约 64K、200K 和 400K token 的长程序里找出相隔很远的错误；模型的上下文窗口放不下的题目不会发送。挑战题集只有五道很难的题：推理、编程、视觉、指令和 2026 年时事各一道，按完成程度得分。编程题集中有三个项目，由模型在断网的 Docker 容器中修复，需要先安装 Docker（Windows 上为 Docker Desktop），挑战题集的编程题也在这种容器中检查；设计题集的两件网页作品由你在「作品」中打分，一次评测的作品全部评完后才显示各是哪个模型做的。检查本身不调用模型。支持 Codex exec、Claude Code、DeepSeek Harness、Antigravity 和 OpenCode，规则见[评测协议](bot/benchmarks/PROTOCOL.md)。
- 管理员通过「管理中心 → 公告」向本站用户发布通知。新部署的公告列表为空。公告正文和已读状态保存在当前 TCB 应用数据目录的 `announcements/` 下。项目版本说明可在更新中心查看。
- 主题库随版本发布，包含「钢铁核心」「阿波罗计划」「薄荷柑橘」「轻音少女」「赛博朋克」「Deepseek」「雾岚纸境」和「墨砚铜章」八套预置主题，每套主题同时定义配色、材质（圆角、玻璃、光效与阴影）和插画；所有账户（包括管理员）都只能选择和应用主题，不能编辑、导入、删除或上传主题资源。登录后的主题选择按账户分别保存，登录页的预览选择保存在当前浏览器。
- Codex CLI 用量统计可按本地自然日、Provider 和模型聚合展示；Claude 订阅额度单独采集。
- Cost 页面按时间范围统计 Codex 与 Claude 的每轮费用，可按用户、智能体和模型拆分查看。
- Cloudflare quick tunnel 和固定公网转发可用于受控的移动端访问。
- 「插件」视图的「插件市场」标签浏览官方插件市场，可安装、更新、降级或修复插件。市场地址由 `PLUGIN_MARKET_URL` 配置，默认 `https://www.rnncode.cn/plugin-market/v1/`；`PLUGIN_MARKET_ENABLED=false` 可关闭市场。也可在管理中心「环境配置 → 更新」中修改，无需重启。安装作为主机后台任务执行，离开页面不会中断，且同一时间只运行一个。主机按索引记录的大小和 SHA-256 校验 `.ocp` 插件包。包内的 `requirements.txt` 用主机 Python 安装到插件自己的 `.deps` 目录，不改动主机环境；可用 `PLUGIN_MARKET_PIP_INDEX_URL` 指定 PyPI 源。更新保留插件的启用状态和配置，失败时保留原版本。主机启动后和每 6 小时刷新一次索引，从不自动安装。安装需要运行插件的权限，上传离线 `.ocp` 包还需要管理员。发布者用 `python -m bot.plugins.market pack` 打包，用 `build-index` 生成可直接上传的静态市场目录，协议见 `bot/plugins/market/PROTOCOL.md`。

## 支持矩阵

### 发布包

| 发布包 | 适用场景 | 运行时 |
|---|---|---|
| Windows 绿色版 | 最快体验、离线携带 | 内置 Python、Node.js、Git 与前端产物 |
| Windows 安装版 | 常规本机安装 | 由安装脚本检查并准备依赖 |
| Linux x64 绿色版 | Ubuntu 24.04 x86-64 离线使用 | 内置 Python、Node.js、Git 与前端产物 |
| Linux x64 源码版 | Linux 自托管 | 使用本机 Python、Node.js、Git |
| macOS universal | macOS 源码包 | 使用本机 Python、Node.js、Git |

### 执行模式

| 模式 | 主要目标 | 传输与展示 |
|---|---|---|
| `cli` | Codex exec / app-server、Claude、Antigravity、DeepSeek Harness、OpenCode | SSE：正文、状态、trace、完成态 |
| Cluster | 上述 CLI；按 Bot 配置、按主会话编组 | 动态编组、异步委派、轮询、消息回告和模型档位 |

## 安全边界

> [!WARNING]
> Orbit Safe Claw 可以读写工作区、执行终端命令并操作 Git。不要把未加保护的实例直接暴露到公网。

- 使用账号登录并限制管理员账号权限。
- 公网访问应经过可信反向代理、防火墙和 TLS；反向代理必须支持 WebSocket。
- `.env`、真实 `managed_bots.json` 和 `~/.tcb/` 运行数据不得提交到仓库。
- 建议将 `TCB_DATA_DIR` 放在工作区之外，使应用数据与项目文件分开。
- 供应商的 API Key 在 Orbit 中加密保存，之后不再显示。智能体需要读取自己使用的 Key，因此它还以明文保存在智能体的配置文件中，只有运行 Orbit 的系统用户可读；能让智能体执行命令的账号也可能读到它。
- 终端标签关闭时会终止对应 shell；Web 服务重启后，旧后台终端会话不会继续保留。

## 基本配置

首次安装后至少确认：

```env
CLI_TYPE=codex
CLI_PATH=codex
WORKING_DIR=C:\Users\YourName\project
WEB_ENABLED=true
ENDLESS_CONTINUE_DELAY_SECONDS=120
WEB_HOST=0.0.0.0
WEB_PORT=8765
```

网页登录凭据通过账号注册设置。安装器创建的管理员账号和管理中心指定的管理员账号拥有本地管理员能力。

CLI 选择和默认命令如下；`CLI_PATH` / `cli_path` 也可填写对应可执行文件的完整路径。

| `CLI_TYPE` / `cli_type` | 默认命令 | 执行入口 |
|---|---|---|
| `codex` | `codex` | `codex exec`，JSON 事件流 |
| `codex_server` | `codex` | 常驻 `codex app-server --stdio`，执行模式为 `cli` |
| `claude` | `claude` | Claude CLI |
| `antigravity` | `agy` | Antigravity print / stream-json，评测中的图片题使用 ACP |
| `deepseek` | `dsh` | DeepSeek Harness headless / JSONL，评测中的图片题使用 ACP |
| `opencode` | `opencode` | OpenCode V2 `opencode run` / JSONL |

DeepSeek Harness 同时支持 npm 版和官方 Desktop 版。npm 版使用本机 Node.js，可在「[智能体接入](#智能体接入)」中安装，或运行 `npm install -g @deepseek-ai/dsh`；Desktop 版安装官方 Windows 应用后，可在 `Manage dsh Command → Install` 注册命令（见官方 [Terminal command](https://github.com/deepseek-ai/deepseek-harness/blob/master/apps/desktop/README.md#terminal-command) 说明），也可以在 Orbit 中填写完整路径，例如 `D:\Programs\dsh\resources\runtime\cli\bin\dsh.cmd`。Desktop CLI 使用应用内置运行时，关闭 Desktop 窗口后仍可执行 headless 任务。

Orbit 的路径优先级为显式完整路径、PATH、Windows npm 目录和 Desktop 安装注册信息。双安装环境下，已填写的 Desktop 完整路径会保持为 Desktop wrapper；provider、模型、思考深度、权限、JSONL 和 session 续接沿用同一套调用契约。聊天选项会读取 dsh profile 的 provider catalog；provider 可用时按 provider 列出模型和思考深度，列表末尾的「自定义…」可输入任意名称（不在 catalog 中的名称由 Harness 自行判断），留空则使用 Harness 配置；只配置 provider 时同样可直接输入模型。选择结果按 Bot 保存，并通过本次调用的临时 patch 应用，保留 Harness 全局配置。切换 provider 或模型后沿用当前 session 及其历史。

Desktop 模式会临时桥接 Desktop profile 的 `agent-default-model`、`credentials`、`llm-pi-ai` 和 `llm-deepseek` 配置 entry 到 headless 调用。catalog、API、标准输出、错误输出和历史只保留 provider、模型、思考深度及默认值等元数据，不返回凭据内容。catalog 读取失败时保留当前选择和静态模型候选，并在聊天选项中显示诊断。

Desktop 的集群和远程轮次会在启动前用 `--dump-config` 确认 MCP 条目已进入 headless 配置，未进入时明确拒绝并保留普通聊天能力。Desktop 上的 MCP 轮次尚未在 Windows 实机重新验证。

OpenCode 需要 V2（2.0 及以上）。默认命令 `opencode` 会跳过 `PATH` 中的 V1，并查找 OpenCode 的常见安装目录和 Desktop 应用自带的 `opencode-cli`；也可以填写完整路径。聊天选项按供应商、模型和思考深度依次选择，切换时沿用当前 OpenCode 会话。未开启「跳过权限确认」（`yolo`）时，本地编辑和 shell 工具被禁用，`.env` 文件不可读取，Orbit 提供的 MCP 工具仍可调用。聊天会话也会出现在 OpenCode Desktop 中，集群子任务、聊天翻译和提交说明生成的会话则直接归档。

Git 提交说明生成可在本地 CLI 与 LLM API 之间选择；选择 CLI 时可使用 Codex、codex server、Claude 或 OpenCode，暂不支持 Antigravity 和 DeepSeek Harness。模型须返回固定结构的 JSON（`type`、`scope`、`subject`、`body`），由程序拼成 Conventional Commits 提交说明；格式不符时报错终止，智能提交不会暂存或提交任何改动。聊天翻译也可在 LLM API 与本地 CLI 之间切换；翻译使用的 CLI 类型、路径和参数在管理中心的翻译页单独配置，不跟随各 Bot 的 CLI，六种 CLI 类型均可选择。翻译提示词由程序内置（`bot/web/translation_prompt.py`），翻译页只为提问和回答分别选择目标语言；模型须返回固定的 JSON 对象，格式不符时保留原文。提问翻译失败（含超时，不含模型判定无需翻译）时默认直接发送原文，也可设为等待：网页发起的提问会暂停，由用户在消息上选择重新翻译、按原文发送或终止任务；Telegram、微信和定时任务始终直接发送原文。

`cli_params.codex_server` 与 `cli_params.codex` 独立保存，使用相同的参数定义和默认值；切换入口不会覆盖另一入口的参数。
全局额外参数也按标识独立配置，例如 `CLI_GLOBAL_EXTRA_ARGS={"codex_server":["-c","model_reasoning_effort=high"]}`。
两种入口复用 Codex 历史格式、模型参数及费用语义。

应用数据默认位于 `~/.tcb/orbit-safe-claw`，`TCB_DATA_DIR` 可覆盖该目录；插件、聊天历史等使用 `~/.tcb` 下各自的存储目录。完成存储迁移后，以 `~/.tcb/storage.json` 定位器为准，冲突的 `TCB_DATA_DIR` 会阻止源码安装启动。Windows 和 Linux 绿色版使用包根下的 `.tcb` 作为独立存储根，包内迁移定位器不会读取宿主用户的迁移状态；绿色版默认把应用数据放在包内 `data/`，绿色版完成迁移后由包内定位器决定应用数据目录。

执行明细列表从工作区数据库读取预览，展开工具结果时读取选中的完整事件。旧历史在首次查看相应回合的明细或统计时按需补齐预览。默认写入 3.2.0 可读的明文。

<details>
<summary>为所有会话启用大工具结果压缩，以及还原明文</summary>

从安装目录用宿主的存储配置运行以下命令。`$workspace` 可用项目工作目录或 64 位历史库键。`--rollback-install` 指向实际保留、可单独用于回退的程序目录。启用前工具会用该目录的代码在临时库中读回明文和 v1 zlib 正文。受管更新还会核对实际升级前的读取器指纹。跨版本升级同样需要通过核验。

```powershell
$rollback = 'D:\Orbit\rollback'
python -m scripts.trace_body_compression enable --all --rollback-install $rollback
python -m scripts.trace_body_compression status
```

`--all` 将设置同步到现有工作区历史库，对其中的默认会话、命名会话及共用这些历史库的网关会话立即生效。支持全局设置的后端会让以后创建的工作区自动继承。覆盖范围可在 `status` 的 `all_sessions` 中查看。也可以用 `enable --workspace $workspace --rollback-install $rollback` 单独启用，或用 `disable --workspace $workspace` 将该工作区排除。再次 `enable --all` 会覆盖全部工作区。

压缩作用于启用后实时追加的 `tool_result` 及其后续更新。摘要和原始 JSON 合计达到 **64 KiB UTF-8**，且计入格式头和 SHA-256 后仍有节省时，才写入压缩正文。列表预览独立保存。写入程序或回退读取器的指纹变化后，后续写入使用明文，重新启用会再次核验。关闭开关会停止新增压缩，已有压缩记录仍可正常展开。

退回能读取 v1 的兼容版（已验证源码提交 `0c412028`）可直接读取混合历史并继续写明文。退回原版 3.2.0（`395c3d850115`）前，先关闭全部开关，再逐库还原已有压缩记录。切换前对整个活动历史目录运行一次检查。

```powershell
python -m scripts.trace_body_compression disable --all
$workspace = 'D:\Projects\example'
python -m scripts.trace_body_compression verify --workspace $workspace
python -m scripts.trace_body_compression restore --workspace $workspace --batch-size 8
python -m scripts.trace_body_compression check-legacy
```

`restore` 在同一 SQLite 事务中解码、核验、写回并回读每批数据。可用 `--max-batches 1` 处理一批，再次执行会继续处理剩余记录。`check-legacy` 也检查已归档 Bot 和未登记的工作区。所有开关已关闭、压缩记录为零且各库均可检查时，命令返回 0，此时可切换到原版 3.2.0。程序回滚保留升级期间新增的历史。

</details>

工具结果常以 base64 文本内嵌截图。每张图片（解码后为 PNG、JPEG、GIF 或 WebP、长度至少 4096 字符的规范 base64）在工作区历史库中只按原始字节保存一份，记录里以 `orbit-trace-blob:v1:<sha256>` 标记代替，读取时还原为原文。升级后宿主会在后台分批迁移旧记录中的图片，释放的空间留给之后的历史复用。

<details>
<summary>查看聊天历史库、把空闲空间还给磁盘，以及回退前写回图片</summary>

```powershell
python -m scripts.chat_store_maintenance status
python -m scripts.chat_store_maintenance compact --vacuum
python -m scripts.chat_store_maintenance restore-images
```

`status` 列出各工作区历史库的文件大小、空闲页和已存图片。`compact` 完成宿主在后台执行的迁移；加 `--vacuum` 时还会重写每个库文件，把空闲页还给磁盘，需要约为库文件两倍的可用空间。`restore-images` 把图片写回记录；切换到不含图片存储的程序版本前运行，否则展开的工具结果会显示标记而非图片数据。`--vacuum` 和 `restore-images` 需要先停止宿主；所有命令都可用 `--workspace` 只处理一个工作区。

</details>

<details>
<summary>归档 pytest 临时工作区的聊天历史</summary>

在安装目录运行以下命令。为批次选择与活动历史库同卷、位于存储根和仓库外的新目录。`--before` 使用本地日期，排除当天。扫描核对工作区哈希与 `pytest-of-*/pytest-数字/test_*` 路径，并保护主 Bot、所有托管配置和持久化会话引用的工作区。

```powershell
$batch = 'H:\orbit-safe-claw-archives\pytest-history\batch-01'
python -m scripts.archive_pytest_history scan --batch-dir $batch --before 2026-10-30
python -m scripts.archive_pytest_history archive --batch-dir $batch
python -m scripts.archive_pytest_history verify --batch-dir $batch
python -m scripts.archive_pytest_history detach --batch-dir $batch
python -m scripts.archive_pytest_history report --batch-dir $batch
```

`verify` 回读 ZIP 并抽样恢复 SQLite。Windows 上的 `detach` 重新检查引用和文件指纹，将可独占的目录原子移到批次的 `quarantine/`，中断后可重复执行。保留隔离副本时，移出活动目录释放的磁盘空间为零。`manifest.sqlite3` 的 `workspaces` 表记录工作区键、文件清单、处理结果和跳过原因。

按工作区键运行 `python -m scripts.archive_pytest_history restore --batch-dir $batch --workspace <key>` 可从 ZIP 恢复单库。同名目录会报告冲突。添加 `--to <隔离目录>` 可独立恢复和核验一份副本。

</details>

<details>
<summary><strong>托管多个 Bot</strong></summary>

参考 `managed_bots.example.json` 创建本地 `managed_bots.json`：

```json
{
  "bots": [
    {
      "alias": "repo2",
      "cli_type": "codex",
      "cli_path": "codex",
      "working_dir": "C:/work/repo2",
      "enabled": true
    }
  ]
}
```

托管 Bot 的 `enabled` 和 `archived` 使用 JSON 布尔值，省略时分别为 `true` 和 `false`。加载时也接受旧的顶层数组、字符串 `"true"` 和 `"false"`，以及数字或字符串形式的 `0` 和 `1`。状态值无效时，日志会指出 Bot 别名和字段，其他 Bot 照常加载和保存。修正原记录后，下次启动时会重新加载该 Bot。

可选的 `display_name` 是 Bot 的展示名称，可使用中文等任意语言，最长 64 个字符；Web 界面、浏览器通知和 Telegram/微信目标列表优先显示它，为空时显示别名。别名仍是 Bot 的标识，用于链接、存储和 `to <alias>` 指令。可在智能体管理中设置名称，或调用 `PATCH /api/admin/bots/{alias}/display-name`。

</details>

## 高级配置

### 模型费用估算

上下文详情弹窗显示按 `bot/data/model_prices.csv` 计算的费用总额。CSV 单价单位为每百万 token，`currency` 为币种代码（DeepSeek、GLM、Kimi、MiniMax、千问、混元和阶跃使用人民币 CNY，其余默认模型使用 USD）；普通输入、缓存读取、缓存写入和输出分别计价，reasoning 不重复计入输出。Claude 和 Kimi 的 `cache_write_per_million` 对应 5 分钟缓存写入，可选 `cache_write_1h_per_million` 对应 1 小时；上游未区分缓存时长时使用普通缓存写入单价。

模型按 CSV 的 `model` 精确匹配。新模型、别名或带日期的模型 ID 可直接新增一行。未匹配、价格表无效或用量不完整时不显示费用；在[智能体接入](#智能体接入)中选用第三方供应商的 Codex 和 Claude 轮次也不显示费用，不计入 Cost 页面。也可通过 `.env` 的 `MODEL_PRICES_FILE` 指定自己的 CSV 路径；修改 CSV 后下一次计价自动读取，已保存消息保留当时的费用快照。

Codex exec 每轮费用按该轮自身的 token 计价：读取本机 Codex 会话日志中本轮开始前后累计 token 计数的增量，并按本轮模型的单价计算，因此被手动停止的轮次只计其已完成的模型响应（停在首个响应之前则没有费用记录），也不会影响下一轮；中途切换模型时各轮按各自模型计价。读取不到会话日志（例如远程工作区）时退回旧算法：按 `turn.completed` 上报的会话累计用量计价，消息详情显示相对同一会话上一笔累计金额的差值，跳过没有费用的轮次，并扣除其间已单独显示的每轮金额；金额回落时显示当前值。app-server 模式本来就按每轮用量计价。Claude 直接采用 Claude Code 自报的费用（USD），不读取价格表：累加同一次 CLI 调用内每个 `result` 事件的增量金额，因此包含后台任务通知后的续跑、子代理和所用的全部模型；旧版 Claude Code 不提供该金额时退回按价格表对终态用量计价，中断且未收到任何 `result` 时保留按价格表得出的部分估算。DeepSeek Harness 在每轮结束时按去重后的步骤用量计价，普通输入与缓存读取分别计费，支持显式选择或继承 Harness 默认模型；中断或失败时保留可计价的已上报用量并标记为部分估算。OpenCode 累加本轮各步骤自报的费用（USD）；没有自报金额时按 OpenCode 模型目录中的单价计价，目录中没有单价再使用价格表。Antigravity 不提供费用估算。集群子 agent 的费用保存在各自回复里，不额外汇入主回复。

DeepSeek 单价按 2026-12-30 核对的[官方人民币高峰价格](https://api-docs.deepseek.com/zh-cn/quick_start/pricing/)填写：`deepseek-flash`（`deepseek-v4.1-flash` 同价）每百万 token 的普通输入 / 缓存读取 / 输出为 2 / 0.04 / 8 元，`deepseek-v4-pro` 为 9 / 0.30 / 27 元，均无单独缓存写入费用。官方空闲时段价格减半；本项目使用 CSV 固定单价估算，不自动切换时段。其余默认模型采用录入该行时核对的官方标准单价，来源保存在 `source_url` 列。订阅套餐实际扣款以及长上下文、加速模式、地区和工具调用等额外计费规则不自动套用，使用渠道价格时请自行调整 CSV。

### Git 命令超时

Git 页面对每条 Git 命令设有时限，超时的命令会被终止并提示「Git 命令超过资源预算: timeout」；这是 Orbit 自己的限制，Git 本身没有总时限。三项时限可在管理中心「环境配置 → 高级」或 `.env` 中调整，保存后无需重启，下一条命令即生效：

| 变量 | 默认值 | 适用命令 |
|---|---|---|
| `TCB_GIT_LOCAL_TIMEOUT_SECONDS` | 10 秒 | 不写索引也不访问远端的本地命令：`status`、`diff`、`log`、`ls-files`、`rev-parse` 等。大型仓库或磁盘较慢时可调大 |
| `TCB_GIT_INDEX_WRITE_TIMEOUT_SECONDS` | 300 秒 | 会写索引的命令：`add`、`commit`、`merge`、`checkout`、`reset`、`stash` 等；不会低于本地命令时限 |
| `TCB_GIT_REMOTE_TIMEOUT_SECONDS` | 300 秒 | 访问远端的 `fetch`、`pull`、`push` 等 |

未跟踪文件列表（`ls-files`）超时时只会被标记为截断，不会让页面报错。

<details>
<summary><strong>固定公网地址与 frp 反向代理</strong></summary>

固定 IP 服务器可通过 frp 转发内网机器。每台机器必须使用独立节点路径，并完整保留 `/node/<节点 ID>/` 前缀：

```text
http://<固定IP>:18088/node/<节点ID>/
```

本机 `.env`：

```env
TCB_NODE_ID=my-laptop
WEB_BASE_PATH=/node/my-laptop
WEB_PUBLIC_URL=http://<固定IP>:18088/node/my-laptop
WEB_FIXED_PUBLIC_FORWARD_ENABLED=true
WEB_FIXED_PUBLIC_FORWARD_URL=http://<固定IP>:18088/node/my-laptop
TCB_HUB_FRPS_PORT=7000
TCB_HUB_FRPS_TOKEN=<frps-token>
TCB_HUB_NODE_TOKEN=<random-node-token>
TCB_HUB_FRPC_PATH=frpc
TCB_HUB_FRPC_AUTOSTART=true
```

固定 IP 服务器的 `frps.toml`：

```toml
bindPort = 7000
vhostHTTPPort = 18765
auth.token = "<frps-token>"
transport.tcpMuxKeepaliveInterval = 3600
```

frp 的多路复用保活探测必须在 10 秒内得到回复，否则整条隧道会断开；慢速链路上的大文件上传可能排在回复之前，导致上传中途失败。因此 frps 与 Orbit 生成的 frpc 配置都把该探测降到每小时一次，frpc 另行开启 frp 自身的心跳（90 秒超时）检测断线。修改 `frps.toml` 后需重启 frps 才会生效。除非连接该 frps 的所有 frpc 都开启了心跳，否则不要在 frps 上设置 `transport.heartbeatTimeout`。

Nginx 必须保留节点路径并支持 WebSocket：

```nginx
map $http_upgrade $connection_upgrade {
  default upgrade;
  '' close;
}

server {
  listen 18088;

  location /node/my-laptop/ {
    proxy_pass http://127.0.0.1:18765;
    proxy_http_version 1.1;
    proxy_set_header Host $host;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_set_header Upgrade $http_upgrade;
    proxy_set_header Connection $connection_upgrade;
  }
}
```

公网服务器需放通 `18088`、`7000`。`WEB_BASE_PATH` 必须与反代路径完全一致；修改路径后重新构建前端并重启 Web。Web 管理的 frpc 启动失败或进程异常退出后，会自动重连 3 次（每次间隔 5 秒）；仍未恢复时每 10 分钟继续重连，直到恢复或手动停止固定公网转发。

</details>

<details>
<summary><strong>Codex CLI 用量统计</strong></summary>

管理中心的 Usage 页面可即时开启或关闭采集。功能默认关闭，只统计启用后由 Orbit 启动的普通 Codex CLI 进程，不回填历史，也不统计 Claude、行内补全、手工终端进程和选用第三方供应商的轮次。

统计按日期、Provider 和模型聚合，数据默认保存在 `~/.tcb/orbit-safe-claw/codex-usage/usage.sqlite3`，不会保存逐轮提示词、认证头或 API 密钥。

Claude 额度与 Codex 共用 Usage 页面，可在页内切换查看；Claude 采集开关独立，同样默认关闭，与 Codex 共用数据库但数据隔离。它记录普通 Claude CLI 进程每轮 stream-json 输出中的最后一条 `rate_limit_event`，包括 5 小时、每周和含超额的每周窗口，并展示每周趋势。套餐类型来自 `claude auth status --json`，只保留登录方式、API Provider 和订阅类型。没有 stream-json 输出的轮次、API Key 或 Bedrock/Vertex 登录，都不会被记录。

多台机器登录同一账号时，可以合并额度曲线：在 Usage 页面点击“导出样本”，把当前查询时间范围内（按服务端本地日期，与曲线一致）本机保存的 Codex 与 Claude 额度样本下载为一个 JSON 文件，再到另一台机器点击“导入样本”，即可合并到同一条曲线。样本按额度窗口和毫秒级采样时间识别，重复导入同一文件，或本机样本经其他机器导回，都不会产生重复点。导入的样本保留采样机器的标签（优先 `TCB_NODE_ID`，否则为主机名），并显示在曲线悬浮提示中；“移除导入”只删除导入的样本，不影响本机采集的数据。不同账号的额度百分比无法合并，请只导入同一账号机器导出的文件。

多个轮次同时运行时，较早的额度读数可能晚几秒到一两分钟才到达，看起来像额度回升。曲线会略去这类读数：同一额度窗口内，5 分钟内已用比例回落不超过 5 个百分点。更大的回落（额度重置）和持续的回落照常显示；样本仍完整保存并可导出。

</details>

<details>
<summary><strong>Codex / Claude 费用统计</strong></summary>

管理中心的 Cost 页面位于 Usage 右侧，Codex 和 Claude 分页显示，各有独立的统计开关，默认均关闭。开启后，Orbit 在每轮对话结束时记录一条该轮的费用估算（计算方式见[模型费用估算](#模型费用估算)），不回填历史；关闭时不读写数据库，已有记录仍可查询。中断或失败的轮次按已上报用量记为部分估算。

集群子 Agent 的费用直接计入所属智能体，不单独展示；用户归为发起该集群任务的账号，主 Agent 处理子任务结果的自动续跑轮次同样归到该账号。

页面可选择时间范围（今天、近 7/30/90 天、全部或自定义日期）和时间粒度（自动、时、日、周、月），按用户、智能体或模型查看堆叠趋势图和排行，并与上一周期对比；图表可切换为表格。多种币种分开显示，不做汇率换算。时间按服务端本地时间分段。

数据默认保存在 `~/.tcb/orbit-safe-claw/cost-stats/cost.sqlite3`，只保存金额、模型、智能体、操作账号和会话标识，不保存提示词或回复内容。查询在 SQLite 中一次聚合，结果在内存中短暂缓存，写入新记录后失效。

</details>

<details>
<summary><strong>指定 Web 终端 Shell</strong></summary>

```env
WEB_TERMINAL_SHELL_PATH=/usr/bin/zsh
```

Windows 示例：

```env
WEB_TERMINAL_SHELL_PATH=C:\Program Files\PowerShell\7\pwsh.exe
```

该配置只影响 Web xterm 内运行的 shell，不会启动外部 GUI 终端窗口。

</details>

## 更新

Admin Center 提供“检查更新 → 准备更新 → 应用更新”。开启“自动检查并准备更新”后，宿主启动时及每 6 小时检查一次，发现新版本只准备任务，准备完成后由管理员确认应用；已取消的版本，以及下载完成后才失败的版本，不会被自动重新准备（仅下载中断会自动重试）。取消会终止正在运行的依赖安装或前端构建；重试会复用上次的下载断点或完整包。关闭页面、刷新或普通重启都会保留任务。任务按安装目录隔离，多份安装共享数据根目录时也各自处理升级。

官方 Windows 源码入口 `start.bat` / `start.ps1`、Windows 绿色版启动器和 Linux/macOS `start.sh` 使用独立执行器交接。普通重启退出码为 `75`，确认应用更新使用 `76`。直接 `python -m bot` 或未知 supervisor 可以检查和准备；管理中心会显示对应安装的官方启动命令。

准备阶段验证版本、平台、包类型、SHA-256、文件清单和本地修改，并在独立目录准备依赖及前端。绿色版使用包内运行时；源码离线升级要求现有环境满足目标依赖，或通过本地 pip 资源提供所需依赖。需要本地构建前端时使用 Node.js 22.13+ 与 `npm ci`；部署路径不匹配且禁止重建时会阻止应用。

应用前必须等待 Agent、集群任务和存储迁移结束。应用期间服务暂时断开，只替换内容有变化的文件；新实例通过版本、任务标识、本地健康接口和前端资源检查后，任务才显示成功。健康确认默认最长等待 180 秒，可用 `TCB_UPDATE_HEALTH_TIMEOUT_SECONDS`（30–1800）调整。失败时保留备份，恢复旧程序和旧环境并再次验证。升级成功后，已打开的页面会提示刷新以加载新版本界面。`recovery_required` 表示需要人工处理，任务结果中会提供恢复命令；保留对应任务目录及日志（管理中心会显示 `preparation.log` 与 `runner.log` 路径），处理文件冲突后再运行该命令。

`.env`、真实 Bot 配置、存储定位器指向的数据、插件、历史和附件受保护；更新清单只管理程序文件。程序恢复不覆盖用户数据；无法确认向后兼容的数据迁移在停机前阻止自动应用。

首次从没有新执行器的旧版升级，需要使用完整新包中的 `scripts/update_bootstrap.py`。先在安装目录之外解压新包，核对 Release 的 SHA-256，再用新包的 Python（绿色版）或可用 Python（源码版）执行。例如：

```powershell
powershell -ExecutionPolicy Bypass -File C:/upgrade/new/scripts/update_bootstrap.ps1 -RepoRoot C:/OrbitSafeClaw -WorkDir C:/upgrade/session -Package C:/upgrade/new-release.zip -Sha256 <新包SHA256> -Python C:/upgrade/new/runtime/python/python.exe -HealthUrl http://127.0.0.1:8765/api/health
```

源码版将 `-Python` 改为可用的 Python 路径。Linux/macOS 在新包目录运行 `python scripts/update_bootstrap.py`，使用对应的 `--repo-root`、`--work-dir`、`--package`、`--sha256` 和 `--health-url` 参数。健康地址应使用实际端口和路径前缀。没有 Git 或旧文件清单的安装，还需提供 `--baseline-package <原版本完整包> --baseline-sha256 <原包SHA256>`（PowerShell 入口为 `-BaselinePackage` 和 `-BaselineSha256`）证明程序文件归属；用户修改会作为冲突保留。准备完成后，由用户退出旧服务，再执行工具输出的含 `--resume --apply --host-stopped` 的应用命令。工具同时输出独立恢复命令。引导工作目录必须保留到升级或恢复验证完成。

如果检测到旧 `.update-apply-*` 事务，先退出旧宿主，在解压的新版本目录运行 `python -m bot.updater recover-legacy --repo-root <旧安装目录> --host-stopped`，然后重新准备。无法确认目标归属或缺少备份时会保留现场并返回 `recovery_required`。

同一安装同时只允许一个宿主；数据目录迁移后，启动器会从新宿主接收当前任务状态的位置。升级任务目录（`updates/<安装>/jobs`，含依赖环境、暂存文件和恢复备份）属于安装程序材料，迁移时保留在原数据目录，不要手动删除。新的准备任务开始或升级成功/回滚后，会自动清理超过 24 小时、已结束且不再被升级状态、当前解释器或执行器引用、事务备份已确认释放的旧任务目录；升级交接、应用或恢复期间不会清理。

首次安装生成的 `.env` 默认包含：

```env
APP_UPDATE_REPOSITORY=https://github.com/Augustusjk2008/telegram-cli-bot
```

可在管理中心「环境配置 → 更新」的「更新源地址」中填写完整 HTTP(S) 最新 Release 接口地址，例如 `https://updates.example.com/releases/latest`；请求会直接使用该地址，支持自定义域名和代理地址。接口需返回 GitHub Releases 格式的 JSON，包含 `tag_name`、`assets`（每项含 `name` 和完整 `browser_download_url`），可包含 `body` 和 `html_url`。下载包及其同名 `.sha256` 文件使用返回的资产地址。

GitHub 仓库完整地址（支持 `.git`、`/releases` 和 `/releases/latest` 后缀）会自动转换为最新 Release 接口；原有 `owner/repo` 写法继续可用。保存配置后重启后端生效。

## 项目结构

```text
.
├─ bot/                    # Python 后端、Web API、Bot、Plugins
├─ front/                  # React/Vite 工作台前端
├─ examples/plugins/       # 示例插件与文件预览器
├─ tests/                  # 后端与集成测试
├─ scripts/                # 安装、构建和辅助脚本
├─ deploy/                 # 部署相关文件
├─ install.*               # 安装入口
├─ start.*                 # 启动入口
├─ managed_bots.example.json
├─ LICENSE / NOTICE        # Apache-2.0 与版权声明
├─ THIRD_PARTY_NOTICES.md  # 第三方组件许可汇总
├─ TRADEMARKS.md           # 项目名称与 Logo 使用政策
├─ CONTRIBUTING.md         # 贡献指南与贡献许可条款
└─ AGENTS.md               # Coding Agent 工作约定
```

本地运行文件包括 `.env`、`managed_bots.json`、`front/dist/` 和 `~/.tcb/orbit-safe-claw`；不要提交真实配置或运行数据。

## 开发与验证

从源码运行后端使用 `python -m bot`。提交前的检查命令见 [CONTRIBUTING.md](CONTRIBUTING.md)，前端开发、浏览器测试和 npm 命令见 [front/README.md](front/README.md)，编码 Agent 的工作约定见 [AGENTS.md](AGENTS.md)。

项目以 Windows 为优先平台，同时维护 Linux/macOS 安装与启动脚本。涉及布局的改动应补充浏览器级检查；涉及发布包时应运行后端测试、前端门禁、lint 和生产构建。

## 开源协议、品牌与贡献

本项目自行创作的代码、文档和 Logo 图稿按 [Apache License 2.0](LICENSE) 授权，版权声明见 [NOTICE](NOTICE)。该许可证允许商业使用、修改和再分发，并提供明确的专利授权；使用和分发时须遵守许可证中的保留声明、标注修改等条件。

第三方组件继续受各自许可证约束，汇总见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)；生产构建会按实际前端模块生成 `front/dist/THIRD_PARTY_LICENSES.txt` 并随发布包交付。`Orbit Safe Claw` 名称和 `front/public/assets/app-logo*.svg` 中的 Logo 属于项目品牌标识；Logo 文件的著作权许可不等于取得商标、背书或官方身份，Apache License 2.0 不授予将其作为分支或衍生产品品牌的权利。允许范围和申请方式见 [TRADEMARKS.md](TRADEMARKS.md)。

提交代码前请阅读 [CONTRIBUTING.md](CONTRIBUTING.md)。除非提交者明确书面声明其他条款，有意提交并纳入项目的贡献将按 Apache License 2.0 提供。

## 获取帮助

- 下载与版本：[GitHub Releases](https://github.com/Augustusjk2008/telegram-cli-bot/releases)
- Bug 与功能建议：[GitHub Issues](https://github.com/Augustusjk2008/telegram-cli-bot/issues)
- 配置示例：`.env.example`、`managed_bots.example.json`
- 测试约定：[CONTRIBUTING.md](CONTRIBUTING.md)

如果这个项目对你有帮助，欢迎点一个 Star，或通过 Issue 分享你的使用场景。
