# Dragon 生图（RNN Code）

面向 **RNN Code New-API Dragon 系列模型**的 Orbit 插件。在 Orbit 插件市场安装启用后，宿主会自动为本地 **Codex / Codex Server** 会话挂载 `generate_image` MCP 工具，无需手动编辑 `~/.codex/config.toml`。

## 零配置机制

插件使用 Python 3.10+ 标准库实现（零外部依赖），默认按以下顺序自动解析接口地址与 API Key（不从 `plugin.json` 读取明文密钥）：

1. 环境变量 `DRAGON_IMAGEGEN_API_KEY` / `NEWAPI_API_KEY` / `OPENAI_API_KEY`；
2. `$CODEX_HOME/config.toml` 当前激活 provider（支持 `profile` 覆盖）中的 `experimental_bearer_token`、`env_key` 或 `http_headers.Authorization`；
3. `$CODEX_HOME/config.toml` 中 `[model_providers.rnncode]` 的密钥与接口地址；
4. `$CODEX_HOME/auth.json` 中的 `OPENAI_API_KEY`。

## 插件设置（共 2 组 7 项）

- **生成默认偏好**：
  - **默认尺寸**：`auto`、`1024x1024`、`1536x1024`、`1024x1536`
  - **默认画质**：`auto`、`low`、`medium`、`high`
  - **默认格式**：`png`、`webp`、`jpeg`
  - **默认背景**：`auto`、`opaque`、`transparent`（仅 PNG/WebP）
- **模型与保存**：
  - **Dragon 模型**：`dragon-6.3a`（推荐）、`dragon-6.2s`、`dragon-6.1t`
  - **同名直接覆盖**：默认关闭（自动保存为 `-v2`、`-v3`，避免改图误覆盖原图）
  - **默认输出目录**：留空时保存到当前工作区 `generated_images/`

## MCP 进阶入参（对话中按需触发）

以下参数不占用设置页空间，在 Orbit 对话中直接提需求时由 Codex 自动传入：

- `action`：`auto` / `generate` / `edit`
- `output_compression`：`0–100` 整数（仅 `webp` / `jpeg` 生效）
- `moderation`：`auto` / `low`
- `mask_image_path`：本地带 Alpha 通道的 PNG 蒙版图路径，用于局部重绘
- 自定义 `size`：支持合法 `WIDTHxHEIGHT`（16 的倍数、最大边长 ≤ 3840、长宽比 ≤ 3:1、总像素 655,360–8,294,400；注：上游 ChatGPT Codex `/responses` 当前实际会将渲染最大边长钳制在约 1536px）

## 宿主版本要求

- 需要 Orbit `>=3.2.6`（支持 `plugin.json` 的 `mcpServers` 自动注入与配置热重载）。
