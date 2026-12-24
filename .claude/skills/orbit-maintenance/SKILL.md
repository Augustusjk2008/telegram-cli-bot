---
name: orbit-maintenance
description: Use when changing Orbit Safe Claw CLI execution, agent sign-in and third-party providers, cluster, session/history flow, remote workspace/terminal/Git bridge, plugin runtime or manifests, installation, updater, release packaging, or their focused tests.
---

# Orbit Maintenance

Load only the reference for the subsystem being changed. Do not read every reference by default.

## Route by subsystem

- Codex exec/app-server, Claude, Antigravity, OpenCode, shared cluster contracts, context usage and session history: read [references/cli-agent.md](references/cli-agent.md).
- DeepSeek Harness CLI configuration, headless JSON, MCP patch injection, session/history and support boundaries: read [references/deepseek-harness.md](references/deepseek-harness.md); read the CLI reference when changing shared cluster behavior.
- Installing agents, their official accounts and third-party providers, what Orbit writes into their configuration, the provider of a launch, and turns that fail because of it: read [references/agent-providers.md](references/agent-providers.md).
- Remote workspace, SSH transport, remote MCP, remote Git and terminal isolation: read [references/remote-workspace.md](references/remote-workspace.md).
- Plugin manifests, registry, runtime, Host API, runtime installers, view sessions, artifacts/audit and bundled plugins: read [references/plugin-system.md](references/plugin-system.md).
- Install/start scripts, runtime paths, updater, release packaging: read [references/release-runtime.md](references/release-runtime.md).

If a change crosses subsystems, read only the references for the affected boundaries.

## Workflow

1. Identify the affected runtime contract and its consumers.
2. Read the routed reference completely, then inspect the named source and current tests. Resolve outdated documentation against current source, pinned dependencies and tests; update the affected guidance in place.
3. Preserve existing routes, event shapes, persistence, permissions and user-visible behavior unless the task explicitly changes them.
4. Add tests and choose checks by the Verification rules of the root `AGENTS.md`.
5. For documentation, verify commands, links and implementation claims; expand testing when behavior changes or unresolved concerns require it.
6. Report changed files, verification evidence and any unverified boundary.
