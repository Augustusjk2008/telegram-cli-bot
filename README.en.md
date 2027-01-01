<p align="center">
  <img src="front/public/assets/app-logo.svg" width="112" alt="Orbit Safe Claw Logo">
</p>

<p align="center">
  <a href="README.md">简体中文</a> · <strong>English</strong>
</p>

<h1 align="center">Orbit Safe Claw</h1>

<p align="center">
  <strong>A self-hosted, multi-workspace AI development console for controlling Codex, Claude, Antigravity, DeepSeek Harness, and OpenCode from your browser.</strong>
</p>

<p align="center">
  Chat · Files · Git · Terminal · Debug · Plugins · Multi-agent Cluster
</p>

<p align="center">
  <a href="#quick-start">Quick Start</a> ·
  <a href="https://github.com/Augustusjk2008/telegram-cli-bot/releases/latest">Download</a> ·
  <a href="#feature-tour">Feature Tour</a> ·
  <a href="#advanced-configuration">Advanced Configuration</a> ·
  <a href="#license-branding-and-contributions">License</a> ·
  <a href="https://github.com/Augustusjk2008/telegram-cli-bot/issues">Report an Issue</a>
</p>

<p align="center">
  <a href="https://github.com/Augustusjk2008/telegram-cli-bot/releases/latest"><img src="https://img.shields.io/github/v/release/Augustusjk2008/telegram-cli-bot?display_name=tag&amp;sort=semver&amp;style=flat-square&amp;color=5865f2" alt="Latest Release"></a>
  <img src="https://img.shields.io/badge/platform-Windows%20%7C%20Linux%20%7C%20macOS-20b8cd?style=flat-square" alt="Supported Platforms">
  <img src="https://img.shields.io/badge/Python-3.10%2B-3776ab?style=flat-square&amp;logo=python&amp;logoColor=white" alt="Python 3.10+">
  <img src="https://img.shields.io/badge/self--hosted-local--first-16a085?style=flat-square" alt="Self-hosted and local-first">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-Apache--2.0-3b82f6?style=flat-square" alt="Apache License 2.0"></a>
</p>

> [!NOTE]
> Orbit Safe Claw connects local AI CLIs, workspaces, and development tools to a remotely accessible web workbench, making multiple repositories, bots, sessions, and sub-agents easier to manage from one place. Model services and authentication come from the selected CLI configuration, which the [Agent Services](#agent-services) page can set up.

## At a Glance

```mermaid
flowchart LR
    Browser["🖥️ Browser / Mobile"] --> Orbit["Orbit Safe Claw"]
    Orbit --> Agents["🤖 Codex · Claude · Antigravity · DeepSeek · OpenCode"]
    Orbit --> Workbench["💻 Chat · Files · Git · Terminal · Debug"]
    Orbit --> Cluster["🧭 Sub-agents · Cluster"]
    Orbit --> Extend["🧩 Plugins · Admin"]

    classDef orbit fill:#11162c,stroke:#49d8ff,color:#ffffff,stroke-width:2px;
    classDef node fill:#f5f8ff,stroke:#6a79ff,color:#172033;
    class Orbit orbit;
    class Browser,Agents,Workbench,Cluster,Extend node;
```

<table>
  <tr>
    <td width="33%" valign="top"><strong>🤖 Multiple Bots and Sessions</strong><br><br>Each bot can use its own CLI, working directory, execution mode, and sessions. Agent scopes remain isolated, while web accounts authorized for the same bot share conversations.</td>
    <td width="33%" valign="top"><strong>🧰 Integrated Development Workbench</strong><br><br>Chat, edit files, inspect Git, use terminals, debug, and preview plugin content without constantly switching windows or context.</td>
    <td width="33%" valign="top"><strong>🧭 Sub-agents and Clusters</strong><br><br>Split review, implementation, and verification across sub-agents, routing rules, and cluster workflows, then collect results centrally.</td>
  </tr>
  <tr>
    <td valign="top"><strong>⚡ CLI Execution</strong><br><br>Codex, Claude, Antigravity, DeepSeek Harness, and OpenCode use CLI streams with tool calls, execution details, and context usage.</td>
    <td valign="top"><strong>🧩 Extensible Plugin Runtime</strong><br><br>Use <code>plugin.json</code> to add file viewers, settings pages, background processes, and full session-oriented views.</td>
    <td valign="top"><strong>🔒 Local-first and Self-managed</strong><br><br>Keep workspaces, sessions, configuration, and runtime data on your own devices, with user permissions, announcements, and update management included.</td>
  </tr>
</table>

## Quick Start

### Windows: Portable Edition Recommended

> [!TIP]
> The Windows portable package includes Python, Node.js, Git, and the built frontend. Extract it and start immediately. Codex, Claude, Antigravity, DeepSeek Harness, and OpenCode are not part of it: install and sign in to them under Admin Center → [智能体接入 (Agent services)](#agent-services) after the start, or use a CLI that is already on the computer.

1. Find the most recent release with Windows assets in [GitHub Releases](https://github.com/Augustusjk2008/telegram-cli-bot/releases).
2. Download `orbit-safe-claw-windows-x64-<version>.zip` and extract it to a writable directory.
3. Double-click `start.bat`, or run:

   ```powershell
   .\start.bat
   ```

4. Open the web address shown in the console, normally `http://127.0.0.1:8765`. Direct loopback access provides the local administrator identity, which can create registration codes or designate the single administrator account in Admin Center. The login page uses a username and password; registration requires a code, and guest access is read-only. Each code carries the capabilities and Bots its registrants receive, applied at registration without a separate grant, and the sign-up link shown after creating a code pre-fills it.

For the conventional installer flow, download `orbit-safe-claw-windows-x64-installer-<version>.zip`, extract it, and run `install.bat`. Pass `-AdminUsername <name>` to create the administrator account during installation; the installer prompts for the password, and unattended installs also pass `-AdminPassword <password>`.

### Linux x64 portable

Download `orbit-safe-claw-linux-x64-portable-<version>.tgz` and its `.sha256` from the Linux release. This edition targets Ubuntu 24.04 x86-64 (glibc). It includes Python, the backend dependencies, Node.js/npm, Git and the same web UI as the Windows portable edition.

```bash
version="<version>"  # the version you downloaded
archive="orbit-safe-claw-linux-x64-portable-${version}.tgz"
sha256sum -c "${archive}.sha256"
mkdir -p orbit-safe-claw
tar -xzf "$archive" -C orbit-safe-claw
cd orbit-safe-claw
bash start.sh
```

Open `http://127.0.0.1:8765` on the host. First launch works offline as a regular user. Once you are online, install your AI CLI under [智能体接入 (Agent services)](#agent-services), or use one that is already on the computer. The Linux portable updater accepts the portable `.tgz`; Linux source installations use the `.tar.gz` asset.

### Linux / macOS source packages

| Platform | Installation |
|---|---|
| Linux x64 | Download `orbit-safe-claw-linux-x64-<version>.tar.gz`, extract it, then run `bash install.sh` |
| macOS | Download `orbit-safe-claw-macos-universal-<version>.tar.gz`, extract it, then run `bash install.sh` |

Extract into a dedicated directory:

```bash
mkdir orbit-safe-claw
tar -xzf orbit-safe-claw-<platform>-<version>.tar.gz -C orbit-safe-claw
cd orbit-safe-claw
bash install.sh
bash start.sh
```

To create the administrator account during installation:

```bash
bash install.sh --admin-username admin
```

The installer prompts for the password. For unattended installs, also pass `--admin-password <password>` or set `TCB_ADMIN_USERNAME` / `TCB_ADMIN_PASSWORD`.

Linux and macOS source installations require Python 3.10+, Git, and Node.js 22.13+. Installers check these runtime versions.

The source launchers `start.bat`, `start.ps1`, and `start.sh` use the existing frontend assets and do not rebuild them during startup. After changing the frontend, run `npm run build` manually in `front` and restart the service, or choose "重启并重建前端" (restart and rebuild frontend) in Admin Center (see [Administration and Extensions](#administration-and-extensions)).

### Interactive and background service modes

The default start.bat / start.ps1 path keeps its tray and browser behavior, and python -m bot remains a supported direct launch. For unattended Windows operation, use the dependency-free Task Scheduler helpers:

    powershell -ExecutionPolicy Bypass -File .\scripts\install-service.ps1 -Repository $PWD -User "$env:USERDOMAIN\$env:USERNAME" -WhatIf
    powershell -ExecutionPolicy Bypass -File .\scripts\install-service.ps1 -Repository $PWD -User "$env:USERDOMAIN\$env:USERNAME"
    powershell -ExecutionPolicy Bypass -File .\scripts\service-status.ps1 -Repository $PWD
    powershell -ExecutionPolicy Bypass -File .\scripts\uninstall-service.ps1 -Repository $PWD -WhatIf
    powershell -ExecutionPolicy Bypass -File .\scripts\uninstall-service.ps1 -Repository $PWD

The task must run as the user who owns the credentials of the AI CLIs and messaging gateways you use; LocalSystem is not the default account. It calls start.ps1 -ServiceProcess -Mode service, ignores duplicate instances, and uses bounded restart attempts. Service mode defaults to no browser launch and no sleep inhibition; set WEB_AUTO_OPEN_BROWSER=true or TCB_KEEP_AWAKE=true explicitly to change that. Set TCB_SERVICE_LOG_ENABLED=true for a rotating service log; the default is runtime-data/logs/orbit-safe-claw-service.log, with TCB_SERVICE_LOG_PATH available for an external destination.

On Linux, the installer renders and installs /etc/systemd/system/orbit-safe-claw.service from the current checkout path and account. It starts start.sh and the same scripts/update_runner.py; do not add a second watchdog. The installer writes the unit but does not start the service, and --check-only skips it. If you maintain the unit manually, change User, Group, WorkingDirectory, and ExecStart to match the target account and checkout path:

    sudo systemd-analyze verify /etc/systemd/system/orbit-safe-claw.service
    sudo systemctl daemon-reload
    sudo systemctl enable --now orbit-safe-claw.service

The unit waits for network-online.target, uses KillMode=control-group, and marks exit 78 as recovery-required so systemd does not restart in a loop. /api/health keeps ok as the process liveness result and ready/readiness as migration, Web, and frontend readiness; update identity fields remain backward-compatible, while token values require the temporary update probe header. Exit 0 is a manual stop, 75 requests a normal restart, 76 hands off a confirmed update, and 78 preserves recovery state for an operator. A crash or forced stop terminates the host's CLI, tunnel, terminal, and agent descendants; persisted chat history remains available after the next launch.

`Delegate=cpu memory pids` and `DelegateSubgroup=host` in the unit (systemd 254 or later) give each agent and Web terminal its own resource limits, so a runaway command stops itself and not the whole service. One agent may use half of the service's processes and two thirds of its memory, all agents together seven eighths. The service's own limits come from `TasksMax` and `MemoryMax` in the unit; without `MemoryMax`, physical memory counts. The installer keeps an existing unit, so add the two lines to an older installation by hand and restart the service. `systemctl status orbit-safe-claw` lists the processes per agent.

The service log rotates by size and redacts authorization headers, tokens, API keys, passwords, and credentials. Update logs are kept in the directory of their update job and removed with it.

<details>
<summary><strong>Install from a source snapshot</strong></summary>

Windows:

```powershell
$zip="$env:TEMP\orbit-safe-claw.zip"
Invoke-WebRequest "https://github.com/Augustusjk2008/telegram-cli-bot/archive/refs/heads/master.zip" -OutFile $zip
Expand-Archive $zip -DestinationPath . -Force
Set-Location .\telegram-cli-bot-master
.\install.bat
```

Linux/macOS:

```bash
curl -L https://github.com/Augustusjk2008/telegram-cli-bot/archive/refs/heads/master.tar.gz \
  | tar -xz
cd telegram-cli-bot-master
bash install.sh
```

</details>

## Feature Tour

### Multi-workspace Agent Control

- Bind the primary bot and managed bots to different repositories, CLIs, and working directories.
- Web sessions are isolated by bot, shared user domain, and agent; web accounts authorized for the same bot share the corresponding agent conversation.
- Codex (exec / app-server), Claude, Antigravity, DeepSeek Harness, and OpenCode CLI sessions retain streaming text, status events, traces, and completion events. Model lists and parameters are saved separately for each CLI type.

### Agent Services

Under Admin Center → **智能体接入** (Agent services), administrators install agents and decide whether each one uses its official account or a third-party provider. Accounts and providers are on the left, agents on the right, and a line shows which agent uses which service. When a service cannot be used for the moment, its line breaks and the reason is stated, such as a usage limit, an empty balance or a key that does not work. Narrow screens show the same as a list.

- **Installing**: an agent that the computer does not have is marked 未安装 (not installed). Click 安装 (Install) and pick a source. Claude Code, Codex, OpenCode and DeepSeek Harness come from the official registry or a mirror in China (registry.npmmirror.com); Antigravity has no such mirror and comes from its official source or GitHub. The window shows how fast each source is from the host and preselects one that is clearly faster. An install only counts once the agent starts, and a cancelled or failed one leaves no half-installed program behind. Codex and DeepSeek Harness need Node.js on the computer, and so do Claude Code and OpenCode on Windows; the portable packages include it. Programs go where the vendor's own installer puts them or into npm's global folder, so ordinary terminals can use them too; on Linux and macOS `~/.local/bin` has to be on `PATH`. The Node.js in the portable packages serves Orbit alone: to run the agents that need it in an ordinary terminal, install Node.js yourself.
- **Official accounts**: Codex signs in with a link and a code, which also works from a phone. Claude and Antigravity run their own sign-in command in a terminal on the page.
- **Third-party providers**: RNN Code, DeepSeek, Zhipu GLM, Kimi, OpenRouter, the OpenAI API and the Anthropic API only need an API key; any other service needs its address and a key. Orbit finds out which interfaces and models it offers and which agents can use it, then sends one short question through the real agent as a test, using the cheapest model it has a price for. Codex needs a Responses interface, Claude an Anthropic one, OpenCode and DeepSeek Harness can also use Chat Completions, and Antigravity works only with a Google account. If OpenCode has its own key for the same service, from its own sign-in or an environment variable, it prefers that one; saving the provider then says how to use the one entered here instead.
- **Default provider**: it is written to the agent's own configuration file, so agents started in an ordinary terminal use it too. Bots without a choice of their own follow the default when it changes; the model settings of an OpenCode project come before it. A newly added provider becomes the default by itself only for agents that could not work yet, for example because nobody was signed in. An OpenCode without a model in its own configuration picks one itself: the one that was named last, otherwise usually the newest of all its providers, which can be the one you just added; choosing a default provider settles it.
- **Separate choices**: each Bot can select a **供应商** (provider) below the chat input, and so can each cluster tier. This only affects tasks that Orbit starts.
- **When something fails**: if an answer fails because of a limit, balance, sign-in, key or model, buttons below the message offer a way on, such as signing in again, replacing the key or continuing with another provider. Orbit never switches providers by itself.
- **Continuing after a change**: Claude, OpenCode and DeepSeek Harness keep their session. A Codex session cannot change provider, so Orbit starts a new one within the same chat and hands over the existing messages and the steps of the last three answers.
- **Going back**: removing a provider restores the previous configuration and leaves anything else you edited since then alone; Bots, cluster tiers, commit messages and translations that used it switch to the default provider; settings that cannot be removed or restored automatically are listed on the page. The file as it was before each change is kept in `agent_providers/backups/` in the application data directory.

### Endless Mode

Choose **无尽模式** (Endless mode) among an answer's continue actions, and Orbit sends `Continue` automatically at a configured interval after each retryable incomplete or failed result. The loop ends on a non-retryable error or when you stop it.

Each attempt's error and `Continue` events are stored in one durable turn, so reloading history returns the single answer with its continue count; grouped turns from older data are consolidated in the database. While it runs, the chat shows its status and the current attempt, and **终止任务** (Stop task) ends it. The interval is 120 seconds by default and can be changed with `ENDLESS_CONTINUE_DELAY_SECONDS`.

### Scheduled Tasks

Administrators can schedule work for a Bot under Admin Center → 定时任务 (Scheduled tasks). When a schedule fires, the host opens a new conversation for the Bot's main agent and sends a fixed instruction. This works like sending `/new` and then a message from Weixin: the Bot's active conversation switches to the new one, and earlier history is kept.

- Triggers: a fixed time on every day or on selected weekdays, an interval in minutes (at least 5), or a single run. Times are evaluated in the chosen IANA timezone.
- When the Bot is busy, a run either waits for it to become idle (up to 15 minutes by default) or is skipped. A schedule never overlaps itself, and at most 2 scheduled runs execute at once.
- A fire missed while the host was down runs once if the host is back within the grace window (10 minutes by default); later than that, it is recorded as missed. No run starts while the host is draining for an update, restarting or migrating storage. Runs still active when the host stops are recorded as interrupted.
- Only an account with the `run_unsafe_cli` capability can let a schedule use unsafe CLI flags. The authorizing account is re-checked before every run, and the run falls back to safe flags if that capability was removed.
- Schedules and run history live in `scheduler/scheduler.sqlite3` under the app data directory. Replies are stored in the normal chat history, and Telegram/Weixin completion broadcasts behave as they do for any other turn.

### SSH remote workspaces

When creating an agent, select **Remote SSH**, choose Linux / POSIX or Windows, enter the SSH connection details, verify the first connection's host key fingerprint, and browse to a remote directory. After the remote device is replaced, SSH sign-in again shows the new fingerprint and can update the existing connection binding after explicit confirmation, keeping the same agent. Remote agents support chat, a file tree, UTF-8 text editing, file uploads and downloads, and independent SSH terminal tabs. The remote host needs SSH/SFTP; AI CLIs run on the Orbit host and work on the remote host through the `tcb-remote` MCP.

Local control directories default to `~/.tcb/orbit-safe-claw/remote-workspaces/` (respecting `TCB_DATA_DIR`) and contain generated `AGENTS.md` and `CLAUDE.md` instructions. Project files stay remote. Agent tools, file operations, and terminals reuse SSH connections; tools support command batches, bounded file ranges, and exact text edits.

The file panel uploads into the remote workspace and can rename, copy, drag to move and delete remote files and folders. These run on the remote host and never overwrite an existing entry. Deleting a folder removes everything in it and cannot be undone; if it is interrupted or times out, part of it may already be gone, so refresh before checking again. On Windows targets, read-only content such as Git objects asks for confirmation before it is made writable and deleted, as local deletes do. Remote workspaces cannot compress folders yet. Chat attachments are saved under `attachments/` in the local control directory for the local agent to process.

Password login offers an optional **Remember password** checkbox. After a successful connection, the password is encrypted under the application data `remote-ssh/` directory and bound to the connection and verified SSH host identity, allowing automatic reconnection after a service restart. **SSH sign in again** shows whether a password is saved: leave the password blank to reuse it, enter a new password to update it, or uncheck the option and connect successfully to remove the saved password. Saving is off by default; unsaved passwords and key passphrases stay in connection memory and are cleared when the connection closes. Passwords are never returned to the browser. Private key paths refer to the Orbit host. Text files are limited to 2 MiB. Remote workspaces currently omit language services, plugins, and debugging. Create another agent to use a different remote directory. File APIs stay within the selected root; commands and terminals use the SSH account's permissions, and local CLI tools retain their existing permission settings.

The remote Git panel supports Linux and Windows repositories when the selected directory is the repository root; an empty workspace can bind a remote and pull its repository directly. It provides status, diffs including untracked files, branches, commit graphs and history, staging, commits, initialization, discard, branch creation/switch/reset, stash listing/apply/drop/pop, fetch/pull/merge/push, remote add/edit/remove, branch publishing, identity settings, commit-message generation, and smart commits. Stash creation is currently unavailable. Git operations run on the remote host and use its Git identity and credentials. Remote agents use the project's Git history.

Git must be available in the SSH account's non-interactive PATH. Missing Git, upstream configuration, or credentials produce diagnostics; Orbit does not install remote software. Fetch, pull, merge, push, and publish disable interactive credential prompts. Pull only fast-forwards; when both sides have new commits, Merge merges the upstream branch, and a conflicting merge is rolled back automatically with the conflicting files listed, leaving the repository as it was. After a write times out or loses its connection, refresh the state before retrying.

Windows targets need SSH/SFTP and `powershell.exe` (Windows PowerShell 5.1). Project tools such as Git, rg, and compilers must be on the remote account's PATH. Drive paths such as `C:\Projects\demo`, `C:/Projects/demo`, and `/C:/Projects/demo` are normalized to `/C:/Projects/demo`. File APIs reject UNC/device paths, alternate data streams, and junctions/symlinks. Windows 7 SP1 targets require compatible SSH/SFTP and PowerShell 5.1 installations; their terminal behavior and process cleanup still need verification on the actual machine. This compatibility scope applies to the remote target; the Orbit host requires a supported current runtime.

Windows text saves preserve UTF-8 BOM / CRLF, check for content conflicts, and replace files through a temporary file in the same directory while preserving ACLs. Failed replacements or disconnected writes may leave `.orbit-*.tmp` and `.bak` recovery files; inspect the target and recovery paths before retrying.

### Desktop Workbench

- **Chat**: CLI conversations, history recovery, execution details, and context status. Execution details show commands as small terminals and file edits as coloured diffs; the browser tab's icon and title tell when an agent is running or has finished.
- **Files**: file tree, editor, previews, tabs, and language-service navigation. The editor has indentation guides, scope headers pinned to the top (sticky scroll), a breadcrumb of the symbols around the cursor, and a context menu. With language services enabled (`TCB_LSP_ENABLED=true`), C/C++ (clangd), Python (pyright) and JS/TS files also get semantic colouring, hover information, diagnostics, completion, an outline, find references (`Shift+F12`) and go to definition (`F12` / `Ctrl+click`). When the language server finds no definition, the editor lists text matches for the name and labels them as not semantic. clangd needs a `compile_commands.json` in the workspace root or a common build directory (or a root `.clangd` / `compile_flags.txt`) to resolve headers; without one the status bar reads "默认编译参数" (default compile flags).
- **Follow the agent**: while no file is open, the editor opens the file the agent is reading or editing, scrolls to the place and lights up the changed lines, with the agent's name at its cursor. Clicking into the file or opening another one stops it. With files open, the arrow button at the top right of the editor follows the agent; the **跟随智能体** switch in the empty editor decides whether it starts by itself.
- **Git** supports repository status, diffs, commit history, workspace operations, remote management, and GitHub linking. Open a side-by-side diff from Git or the file tree, drag across the code, then click **引用到聊天** (Quote to chat). The current bot’s draft gains the repository-relative path, line numbers for the selected sides, and the complete patch lines. Add your question and send it when ready.
- **Terminal** provides persistent tabs, each with its own shell and owner. In a local or SSH terminal, hold Ctrl and left-click `src/app.ts:42:7` to jump to line 42, column 7. The column defaults to 1. Relative paths resolve from the tab’s launch directory. After a manual `cd`, use an absolute path inside the workspace.
- **Debug**: debugging entry points for Python, C/C++, Godot, and generic DAP adapters.
- **Plugins** provide viewers for PDF, Word, PPTX, CSV, Vivado waveforms, and more. The Word preview has a left-hand heading pane. DOCX opens directly. Word 97–2003 `.doc` files use a bundled converter when LibreOffice Writer is unavailable. An encrypted or incompatible file displays an error in its preview.
- **Chat tools** (**对话工具**): plugins can also add tools to local Codex chats; expand a plugin to see them. They run outside the Codex sandbox, so only accounts with the `run_unsafe_cli` capability get them. Tools marked **需绕过审批** also require a chat that bypasses approvals and the sandbox. The [plugin SDK template](examples/plugins/plugin-sdk-template/README.md#tools-for-codex-chats) shows how to declare them.
- **Layout**: the header's layout menu offers Classic, Bottom panel, Four columns and Side stack presets; panes can be swapped by dragging, and the arrangement is saved per browser.
- **Tutorial**: click the logo in the upper-left corner of the desktop workbench to open the in-app usage tutorial, which explains each feature chapter by chapter with screenshots (content is in Chinese).

Completed answers have a read-aloud button using browser speech synthesis, with pause, resume, and stop controls and no API key setup. It reads the displayed answer, including a selected translation, skipping code blocks and execution details. Only one answer plays per page; switching conversations or entering live voice stops playback. Voices and language support depend on the browser and operating system, and some voices require a network connection. The button is disabled when speech synthesis is unsupported.

### GitHub Accounts and Remote Repositories

The Git panel's **Remotes** section lists, adds, edits, and removes remotes, and publishes the current branch (push and set upstream) to a chosen remote. In a workspace without a Git repository, entering a remote URL binds it and pulls the repository. Editing a URL updates both fetch and push. New remotes accept https, http, ssh, git, and file URLs or `user@host:path`; URLs must not contain passwords or tokens, and credentials stored in existing URLs are hidden.

Each Orbit account connects its own GitHub identity from **Remotes → Link GitHub repository** or **Settings → GitHub account**:

- **Browser sign-in**: set `GITHUB_OAUTH_CLIENT_ID` in `.env` or the Admin Center to the client ID of a GitHub OAuth App with *Enable Device Flow* checked (no client secret is needed). Orbit shows a code to confirm on github.com.
- **Personal access token**: classic tokens need `repo` and `read:org`; fine-grained tokens need Contents read/write on the target repositories, plus Administration write to create repositories.

Once connected, you can create an empty repository under your account or an organization (private by default, without a README so the local history is preserved) or pick an existing one, link it over HTTPS or SSH, and optionally publish the current branch right away. In a workspace without a Git repository, picking an existing one binds and pulls it directly.

Tokens are encrypted with an installation key under the application data `github/` directory and are never returned to the browser. In local workspaces, fetch, pull, merge, push, and publish against `https://github.com/` use the account's token through the Git child-process environment, never the command line, and disable other credential helpers and interactive prompts for that host; SSH URLs keep using local SSH keys. In SSH remote workspaces, GitHub API calls run on the Orbit host while Git sync keeps using the remote host's own credentials; Orbit never sends the token to the remote host. Disconnecting deletes only the stored token; revoke it in GitHub settings for full removal. GitHub API requests follow the system proxy environment (such as `HTTPS_PROXY`); Git sync uses Git's own proxy configuration.

### Portrait file previews

Files, Chat and Plugins share one full-page preview in portrait layout. The first tap reserves it immediately, including while it loads or displays an error. Tapping the same file returns to that preview. To open another file or plugin view, close the preview and tap the new target again. You can visit other tabs and return to the preview. **Back**, including browser Back, takes you to the original folder, chat or Plugins page with its scroll position and draft.

Local files use the installed viewer when your account can run plugins. If several viewers apply, choose one before loading the file. HTML offers the interactive preview alongside a matching conversion plugin. SSH workspaces use the built-in viewer and display HTML as a static page.

The **插件** (Plugins) tab in the portrait navigation offers the same features as the landscape Plugins sidebar: search, enable, configure, uninstall and install plugins from a folder, plus the plugin market. Tap a row to see the plugin's details, change its settings or uninstall it. Row actions, such as Repo Outline's folder outline, open the plugin view in the full-page preview. The page is read-only for accounts without the `run_plugins` capability, and SSH workspaces do not show it.

### Local HTML Preview

Open an HTML file from the desktop workbench, a chat link, or the mobile file browser. The selected page opens directly, including a nested page in a static site or an existing Vite build. Document-relative links work alongside site-root URLs such as `/assets/site.css` in HTML, CSS, module imports, and local JavaScript requests. A link to `/contact/` opens that directory’s index page. Images, fonts, JSON requests and hash routes work inside the preview.

Orbit infers the site root from the opened file’s ancestors, using the page’s own asset paths, index files and build directories such as `dist/` as clues. It keeps that root for the life of the preview. The frame’s browser URL includes the preview ticket, which matters for routers that read `location.pathname`. Server-rendered pages and unbuilt framework source require their own runtime. SSH workspaces use a static HTML view.

HTML files are limited to 1 MiB and individual resources to 16 MiB. The preview sandbox isolates the page from the console DOM, login credentials, and management APIs. Hidden directories, sensitive configuration, directory listings, server-side form submissions, external sites, development-server proxies, hot reload, persistent storage, and Service Workers are unavailable.

The toolbar supports refresh, return to the entry page, and retry. Resources are not cached. Preview tickets expire after 15 minutes and are revoked when the preview closes; retry after expiry or a workspace change to create a new ticket.

### Sub-agent and Cluster Collaboration

- On a local Bot, use the **Agent** selector to create a named chat or switch back to one. Each one keeps its own conversation history and native CLI thread. On mobile, tap the model summary at the top of the chat to open Chat options and select the chat, model, or reasoning effort. The model and reasoning lists have no default entry: choose Custom (自定义…) to type any name, and leave it empty to use the CLI's own default. Accounts with access to that Bot share the chats. When you create a chat, choose an installed AI tool. For example, run Implementation with Codex and Review with Claude in the same workspace. The chat selector shows each chat’s tool and whether it is busy or idle. The Bot list names the running chats and cluster workers, including when several are active at once. A named chat keeps its selection and native CLI thread across reloads, restarts and changes to the Bot default. Chats marked **Bot default**, including the default session and chats created with only a title, follow the Bot’s current tool. Each turn takes its model and reasoning settings from the Bot configuration for that tool. Whether it bypasses approvals and the sandbox follows the default session, meaning the setting of the Bot’s current tool, and the sending account still needs the `run_unsafe_cli` capability. Switching lets a turn finish in the background, and Stop affects the selected chat. To remove a named chat with its history and favorites, select it and choose **删除当前 Agent…** (Delete current Agent) in the selector; stop a busy chat first. The default session, shown as **主 Agent**, cannot be deleted. Concurrent local text turns use the Bot’s configured parallel limit. Cluster delegation works in the default session and in every named chat: the Bot’s cluster switch applies to all of them, each chat forms its own team, and their child tasks share the Bot’s cluster slots. A slot runs one child task at a time, so a task that another chat delegates to the same slot waits its turn. In a named chat, clicking a child agent in the team panel opens a read-only view of the child conversation that this chat delegated to the slot, unaffected by other chats' tasks on the same slot, and the chat cannot be deleted while a child task it delegated is still running. Voice and the messaging gateways remain limited to the default session.
- Chat supports **in-conversation search** (toolbar search button or `Ctrl/Cmd+F` inside the chat pane) and **Bot-wide cross-session search** (`Ctrl/Cmd+K` or **History → Global Search**), matching conversation titles, user/assistant message bodies and completed translations. In-conversation search unfolds older virtualized turns automatically and highlights matches; selecting a cross-session search result switches to the target Agent session and conversation and scrolls directly to the matched message.
- The chat toolbar's **Download conversation** button (in **Chat options** on phones) saves the whole current conversation as a Markdown file, including earlier turns the chat has not loaded. The file holds only the user's questions and the agent's final answers, without tool calls or other execution details; questions keep the user's original text, and answers use their completed translation when there is one.
- The cluster switch, parallel limit, child-agent write policy, default timeout and model tiers are configured under **集群模式** (Cluster mode) in Settings or in the agent manager.
- CLI backends share 1–20 parallel slots and four child-agent tiers (low, medium, high and professional). Each tier can select its own CLI, provider, model and reasoning effort. Blank settings inherit from the selected backend. A tier without its own CLI runs the tool of the chat that delegates: the Bot’s current tool for the default session, and a named chat’s own tool and executable for that chat, with the same approval and sandbox bypass it uses. When a named chat’s tool differs from the Bot’s, the tier’s path, provider and model set for the Bot’s tool do not apply, while its reasoning effort still carries over unless DeepSeek rejects the name. Delegating to professional requires an explicit user request.
- A sub-agent receives only the task text and cannot create agents of its own: the host attaches no cluster tools to it and turns off each CLI's built-in delegation tools. Antigravity has no per-run switch for its built-in subagents.
- In chat, ask the main agent to show the tiers or change a Bot-wide tier setting. For example, “Show which CLI, model and thinking depth each tier uses” or “Set the low tier to Claude with low thinking depth.” The agent uses `get_agent_tiers` to inspect the current settings and available choices, then `update_agent_tier` to save a requested change. In a named chat whose tool differs from the Bot’s, a model or reasoning effort for a tier without its own CLI must come with a CLI type, because otherwise it would also apply to the other chats’ tools. The host checks the executable, model, supported reasoning efforts and the settings revision. New tasks use the saved selection. Tasks already queued or running finish with their original settings.
- Cluster tools cover dynamic team configuration, status checks, fresh sub-agent sessions, asynchronous task creation, targeted cancellation by `task_id`, polling, and message waiting. Cancelling one child task leaves the other tasks in the same run running.
- Once bot-level clustering is enabled, the main agent delegates through the shared `tcb-cluster` tool surface. Codex (exec / app-server) and Claude inject stdio MCP; Antigravity configures workspace MCP; DeepSeek Harness and OpenCode load MCP on cluster turns through `--patch` and the `OPENCODE_CONFIG_CONTENT` environment variable, leaving the user's configuration unchanged.
- All these backends support local clusters. In SSH remote workspaces, Antigravity cannot use clusters; the other CLIs load `tcb-cluster` and `tcb-remote` in the same turn. A user-managed `tcb-cluster` entry in an Antigravity workspace is reported as a configuration conflict and must be resolved first.
- Ordinary turns in the same main conversation retain the current team and `run_id`; an actual team change returns a new ID. Tasks and progress are kept in memory, so running sub-agent tasks do not resume after a host restart.

### Single Telegram Gateway

One Telegram bot routes messages to enabled Web Bot aliases. Configure it under Admin Center → 消息网关 (Messaging gateways) or in the project `.env`:

```env
TELEGRAM_ENABLED=true
TELEGRAM_BOT_TOKEN=<token-from-BotFather>
TELEGRAM_ALLOWED_USER_IDS=123456789,987654321
TELEGRAM_BROADCAST_COMPLETIONS=false
```

Restart the application after saving these settings. The gateway accepts private text messages from the Telegram numeric user-ID allowlist, which is separate from Web `ALLOWED_USER_IDS`. An empty allowlist disables access. The bot token is treated as a secret and is not stored in the Telegram state database or logs.

By default, selecting a bot/agent, sending a message, or opening its panel binds the Telegram private chat to that conversation. Final Web replies for the same `alias + agent_id + conversation_id` are then delivered once to Telegram. Intermediate status, traces, and cluster child-task progress are omitted. Switching Web conversations does not move the binding; open the Telegram panel again or start a new conversation there to bind the new one.

Enable `TELEGRAM_BROADCAST_COMPLETIONS` to notify every allowlisted private-chat user of final Web or Telegram replies. The originating Telegram chat receives its direct reply once. Other recipients receive a completion notification; long replies begin with a preview that can be expanded with the button or by replying `/expand`. Users bound to that conversation also receive continue, new-conversation, and open-Web actions. Delivery retries and expansion read persisted replies without executing the agent task again.

Replies render Markdown headings, emphasis, strikethrough, lists, quotes, links, and code as Telegram rich text and split long messages into segments. Delivery progress and full replies are persisted so unsent segments can resume after a service restart.

| Command | Action |
|---|---|
| `/start`, `/help` | List agents and quick actions |
| `to dev analyze this issue` | Send to `dev`'s current shared conversation |
| `to dev /new` | Start a new conversation while retaining history |
| `/config dev` | Show execution mode, model, reasoning effort, and cluster state |
| `/config dev model <value>` | Set the active mode's model |
| `/config dev reasoning <value>` | Set reasoning effort |
| `/config dev cluster on\|off` | Toggle bot-level clustering |
| `/expand` | Expand the replied-to preview, or the latest preview when sent alone |
| `/host` | Show backend and public-entry (frp/tunnel) status; reconnect frp/tunnel or restart the backend after confirmation |

Use `/host` (or the Host key) when the public entry fails. Telegram long-polls `api.telegram.org` over outbound HTTPS and does not depend on frp or the tunnel. The panel shows version, PID, running work, public-entry state, Hub heartbeat, and the latest error. Reconnect matches Admin Center's tunnel restart. Restart asks for confirmation, interrupts running tasks, is refused during an update handoff, and notifies the requester once the backend is back. The gateway runs inside the host process, so it cannot recover a hung or exited host.

The keyboard also provides status, stop, configuration, host, and help actions. Model and reasoning choices follow the active CLI configuration and are only suggestions: `/config` also accepts names outside the list, and the CLI itself decides whether they are valid. Changes apply to the next turn; active tasks keep their initial configuration. Telegram and Web share `(Bot, shared user, agent)` sessions and history, and Telegram cancellation uses the Web task and cluster cancellation flow. Open-Web actions require `WEB_PUBLIC_URL` or fixed public forwarding with the `/node/<node-id>/` prefix preserved. Check the token, allowlist, application restart, competing `getUpdates` clients, public URL, and WebSocket proxy when troubleshooting.

### Personal Weixin iLink Gateway

Orbit Safe Claw can connect a personal WeChat account through Tencent's iLink Bot API. Enterprise WeChat uses a separate adapter. An administrator can start QR login under Admin Center → 消息网关 (Messaging gateways). After confirmation, the Bot account ID, sensitive token, and API base URL are saved to the project `.env`; when the private-message allowlist is empty, the scanning user's iLink ID is added automatically. Restart the application after configuration changes:

```env
WEIXIN_ENABLED=true
WEIXIN_ACCOUNT_ID=<iLink Bot account ID from QR login>
WEIXIN_TOKEN=<iLink Bot token from QR login>
WEIXIN_BASE_URL=https://ilinkai.weixin.qq.com
WEIXIN_ALLOWED_USER_IDS=<comma-separated Weixin private user IDs>
```

The gateway uses HTTP long polling and does not require a public webhook. It accepts private text messages from allowlisted Weixin users and supports `/start`, `/help`, `to <alias> <text>`, `to <alias> /new`, `/config <alias>`, `/status`, and `/stop`. Send `/host` to view host status; send `/host restart`, then `/host restart confirm` within five minutes to confirm a backend restart. Weixin, Web, and Telegram share `(bot_id, shared_user_id, agent_id)` sessions and history; final replies follow conversation bindings, while trace events, status previews, and cluster child-task progress stay out of Weixin. A step-by-step [user guide](docs/user-guide/weixin-ilink-guide.md) is available in Chinese.

Ordinary WeChat groups, images, video, voice, files, cards, and message editing are outside the current scope. `WEIXIN_TOKEN` is excluded from API responses, frontend state, service logs, and the Weixin SQLite state database; the database stores the cursor, context tokens, conversation bindings, and recoverable delivery records. The Weixin and Telegram allowlists are independent.

### Administration and Extensions

- Admin Center manages user permissions, the single administrator account, invite codes, announcements, updates, and runtime status, and can request a backend restart. Its "restart and rebuild frontend" option first runs `npm run build` on the host (frontend dependencies and Node.js 22.13+ required) into a staging directory, replaces `front/dist` and restarts only when the build succeeds, and otherwise keeps the current frontend without restarting. An invite code carries the capabilities and Bots its registrants receive, and editing it affects only later registrations. A code can never grant the invite/user management capability, and a non-admin holding that capability can only grant capabilities and Bots it holds itself and cannot edit the admin account or account roles. A local `127.0.0.1` login can make one existing account the administrator while none is designated; a second one cannot be added.
- Admin Center’s Users and Invites tabs offer **运行模型评测** (`run_benchmarks`). Administrators have this permission. Guests and all invite presets omit it. An evaluation also requires chat permission, but no Bot. Granting permission consumes no quota. All accounts share the records, the scores of the pages and one ladder: every signed-in account except guests can view them, while starting, resuming, stopping and deleting evaluations, scoring pages and changing the ladder need this permission. Each question is answered in a new session and temporary folder that are deleted once it has a result. After an error or an interruption they stay for up to seven days, so that the question can go on. Evaluation calls count toward the cost and quota statistics like chat turns, and the Cost page lists them as 模型评测. Open **模型评测** in the Bot switcher to choose questions and models of the installed CLIs, check the plan without a model call, start it, follow its progress and compare models side by side. An interrupted, failed or stopped evaluation can be resumed, also with another version of the CLI. It asks only the questions without an answer, and you choose whether they go on in their sessions or start over in new ones. Finished records can be exported as one ZIP file and imported into another Orbit, with their results, answers and page scores. Records that are there already are not added again, and entering the ladder stays a choice of its own. Everybody who can view the records can export them, and importing needs **运行模型评测**. When you set up a new evaluation, **去掉已测题目** (leave out tested questions) lists earlier records; ticking one deselects the questions it has answered, also when they were part of another question set then. On the **天梯** (ladder) you choose which results enter. Reasoning, coding, seeing and space, instructions, knowledge, attention and the challenge have a board of 10,000 points each, and design has one of 5,000. The total is the sum of the eight, 75,000 in all. The first place shows 100 % and the others their share of its score. One table shows what every model can do. Each challenge question counts in its own area there, a click on a column sorts by it, and the first three of an area have a gold, silver or bronze medal. A click on a model opens a radar chart that compares it with the first place, or the first place with the second. No two models share a place: of equal scores, the one with fewer output tokens stands first. All results of a model count as one, whatever the CLI and thinking depth: its best answer to each question counts, and the page names the CLIs and depths that the score comes from. A model has a rank only once it was asked all questions. In the attention set, models find faults that lie far apart in programs of about 64K, 200K and 400K tokens, without tools. Questions that do not fit into the context window of a model are not sent. The challenge set has only five questions, all of them very hard: one each for reasoning, coding, seeing, following instructions and events of 2026. They earn points by how far a model came. The coding set has three projects that models repair in Docker containers without a network, so Docker has to be installed (Docker Desktop on Windows). The coding question of the challenge set is checked in such a container too. You score the two web pages of the design set yourself under **作品** (works), which names the models once all pages of an evaluation have a score. Evaluations support Codex exec, Claude Code, DeepSeek Harness, Antigravity and OpenCode. See the [evaluation protocol](bot/benchmarks/PROTOCOL.md).
- Administrators publish notices to their own users from the Announcements tab in Admin Center. New deployments start with an empty list. The active TCB app data directory stores content and read state under `announcements/`. Project release notes are available in the Update Center.
- The release ships eight preset themes: Steel Core, Apollo Plan, Mint Citrus, K-On, Cyberpunk, Deepseek, Mist Paper, and Ink Brass. Each preset defines its colors, material (corner shape, glass, light and shadow) and illustrations. Every account, including administrators, can only choose and apply these presets; editing, importing, deleting, and uploading theme resources are disabled. Signed-in accounts save their selected theme independently, while the login page keeps its preview choice in the current browser.
- Codex CLI usage can be aggregated by local calendar day, provider, and model; Claude subscription quota is tracked separately.
- The Cost page totals per-turn Codex and Claude cost over a chosen date range, broken down by user, Bot, or model.
- Cloudflare quick tunnels and fixed public forwarding support controlled mobile access.
- The **插件市场** (Plugin market) tab of the Plugins view lists the official plugin market, where you can install, update, downgrade or repair plugins. `PLUGIN_MARKET_URL` sets the market (default `https://www.rnncode.cn/plugin-market/v1/`), and `PLUGIN_MARKET_ENABLED=false` turns it off. Both can also be changed under Admin Center → Environment → Updates without a restart. Installs run as background host tasks, one at a time, and keep going if you leave the page. The host checks each `.ocp` package against the size and SHA-256 in the index. A package's `requirements.txt` is installed with the host Python into the plugin's own `.deps` directory, so the host environment is never changed; `PLUGIN_MARKET_PIP_INDEX_URL` selects a PyPI index. Updates keep the plugin's enabled state and settings, and a failed update leaves the previous version in place. The host refreshes the index after startup and every 6 hours but never installs on its own. Installing requires permission to run plugins; uploading an offline `.ocp` package also requires an administrator. Publishers build packages with `python -m bot.plugins.market pack` and a static market directory, ready to upload, with `build-index`. The protocol is described in `bot/plugins/market/PROTOCOL.md`.

## Support Matrix

### Release Packages

| Package | Best for | Runtime |
|---|---|---|
| Windows portable | Fast setup and portable/offline use | Bundles Python, Node.js, Git, and frontend assets |
| Windows installer | Conventional local installation | Installer checks and prepares dependencies |
| Linux x64 portable | Offline setup on Ubuntu 24.04 x86-64 | Bundles Python, Node.js, Git and frontend assets |
| Linux x64 source | Self-hosting on Linux | Uses system Python, Node.js, and Git |
| macOS universal | macOS source package | Uses system Python, Node.js, and Git |

### Execution Modes

| Mode | Primary target | Transport and presentation |
|---|---|---|
| `cli` | Codex exec / app-server, Claude, Antigravity, DeepSeek Harness, OpenCode | SSE: text, status, trace, and completion events |
| Cluster | All CLI backends above; per-bot configuration and per-conversation teams | Dynamic team setup, asynchronous delegation, polling, result messages, and model tiers |

## Security Boundary

> [!WARNING]
> Orbit Safe Claw can read and write workspace files, execute terminal commands, and operate Git. Never expose an unprotected instance directly to the public internet.

- Use account login and limit administrator privileges.
- Put public access behind a trusted reverse proxy, firewall, and TLS. The reverse proxy must support WebSocket.
- Never commit `.env`, a real `managed_bots.json`, or runtime data under `~/.tcb/`.
- Keep `TCB_DATA_DIR` outside the workspace to separate application data from project files.
- Orbit stores provider API keys encrypted and never shows them again. An agent has to read the key it uses, so the key is also kept as plain text in that agent's configuration file, readable only by the system user running Orbit. Accounts that can make an agent run commands may be able to read it.
- Closing a terminal tab terminates its shell. Old background terminal sessions do not survive a web-service restart.

## Basic Configuration

After the first installation, verify at least:

```env
CLI_TYPE=codex
CLI_PATH=codex
WORKING_DIR=C:\Users\YourName\project
WEB_ENABLED=true
ENDLESS_CONTINUE_DELAY_SECONDS=120
WEB_HOST=0.0.0.0
WEB_PORT=8765
```

Web login credentials are set during account registration. The administrator account created by the installer or designated in Admin Center has local administrator rights.

CLI types and default commands are listed below. `CLI_PATH` / `cli_path` also accepts the executable's full path.

| `CLI_TYPE` / `cli_type` | Default command | Execution |
|---|---|---|
| `codex` | `codex` | `codex exec` with JSON events |
| `codex_server` | `codex` | Persistent `codex app-server --stdio`, under `execution_mode=cli` |
| `claude` | `claude` | Claude CLI |
| `antigravity` | `agy` | Antigravity print / stream-json, with ACP for image questions in evaluations |
| `deepseek` | `dsh` | DeepSeek Harness headless / JSONL, with ACP for image questions in evaluations |
| `opencode` | `opencode` | OpenCode V2 `opencode run` / JSONL |

DeepSeek Harness works with both the npm package and the official Desktop app. The npm package uses the local Node.js; install it under [Agent services](#agent-services) or with `npm install -g @deepseek-ai/dsh`. With the Windows Desktop app, register the command under `Manage dsh Command → Install` (see the official [Terminal command](https://github.com/deepseek-ai/deepseek-harness/blob/master/apps/desktop/README.md#terminal-command) notes) or enter the full path in Orbit, for example `D:\Programs\dsh\resources\runtime\cli\bin\dsh.cmd`; it uses the app's bundled runtime and keeps working after the Desktop window is closed. Orbit looks for `dsh` in this order: an explicit full path, `PATH`, the Windows npm directory, then the Desktop installation record.

DeepSeek Harness supports provider, model, and reasoning-effort selection in chat and local clusters. Orbit reads the dsh profile catalog, lists the models and reasoning levels of the selected provider, and ends each list with a Custom entry that accepts any name (the Harness itself rejects names it does not know) and keeps a plain model input when a provider has no enumerable models. An empty value uses the Harness configuration. Selections are stored per Bot and applied through a per-invocation patch while preserving global Harness configuration. Changing the provider or model keeps the current session and its history.

Desktop execution temporarily bridges the Desktop profile's `agent-default-model`, `credentials`, `llm-pi-ai`, and `llm-deepseek` entries into headless execution. Catalog and diagnostic surfaces expose provider/model metadata only; credential contents stay out of API responses, stdout, stderr, and history. Catalog failures keep the current selection and static model candidates available.

Before a Desktop cluster or remote turn, Orbit confirms through `--dump-config` that the MCP entries reach the headless configuration and otherwise refuses the turn while ordinary chat keeps working. MCP turns on Desktop have not been re-verified on a Windows machine.

OpenCode requires V2 (2.0 or later). The default command `opencode` skips V1 on `PATH` and also looks in OpenCode's usual install directories and for the `opencode-cli` bundled with the Desktop app; a full path works too. Chat options select the provider, model, and reasoning effort in turn, and switching keeps the current OpenCode session. Unless the approval bypass (`yolo`) is on, local edit and shell tools are disabled and `.env` files cannot be read, while the MCP tools Orbit provides remain available. Chat sessions also appear in OpenCode Desktop; sessions for cluster child tasks, chat translation, and commit-message generation are archived right away.

Commit-message generation can use a local CLI or the LLM API; the CLI option supports Codex, codex server, Claude, and OpenCode, but not Antigravity or DeepSeek Harness. The model must reply with a fixed JSON object (`type`, `scope`, `subject`, `body`) that Orbit assembles into a Conventional Commits message; any other reply fails the generation, and a smart commit then stages and commits nothing. Chat translation can likewise switch between the LLM API and a local CLI; its CLI type, path, and parameters are configured on the Admin Center translation page, independently of each Bot's CLI, and all six CLI types are available. The translation prompt is built in (`bot/web/translation_prompt.py`); the translation page only chooses the target language for questions and for answers. The model must reply with a fixed JSON object, and a reply in any other format keeps the original text. When a question's translation fails (including timeouts, but not when the model finds nothing to translate), the original is sent by default; the page can instead make Web questions wait until the user chooses to translate again, send the original or stop the task, while Telegram, Weixin and scheduled turns always send the original.

`cli_params.codex_server` and `cli_params.codex` keep separate settings with the same parameter definitions and defaults. Switching backends preserves both. Global extra arguments also use separate keys, for example `CLI_GLOBAL_EXTRA_ARGS={"codex_server":["-c","model_reasoning_effort=high"]}`. Both backends share Codex history, model-parameter, and cost semantics.

Application data defaults to `~/.tcb/orbit-safe-claw`; `TCB_DATA_DIR` overrides that directory. Plugins and chat history use their own directories under `~/.tcb`. After a storage migration, the locator at `~/.tcb/storage.json` determines the active roots, and a conflicting `TCB_DATA_DIR` prevents startup for source installations. Windows and Linux portable packages use a separate `.tcb` storage root inside the package, so a host user's migrated locator is not imported. Portable packages place application data under the package's `data/` directory; after a portable migration, the package locator determines the application data directory.

The execution details list reads previews from the workspace database. Expanding a tool result reads the selected event in full. Older turns build their previews on the first request that needs them for a list or its counts. The default write format is 3.2.0 plaintext.

<details>
<summary>Enable large tool-result compression for all sessions and restore plaintext</summary>

Run these commands from the installation directory with the host's storage configuration. Use a project directory or a 64-character history key for `$workspace`. Point `--rollback-install` at the separately retained program that will actually serve as the rollback installation. Before enabling writes the command runs that program's reader against a temporary database with plaintext and v1 zlib events. Managed updates also check the actual pre-update reader hashes. The same check applies when skipping releases.

```powershell
$rollback = 'D:\Orbit\rollback'
python -m scripts.trace_body_compression enable --all --rollback-install $rollback
python -m scripts.trace_body_compression status
```

`--all` synchronizes the setting to existing workspace databases for their default chats, named chats and gateways that share history. Backends with global-setting support automatically apply it to future workspaces as well. The `all_sessions` field in `status` reports the deployment setting. Use `enable --workspace $workspace --rollback-install $rollback` for a single workspace or `disable --workspace $workspace` to exclude it. Reapplying `enable --all` selects every workspace.

Compression covers live `tool_result` events appended after activation, including later updates to those events. A summary and its original JSON must total at least **64 KiB in UTF-8** and save space including framing and SHA-256. Previews are stored separately. A changed writer or rollback-reader fingerprint returns subsequent writes to plaintext until re-enabled. Disabling stops new compression and leaves existing encoded bodies readable.

The tested compatible reader (`0c412028`) can read mixed history and continue writing plaintext. Before reverting to original 3.2.0 (`395c3d850115`), disable all compression, expand existing encoded bodies in each affected workspace, then check the entire active history directory.

```powershell
python -m scripts.trace_body_compression disable --all
$workspace = 'D:\Projects\example'
python -m scripts.trace_body_compression verify --workspace $workspace
python -m scripts.trace_body_compression restore --workspace $workspace --batch-size 8
python -m scripts.trace_body_compression check-legacy
```

`restore` decodes, verifies, writes and reads back each batch in one SQLite transaction. Pass `--max-batches 1` to process one batch. Repeating the command resumes the remaining records. `check-legacy` includes archived Bots and unlisted workspaces. Exit code 0 confirms that every switch is off, all databases were checked and the compressed count is zero. You can then switch to original 3.2.0 with the history written during the upgrade intact.

</details>

Tool results often embed screenshots as base64 text. Each image (a canonical base64 run of at least 4,096 characters that decodes to PNG, JPEG, GIF or WebP) is stored once per workspace history database as raw bytes, and the record keeps an `orbit-trace-blob:v1:<sha256>` marker in its place; reads return the original text. After an upgrade the host moves the images of older records in background batches, and the freed space is reused by later history.

<details>
<summary>Inspect chat history databases, return free space to the disk, and write images back before a rollback</summary>

```powershell
python -m scripts.chat_store_maintenance status
python -m scripts.chat_store_maintenance compact --vacuum
python -m scripts.chat_store_maintenance restore-images
```

`status` lists each workspace database's file size, free pages and stored images. `compact` finishes the migrations the host runs in the background; with `--vacuum` it also rewrites each database file to return free pages to the disk, which needs free space of about twice the file size. `restore-images` writes the images back into the records; run it before switching to a program version without image storage, which otherwise shows the markers instead of the image data in expanded tool results. `--vacuum` and `restore-images` require the host to be stopped; every command accepts `--workspace` to process one workspace.

</details>

<details>
<summary>Archive chat history from temporary pytest workspaces</summary>

Run these commands from the installation directory. Choose a new batch directory on the same volume as chat history, outside the storage roots and repository. The local date passed to `--before` is exclusive. The scan checks the workspace hash and the `pytest-of-*/pytest-<number>/test_*` path. It protects workspaces referenced by the main Bot, every managed profile and persisted sessions.

```powershell
$batch = 'H:\orbit-safe-claw-archives\pytest-history\batch-01'
python -m scripts.archive_pytest_history scan --batch-dir $batch --before 2026-10-30
python -m scripts.archive_pytest_history archive --batch-dir $batch
python -m scripts.archive_pytest_history verify --batch-dir $batch
python -m scripts.archive_pytest_history detach --batch-dir $batch
python -m scripts.archive_pytest_history report --batch-dir $batch
```

`verify` reads back the ZIPs and restores sample SQLite databases. On Windows, `detach` rechecks references and file fingerprints, then atomically moves exclusively accessible directories into the batch's `quarantine/`. Rerun the command to resume an interrupted move. Retaining the quarantine copies frees zero bytes on the volume. The `workspaces` table in `manifest.sqlite3` records workspace keys, file inventories, outcomes and skip reasons.

Run `python -m scripts.archive_pytest_history restore --batch-dir $batch --workspace <key>` to restore one workspace from its ZIP. An existing destination reports a conflict. Add `--to <isolated-directory>` to restore and verify an independent copy.

</details>

<details>
<summary><strong>Manage multiple bots</strong></summary>

Create a local `managed_bots.json` based on `managed_bots.example.json`:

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

Managed Bot profiles use JSON booleans for `enabled` and `archived`, which default to `true` and `false` respectively. The loader also accepts a legacy top-level array, the strings `"true"` and `"false"`, and numeric or quoted `0` and `1`. If either flag is invalid, the host skips that Bot and logs its alias and field. Saving other Bots preserves the original record. After you correct the value, that Bot loads on the next startup.

The optional `display_name` is a free-form Bot name in any language, up to 64 characters. The Web UI, browser notifications and the Telegram/Weixin target lists show it in place of the alias, and fall back to the alias when it is empty. The alias remains the Bot's identifier for URLs, storage and `to <alias>` commands. Set the name in the agent manager or with `PATCH /api/admin/bots/{alias}/display-name`.

</details>

## Advanced Configuration

### Model Cost Estimates

Context details show a cost calculated from `bot/data/model_prices.csv`. Prices are per million tokens, with currency in the `currency` column: CNY (RMB) for DeepSeek, GLM, Kimi, MiniMax, Qwen, Hunyuan and StepFun, and USD for the other default models. Input, cache reads, cache writes, and output are priced separately; reasoning is not charged again on top of output. The optional one-hour cache-write rate (Claude and Kimi) is used when that duration is reported.

Models match the CSV's `model` column exactly. Add aliases or dated model IDs as rows, or set `MODEL_PRICES_FILE` in `.env` to use another CSV. Changes apply to subsequent calculations; saved replies retain their cost snapshots. Missing prices, invalid tables, or incomplete usage leave the estimate unavailable. Codex and Claude turns on a third-party provider chosen under [Agent Services](#agent-services) show no cost either and are left out of the Cost page.

Each Codex exec turn is priced from its own tokens: the increase in the cumulative token counter in the local Codex session log between the start and end of the turn, at that turn's model price. A turn you stop is charged only for model responses that completed (it has no cost if stopped before the first one) and does not affect the next turn, and a mid-session model change prices each turn at its own model. When the session log cannot be read (for example in a remote workspace), the older method applies: the session's cumulative `turn.completed` usage is priced, and message details show the increase over the session's last cumulative amount, skipping turns without a cost and excluding per-turn amounts shown in between; a lower amount is shown as is. Codex app-server already prices each turn's own usage. Claude uses the cost Claude Code itself reports in USD instead of the price table: the amounts of every `result` event in one CLI invocation are summed, so continuations after background-task notifications, subagents and every model used are included. Older Claude Code versions without that amount fall back to pricing the terminal usage from the table, and a run interrupted before any `result` keeps a table-based partial estimate. DeepSeek Harness prices deduplicated step usage at the end of each turn, with separate uncached-input and cache-read buckets. Both explicit model choices and inherited Harness defaults are supported; interrupted or failed runs retain priceable reported usage as partial estimates. OpenCode sums the cost (USD) it reports for each step of the turn; without a reported amount, the turn is priced from OpenCode's own model catalog, then from the price table. Antigravity has no cost estimate. Cluster child costs stay with their individual replies.

DeepSeek uses [official peak CNY prices](https://api-docs.deepseek.com/zh-cn/quick_start/pricing/) checked on 2026-12-30. Per million tokens, uncached input / cache reads / output cost 2 / 0.04 / 8 yuan for `deepseek-flash` (and `deepseek-v4.1-flash`) and 9 / 0.30 / 27 yuan for `deepseek-v4-pro`, with no separate cache-write charge. Official off-peak prices are half these rates; this fixed-rate CSV estimate does not switch by time of day. Other default prices are the official standard rates at the time each row was entered, with references in `source_url`. Subscription charges and additional long-context, speed, region, or tool pricing rules are not applied automatically; adjust the table for your provider's rates.

### Git Command Time Limits

The Git page gives every Git command a time limit. A command that exceeds it is terminated and reported as "Git 命令超过资源预算: timeout". The limit is Orbit's own; Git has no overall time limit. Three limits can be changed under Admin Center → Environment → Advanced or in `.env`, and apply to the next command without a restart:

| Variable | Default | Commands |
|---|---|---|
| `TCB_GIT_LOCAL_TIMEOUT_SECONDS` | 10 s | Local commands that neither write the index nor use a remote: `status`, `diff`, `log`, `ls-files`, `rev-parse`, etc. Raise it for very large repositories or slow disks |
| `TCB_GIT_INDEX_WRITE_TIMEOUT_SECONDS` | 300 s | Commands that write the index: `add`, `commit`, `merge`, `checkout`, `reset`, `stash`, etc.; never lower than the local limit |
| `TCB_GIT_REMOTE_TIMEOUT_SECONDS` | 300 s | `fetch`, `pull`, `push` and other commands that contact a remote |

A timed-out untracked-file listing (`ls-files`) is only marked as truncated and does not make the page report an error.

<details>
<summary><strong>Fixed public address with an frp reverse proxy</strong></summary>

A server with a fixed public IP can forward traffic to machines behind NAT through frp. Every machine must have a unique node path, and the complete `/node/<node-id>/` prefix must be preserved:

```text
http://<public-ip>:18088/node/<node-id>/
```

Local `.env`:

```env
TCB_NODE_ID=my-laptop
WEB_BASE_PATH=/node/my-laptop
WEB_PUBLIC_URL=http://<public-ip>:18088/node/my-laptop
WEB_FIXED_PUBLIC_FORWARD_ENABLED=true
WEB_FIXED_PUBLIC_FORWARD_URL=http://<public-ip>:18088/node/my-laptop
TCB_HUB_FRPS_PORT=7000
TCB_HUB_FRPS_TOKEN=<frps-token>
TCB_HUB_NODE_TOKEN=<random-node-token>
TCB_HUB_FRPC_PATH=frpc
TCB_HUB_FRPC_AUTOSTART=true
```

`frps.toml` on the fixed-IP server:

```toml
bindPort = 7000
vhostHTTPPort = 18765
auth.token = "<frps-token>"
transport.tcpMuxKeepaliveInterval = 3600
```

frp's multiplexing keepalive probe must be answered within 10 seconds or the whole tunnel is torn down, and on a slow link a large upload can be queued ahead of the reply, so the upload fails midway. Both frps and the frpc configuration Orbit generates therefore send that probe only once an hour, and frpc enables frp's own heartbeat (90-second timeout) to detect dead connections. Restart frps after editing `frps.toml`. Do not set `transport.heartbeatTimeout` on frps unless every frpc connected to it sends heartbeats.

Nginx must preserve the node path and support WebSocket:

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

Allow inbound traffic on `18088` and `7000`. `WEB_BASE_PATH` must match the reverse-proxy path exactly. Rebuild the frontend and restart the web service after changing the path. If a Web-managed frpc fails to start or exits unexpectedly, Orbit retries three times with a five-second delay; if it still cannot recover, it retries every ten minutes until it recovers or fixed forwarding is stopped manually.

</details>

<details>
<summary><strong>Codex CLI usage statistics</strong></summary>

Collection can be enabled or disabled immediately on the Admin Center Usage page. It is disabled by default and only measures regular Codex CLI processes launched by Orbit after collection is enabled. It does not backfill history or include Claude, inline completion, manually launched terminal processes, or turns on a chosen third-party provider.

Usage is aggregated by date, provider, and model. Data is stored in `~/.tcb/orbit-safe-claw/codex-usage/usage.sqlite3` by default and does not store per-turn prompts, authentication headers, or API keys.

Claude quota shares the Usage page with Codex, with an in-page switcher between the two; Claude has its own collection switch, also disabled by default, and shares the same database with separate data. It records the last `rate_limit_event` from each stream-json turn of a regular Claude CLI process: the 5-hour, weekly, and overage-included weekly windows, with the weekly trend shown. The plan type comes from `claude auth status --json`; only the login method, API provider, and subscription type are kept. Turns without stream-json output or API-key or Bedrock/Vertex logins are not recorded.

Machines signed in to the same account can merge their quota curves. **Export samples** on the Usage page downloads the Codex and Claude samples stored on this host within the currently queried date range (server-local days, matching the chart) as one JSON file; **Import samples** on another host merges that file into the same curves. A sample is identified by its quota window and millisecond timestamp, so importing a file twice, or receiving a host's own samples back through another host, adds nothing. Imported samples keep the label of the machine that took them (`TCB_NODE_ID`, otherwise the hostname), which the chart tooltip shows; **Remove imported** deletes them without touching samples collected locally. Quota percentages from different accounts cannot be merged, so import only files from hosts using the same account.

With several turns running at once, an older quota reading can arrive seconds to a minute or two after a newer one and look like quota coming back. The chart leaves such readings out: a drop in usage of at most 5 percentage points within 5 minutes in the same quota window. Larger drops (refills) and drops that last are shown as usual, and every sample stays stored and exportable.

</details>

<details>
<summary><strong>Codex and Claude cost statistics</strong></summary>

The Cost page sits to the right of Usage in the Admin Center, with separate Codex and Claude views and a separate statistics switch for each, both disabled by default. Once enabled, Orbit records one cost estimate per turn when the turn ends (see [Model Cost Estimates](#model-cost-estimates) for how it is calculated); history is not backfilled. While disabled, nothing is read from or written to the database, and existing records remain queryable. Interrupted or failed turns are recorded as partial estimates from the usage reported so far.

Cluster sub-agent costs are added to their Bot and are not shown separately. They are attributed to the account that queued them, as are the main agent's automatic wake-up turns that process their results.

Choose a date range (today, last 7/30/90 days, all, or custom dates) and a granularity (auto, hour, day, week, month), then view a stacked trend and a ranking by user, Bot, or model, compared with the previous period of the same length; the chart can switch to a table. Different currencies are shown separately and never converted. Buckets follow server-local time.

Data is stored in `~/.tcb/orbit-safe-claw/cost-stats/cost.sqlite3` by default and holds only amounts, models, Bots, acting accounts, and session identifiers, never prompts or replies. Each query is aggregated once in SQLite and briefly cached in memory until a new record is written.

</details>

<details>
<summary><strong>Choose the web terminal shell</strong></summary>

```env
WEB_TERMINAL_SHELL_PATH=/usr/bin/zsh
```

Windows example:

```env
WEB_TERMINAL_SHELL_PATH=C:\Program Files\PowerShell\7\pwsh.exe
```

This setting only controls the shell inside the web xterm. It does not launch an external GUI terminal.

</details>

## Updates

Admin Center provides “Check → Prepare → Apply”. With automatic checks enabled, the host checks at startup and every 6 hours; a newer release is only prepared, and an administrator explicitly confirms application. A cancelled release, or one that failed after its download completed, is not prepared again automatically; only interrupted downloads are retried. Cancelling stops running dependency installs and frontend builds; retrying reuses the previous partial or complete download. Jobs survive page refreshes, disconnects and ordinary restarts, and are isolated by installation directory even when installations share an application-data root.

The official Windows source launchers (`start.bat` / `start.ps1`), Windows portable launcher and Linux/macOS `start.sh` hand control to an independent executor. Exit `75` requests an ordinary restart; exit `76` applies a confirmed job. Direct `python -m bot` and unknown supervisors support checking and preparation; Admin Center shows the official command for that installation.

Preparation checks versions, platform, package kind, SHA-256, the file manifest and local modifications, then prepares dependencies and frontend assets in separate directories. Portable packages contain the runtime. Offline source upgrades require compatible installed dependencies or local pip resources. Local frontend builds require Node.js 22.13+ and use `npm ci`; incompatible deployment paths with rebuilding disabled prevent application.

Wait for agents, cluster tasks and storage migration to finish before applying. The service disconnects temporarily, and only files whose content changed are replaced. Success requires a new instance with the expected version, job identity, local health response and complete frontend resources; health confirmation waits up to 180 seconds by default (`TCB_UPDATE_HEALTH_TIMEOUT_SECONDS`, 30–1800). Failure restores the old program and environment and verifies them again. After a successful update, open pages prompt a reload to load the new interface. A `recovery_required` result includes a recovery command; retain the job directory and logs (Admin Center shows the `preparation.log` and `runner.log` paths), resolve the reported conflicts, and run that command.

Updates protect `.env`, real Bot configuration, storage-locator data, plugins, history, and attachments. Update manifests manage program files only. Program recovery preserves user data. Unverified or incompatible data migrations prevent automatic application before shutdown.

For the first upgrade from a version without this executor, extract the full new release outside the installation and use its `scripts/update_bootstrap.py`. Verify the release SHA-256 and run with the new portable Python or an available source-installation Python:

```powershell
powershell -ExecutionPolicy Bypass -File C:/upgrade/new/scripts/update_bootstrap.ps1 -RepoRoot C:/OrbitSafeClaw -WorkDir C:/upgrade/session -Package C:/upgrade/new-release.zip -Sha256 <NEW_SHA256> -Python C:/upgrade/new/runtime/python/python.exe -HealthUrl http://127.0.0.1:8765/api/health
```

For a source installation, set `-Python` to its available Python executable. Linux/macOS run `python scripts/update_bootstrap.py` from the extracted release with the equivalent `--repo-root`, `--work-dir`, `--package`, `--sha256`, and `--health-url` options. Use the actual local port and path prefix for the health URL. Installations without Git or a previous file manifest also require `--baseline-package <ORIGINAL_RELEASE> --baseline-sha256 <ORIGINAL_SHA256>` (`-BaselinePackage` and `-BaselineSha256` in PowerShell) to establish program-file ownership; modified files remain conflicts. After preparation, exit the old service yourself, then run the printed apply command containing `--resume --apply --host-stopped`. The tool also prints an independent recovery command. Retain the bootstrap workspace until application or recovery has been verified.

If an old `.update-apply-*` transaction is detected, exit the old host, run `python -m bot.updater recover-legacy --repo-root <OLD_INSTALLATION> --host-stopped` from the extracted new release, then prepare again. Missing backups or uncertain target ownership preserve the recovery materials and return `recovery_required`.

Each installation permits one host at a time; after a storage move, the new host reports the current task-state location to its launcher. Update job directories (`updates/<installation>/jobs`, containing dependency environments, staged files and recovery backups) are installation program material; a storage migration leaves them in the original data directory, so do not delete them manually. When a new preparation starts, or after an update succeeds or rolls back, finished job directories older than 24 hours are removed automatically if no update state, running interpreter or executor references them and their transaction backups were conclusively released; nothing is pruned during handoff, application or recovery.

The generated `.env` includes:

```env
APP_UPDATE_REPOSITORY=https://github.com/Augustusjk2008/telegram-cli-bot
```

In Admin Center → Environment → Updates, set the update source address to a full HTTP(S) latest-release API URL, such as `https://updates.example.com/releases/latest`. Requests use that URL directly, including custom domains and proxy addresses. The endpoint must return GitHub Releases-compatible JSON with `tag_name` and `assets` (each with `name` and an absolute `browser_download_url`); `body` and `html_url` are optional. The package and its matching `.sha256` file are downloaded from the returned asset URLs.

Full GitHub repository URLs (including `.git`, `/releases` and `/releases/latest` suffixes) resolve to the latest-release API. Existing `owner/repo` values remain supported. Restart the backend after saving the configuration.

## Project Layout

```text
.
├─ bot/                    # Python backend, Web API, bots, plugins
├─ front/                  # React/Vite workbench frontend
├─ examples/plugins/       # Example plugins and file viewers
├─ tests/                  # Backend and integration tests
├─ scripts/                # Installation, build, and helper scripts
├─ deploy/                 # Deployment files
├─ install.*               # Installation entry points
├─ start.*                 # Startup entry points
├─ managed_bots.example.json
├─ LICENSE / NOTICE        # Apache-2.0 and copyright notice
├─ THIRD_PARTY_NOTICES.md  # Third-party license inventory
├─ TRADEMARKS.md           # Project name and logo policy
├─ CONTRIBUTING.md         # Contribution guide and licensing terms
└─ AGENTS.md               # Coding-agent conventions
```

Local runtime files include `.env`, `managed_bots.json`, `front/dist/`, and `~/.tcb/orbit-safe-claw`. Do not commit real configuration or runtime data.

## Development and Verification

Run the backend from source with `python -m bot`. The checks to run before submitting are listed in [CONTRIBUTING.md](CONTRIBUTING.md); frontend development, browser tests, and npm commands are described in [front/README.md](front/README.md) (in Chinese), and coding-agent conventions in [AGENTS.md](AGENTS.md).

Windows is the primary platform, with Linux and macOS installation and startup scripts maintained alongside it. Layout changes should include browser-level checks. Release-package changes should run the backend test suite, frontend gate, lint, and production build.

## License, Branding, and Contributions

Original project code, documentation, and logo artwork are licensed under the [Apache License 2.0](LICENSE); see [NOTICE](NOTICE) for copyright attribution. The license permits commercial use, modification, and redistribution and includes an express patent grant, subject to its notice, change-marking, and other conditions.

Third-party components remain subject to their own licenses; see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). Production builds generate `front/dist/THIRD_PARTY_LICENSES.txt` from the frontend modules actually emitted and include it in release archives. The `Orbit Safe Claw` name and the logos in `front/public/assets/app-logo*.svg` are project marks. The copyright license for the logo files does not confer trademark rights, endorsement, or official status, and Apache License 2.0 does not grant permission to brand a fork or derivative product with them. See [TRADEMARKS.md](TRADEMARKS.md) for permitted uses and permission requests.

Read [CONTRIBUTING.md](CONTRIBUTING.md) before submitting changes. Unless explicitly stated otherwise in writing, contributions intentionally submitted for inclusion are provided under Apache License 2.0.

## Getting Help

- Downloads and versions: [GitHub Releases](https://github.com/Augustusjk2008/telegram-cli-bot/releases)
- Bugs and feature requests: [GitHub Issues](https://github.com/Augustusjk2008/telegram-cli-bot/issues)
- Configuration examples: `.env.example` and `managed_bots.example.json`
- Testing policy: [CONTRIBUTING.md](CONTRIBUTING.md)

If Orbit Safe Claw helps you, consider leaving a Star or sharing your use case through an Issue.
