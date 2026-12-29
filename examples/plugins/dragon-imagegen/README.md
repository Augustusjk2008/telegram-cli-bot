# Dragon 生图（RNN Code）

面向 **RNN Code New-API Dragon 系列模型**的 Orbit 插件。在 Orbit 插件市场安装启用后，宿主会自动为本地 **Codex / Codex Server** 会话挂载 `generate_image` MCP 工具，无需手动编辑 `~/.codex/config.toml`。

## 零配置机制

插件使用 Python 3.10+ 标准库实现（零外部依赖），默认按以下顺序自动解析接口地址与 API Key：

1. 插件设置面板中填写的 `apiKey`（配合 `baseUrl` / 环境变量 / Codex 配置 / `https://www.rnncode.cn/v1`）；
2. 环境变量 `DRAGON_IMAGEGEN_API_KEY` / `NEWAPI_API_KEY` / `OPENAI_API_KEY`；
3. `$CODEX_HOME/config.toml` 当前激活 provider（支持 `profile` 覆盖）中的 `experimental_bearer_token`、`env_key` 或 `http_headers.Authorization`；
4. `$CODEX_HOME/config.toml` 中 `[model_providers.rnncode]` 的密钥与接口地址；
5. `$CODEX_HOME/auth.json` 中的 `OPENAI_API_KEY`。

## 可选设置

在 Orbit 的「插件 → Dragon 生图」设置中可调整：

- **默认模型**：`dragon-6.3a`（推荐）、`dragon-6.2s`、`dragon-6.1t`
- **默认画质**：`high`、`medium`、`low`、`auto`
- **默认尺寸**：`auto`、`1024x1024`、`1024x1536`、`1536x1024`
- **默认输出格式**：`png`、`webp`、`jpeg`
- **默认输出目录**：留空时保存到当前工作区 `generated_images/`
- **连接覆盖**：`baseUrl`、`apiKey`（留空自动读取 Codex 的 `rnncode` 配置）

## 宿主版本要求

- 需要 Orbit `>=3.2.6`（支持 `plugin.json` 的 `mcpServers` 自动注入与配置热重载）。
