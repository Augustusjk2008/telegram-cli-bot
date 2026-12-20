# Plugin System

## Modules and data

- Plugins live under `get_tcb_home_root()/plugins`, by default `~/.tcb/plugins`, and follow the locator after storage migration. Overriding only the app data directory with `TCB_DATA_DIR` does not change the plugin root.
- Manifest: `bot/plugins/manifest.py`, `models.py`; registry/file matching: `registry.py`; process and Host API: `runtime.py`, `host_api.py`; orchestration, view sessions, cache, artifacts and audit: `service.py`, `view_sessions.py`, `artifacts.py`, `audit.py`; allowlist-constrained external runtime installation: `runtime_installers.py`.
- Web route registration: `bot/web/routes/plugin_routes.py`; permissions and input validation: `bot/web/plugin_api_service.py`; server handler: `bot/web/server.py`.
- Bundled plugins come from `examples/plugins/`; for installation and sync see `installer.py` and `catalog.py`. Temporary artifacts and audit currently live in `repo_root/.plugins/artifacts` and `repo_root/.plugins/audit` respectively; storage migration excludes that repository directory.

## Installation and refresh

- The CLI `python -m bot.plugins.installer --repo-root <repo> --all`, or repeated `--plugin <id>`, installs the example plugins; installed ones are skipped by default, and `--force` overwrites explicitly. Web install, uninstall and configuration changes require `run_plugins`, and listing requires `view_plugins`; a custom `sourcePath` additionally requires a local request, a local administrator and development mode. Directory installation discovers `plugin.json` recursively and first checks for duplicate IDs/target directory names; each plugin in the result carries `previousVersion` and an `installOutcome` derived from the version before installation (`installed`/`upgraded`/`reinstalled`/`downgraded`, compared by SemVer, with version changes that cannot be ordered recorded as `upgraded`), and after a Web installation finishes a result dialog shows the count of each category.
- On service initialization or scan, the manifest is synced only for bundled plugins that are installed and whose source file contents are identical, keeping the installed `enabled` and `config`; sync is skipped when backend files differ or are missing. Source updates must be copied to the runtime directory by reinstalling.
- Updating a plugin through the Web API merges the configuration, writes the manifest, rediscovers immediately, then clears the view sessions and stops that plugin's process; later executions start it on demand.
- Web refresh calls `reload_plugins()`, which runs invalidation cleanup only for plugins whose manifest signature changed or that were removed; pure backend source edits are not part of the manifest signature, so a refresh cannot guarantee that the process restarts. Configuration updates and overwrite installs take the explicit invalidation path.

## Plugin market

- Code lives in `bot/plugins/market/`:
  - `protocol.py`: index and package metadata, version ranges, host compatibility and URL rules.
  - `package.py`: build, inspect and verified extraction of `.ocp` packages.
  - `fetch.py`: HTTPS-only reads with size caps and ETag, and downloads checked by size and SHA-256.
  - `deps.py`: pip into `<plugin>/.deps`.
  - `service.py`: cached index, catalog payload and install operations.
  - `publish.py` and `__main__.py`: the `pack`, `verify` and `build-index` publisher CLI.
- Web wiring: `bot/web/plugin_market_api_service.py`, `bot/web/routes/plugin_market_routes.py`, and the `plugin_market` property and handlers in `bot/web/server.py`. The contract, including the static website layout, is in `bot/plugins/market/PROTOCOL.md`; keep it, both READMEs and the frontend `PluginMarket*` types in step.
- Plugins are official-only, so v1 has no signatures, publisher keys or sandbox. Integrity comes from HTTPS, the size and SHA-256 that the index records, and each package's `META-INF/package.json` file list, which must match the archive exactly.
- Zip member checks are shared with the runtime installer through `bot/plugins/archive_safety.py`; `runtime_installers.py` keeps its own messages through thin wrappers.
- Settings come from `bot.config` at call time (`PLUGIN_MARKET_ENABLED`, `PLUGIN_MARKET_URL`, `PLUGIN_MARKET_PIP_INDEX_URL`), so Admin Center edits apply without a restart. `tests/conftest.py` disables the market so a test host never contacts it.
- Cache and staging live in `<storage root>/.plugin-market` (next to `plugins/`, so the final rename stays on one filesystem). Storage migration skips that directory, and the host clears its staging and uploads at startup.
- `PluginService.install_staged_plugin` performs activation under `_mutation_lock`. That lock also serializes `install_plugin`, `uninstall_plugin`, `update_plugin` and `install_plugin_runtime`. Disk work runs in worker threads. Activation:
  - refuses a `plugins/<id>` held by another plugin or other content;
  - carries the installed `enabled`/`config` over (the `merge_bundled_manifest` rule) and copies runtime-installer targets (`preserve_paths`) the new copy lacks;
  - writes `.orbit-market.json` and blocks new processes of the plugin (`PluginRuntime.block_plugin`) while it invalidates and swaps;
  - swaps directories through `.plugin-backups`, retrying transient Windows locks. A `<id>.swap.json` journal written before anything moves lets `PluginService.__init__` restore the old directory after a crash.
- The bundled-manifest sync skips any directory holding `.orbit-market.json`. A bundled or directory install over a market copy replaces it and drops the record.
- `PLUGIN_PYTHON_BOOTSTRAP` adds `<plugin>/.deps` through `site.addsitedir` and places the added paths after the standard library, just ahead of the host site-packages; the plugin root and entry directory still come first. `.deps` is reused only when the requirements SHA-256, Python tag and platform all match. Otherwise the catalog marks it `dependenciesStale` and a reinstall rebuilds it.
- Operations run one at a time, live in memory and do not survive a restart. `_update_idle_reason` blocks update application while one runs. The background loop refreshes the index 15 seconds after start and then every 6 hours, and never installs.

## Behavior that must be preserved

- The current `plugin.json` only accepts schema v2; `views[].viewMode`, `views[].dataProfile`, `runtime.permissions`, `runtime.limits`, `configSchema`, `catalogActions`, `fileHandlers` and the optional `icon` all belong to the current v2 contract.
- `icon` is a relative path inside the plugin directory (`.svg`/`.png`/`.webp`); the manifest is rejected when the path escapes the directory or the type does not match, and the icon is ignored when the file is missing, larger than 128 KiB or escapes through a symlink. The list payload returns `iconUrl` as a data URL, and the frontend `PluginIcon` generates an icon from the extension/renderer when it is absent.
- The runtime currently only supports `type=python` and `protocol=jsonrpc-stdio`, uses the host Python, reuses processes by `(bot_alias, plugin_id)`, and uses the plugin directory as cwd. The Host API permissions/limits constrain the host interfaces; the plugin process still inherits the host environment and operating system permissions.
- The Host API must gate workspace reads, directory listing, controlled workspace writes and artifact writes by the manifest permissions and limits; workspace paths must stay inside the root, workspace files are written atomically under the per-file size limit, and artifacts are stored under per-item, count and total-size quotas.
- The one exception to the workspace root is a chat attachment: when a view's `input.path` is the requester's own upload on a local Bot (`bot/web/plugin_api_service.py`), the Host API grants that Bot's plugins read-only access (`read_text`/`read_bytes`/`read_range`/`stat`) to that exact file, kept in a per-Bot LRU of 256 grants. Writes, listing and other files stay workspace-only. The media player still requires workspace-relative paths, so media attachments are not covered.
- External plugin runtimes are limited to the fixed downloads in the allowlist, currently Windows x64 Graphviz `16.1.0` for `mermaid-visio/graphviz`. The download uses HTTPS, verifies SHA-256, limits the archive size, rejects escaping paths, symlinks, device names and unsafe file types, and completes the installation with a recoverable directory replacement; a plugin must not bring its own installation parameters such as the download URL/checksum.
- The plugin service's invalidation path clears view sessions, artifacts, the snapshot cache and the associated in-flight state and stops the plugin process; runtime and Host API events are written to the audit. The snapshot cache has LRU limits on both entries and bytes.
- The Vivado backend uses Python JSON-RPC stdio, builds the VCD index by source fingerprint, and returns the visible time/signal window on demand.
- `config.lodEnabled` controls dense-segment LOD; compression must not hide signal activity.

## Verification

- Plugin runtime and Host API: `tests/test_plugin_runtime.py`, `tests/test_plugins_host_api.py`.
- External runtime installers: `tests/test_plugin_runtime_installers.py`.
- Directory installation outcome classification: `tests/test_plugin_install_outcomes.py`.
- Plugin market protocol, packages, installs, `.deps` bootstrap and routes: `tests/test_plugin_market.py`.
- When the plugin file view or waveform UI is involved, run `npm run test:gate`, `npm run lint` and `npm run build`, and complete interactive acceptance in a manually started application.
