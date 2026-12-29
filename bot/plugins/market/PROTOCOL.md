# Orbit plugin market protocol v1

The plugin market is a set of static files. The host reads one index, then
downloads `.ocp` packages that the index pins by URL, size and SHA-256. Any
static file server or CDN can host it; nothing is computed per request.

Plugins are published only by the official publisher, so v1 has no signatures,
publisher keys or sandbox. Integrity comes from HTTPS plus the SHA-256 and size
that the index records for every package and icon.

## Location

`PLUGIN_MARKET_URL` (default `https://www.rnncode.cn/plugin-market/v1/`) is either
a market directory, whose `index.json` is read, or the full URL of an index
JSON file. Every URL, redirects included, must use HTTPS; plain HTTP is accepted
only for loopback hosts (`127.0.0.1`, `::1`, `localhost`) so that a market can be
tested locally. Relative URLs in the index resolve against the index URL.

```
<market>/index.json
<market>/packages/<id>/<id>-<version>-<platform>.ocp
<market>/icons/<id>-<sha256 prefix>.<svg|png|webp>
```

Only `index.json` is required at that path; package and icon locations are
whatever the index says. `python -m bot.plugins.market build-index` writes the
layout above.

Requests carry `User-Agent: OrbitSafeClaw/<version> plugin-market/1` and nothing
that identifies the user or host. The index is fetched with `If-None-Match`
when an `ETag` is cached; `304` keeps the cached copy.

## Index (`index.json`, at most 8 MiB)

```json
{
  "type": "orbit.plugin-index",
  "spec": 1,
  "name": "RNN Code 插件市场",
  "generatedAt": "2026-12-20T08:00:00Z",
  "plugins": [
    {
      "id": "csv-preview",
      "name": "CSV Preview",
      "summary": "快速浏览 CSV 表格",
      "description": "…",
      "publisher": "RNN Code",
      "homepage": "https://www.rnncode.cn/plugins/csv-preview",
      "license": "MIT",
      "categories": ["preview"],
      "fileExtensions": [".csv", ".tsv"],
      "icon": { "url": "icons/csv-preview-1a2b3c4d5e6f.svg", "sha256": "…", "size": 1234 },
      "versions": [
        {
          "version": "0.3.0",
          "channel": "stable",
          "publishedAt": "2026-12-20T08:00:00Z",
          "changelog": "…",
          "yanked": false,
          "requires": { "orbit": ">=3.3.0", "manifestSchema": 2, "hostApi": 1, "python": ">=3.10", "renderers": ["table"] },
          "permissions": { "workspaceRead": true, "workspaceList": false, "workspaceWrite": false, "tempArtifacts": false },
          "packages": [
            { "platform": "any", "url": "packages/csv-preview/csv-preview-0.3.0-any.ocp", "sha256": "…", "size": 12345 }
          ]
        }
      ]
    }
  ]
}
```

Rules:

- `type` must be `orbit.plugin-index`. `spec` is the protocol major version; a
  host rejects a higher `spec` and asks for an Orbit update. Unknown fields are
  ignored, so additive changes keep `spec: 1`.
- Optional `plugin.json` field `mcpServers` (additive under `schemaVersion: 2`
  and market `spec: 1`; gate older hosts with `requires.orbit`, e.g. `>=3.2.6`)
  declares Python stdio MCP servers injected automatically into enabled local
  `codex` / `codex_server` sessions: `{id, entry, args?, cliTypes?, approvalMode?, startupTimeoutSec?, toolTimeoutSec?}`.
- `id` matches `^[a-z0-9](?:[a-z0-9-]{0,62}[a-z0-9])$`, is not a Windows device
  name (`con`, `nul`, `com1`, …) and is unique. It is also
  the installed directory name (`plugins/<id>`). Invalid plugin, version or
  package entries are skipped (the host logs a warning) instead of failing the
  whole index.
- `version` is SemVer 2.0. A host keeps at most the 50 newest versions of each plugin.
- `channel` is `stable` or `beta`. "Latest" means the newest stable, non-yanked,
  compatible version; beta versions are only installed when picked explicitly.
- `yanked: true` hides a version from installs; installed copies stay.
- `requires`:
  - `orbit`: version range for the host program (empty means any).
  - `manifestSchema`: `plugin.json` schema, currently `2`.
  - `hostApi`: Host API version, currently `1`.
  - `python`: range for the host Python.
  - `renderers`: host view renderers the plugin needs (`waveform`, `table`,
    `tree`, `document`, `hex`, `media`).
- Version ranges are space-separated comparators (`>=`, `>`, `<=`, `<`, `=`) that
  must all hold, with `||` between alternatives, e.g. `>=3.3.0 <4 || >=5.1`.
  - Inequalities may use partial versions, which are padded (`>=3.10` means
    `>=3.10.0`).
  - An exact comparator (`=`, `==` or a bare version) needs a full `X.Y.Z`.
  - A prerelease is lower than its release.
  - `*` matches anything.
  - An empty alternative or any other operator (`~=`, `!=`, `^`) makes the range
    invalid, and the version entry is then skipped.
- `packages[].platform` is `any`, `windows-x64`, `windows-arm64`, `linux-x64`,
  `linux-arm64`, `macos-x64` or `macos-arm64`. The host prefers an exact match,
  then `any`. `size` is at most 256 MiB.
- `permissions` mirrors the package's `runtime.permissions` for display.
- Icons are `.svg`, `.png` or `.webp`, at most 128 KiB, checked against `sha256`
  and `size`, and inlined by the host as data URLs.

## Package (`.ocp`)

A zip archive:

```
plugin.json              schema v2 manifest; id/version equal META-INF/package.json
backend/…                plugin files
requirements.txt         optional, pinned Python dependencies
META-INF/package.json    file list
```

```json
{
  "type": "orbit.plugin-package",
  "spec": 1,
  "pluginId": "csv-preview",
  "version": "0.3.0",
  "platform": "any",
  "requires": { "orbit": "", "manifestSchema": 2, "hostApi": 1, "python": ">=3.10", "renderers": ["table"] },
  "files": [
    { "path": "plugin.json", "sha256": "…", "size": 812 },
    { "path": "backend/tool.sh", "sha256": "…", "size": 40, "executable": true }
  ]
}
```

Rules:

- `files` lists every archive member except `META-INF/package.json`, with no
  extras and no omissions; every file must match its size and SHA-256.
- Member paths are relative and stay inside the plugin directory. They must be
  valid on Windows (no reserved device names, trailing dots or spaces, or
  `<>:"|?*`) and unique ignoring case. Symlinks and special files are rejected.
- `.deps/`, `.orbit-market.json` and any other `META-INF/` entry are reserved.
- Limits: 20,000 files and 1 GiB extracted.
- `executable: true` restores the executable bit on Linux and macOS.

## Python dependencies

When a package contains `requirements.txt`, the host runs
`<host python> -m pip install --prefer-binary --target <plugin>/.deps -r requirements.txt`
(plus `--index-url` when `PLUGIN_MARKET_PIP_INDEX_URL` is set) and records a
fingerprint: the SHA-256 of `requirements.txt`, the Python tag (`cp312`) and the
platform. An update with the same fingerprint copies the existing `.deps`
instead of running pip again. When the host Python or platform changes, the
catalog reports `dependenciesStale` and a reinstall rebuilds `.deps`. The plugin
bootstrap puts `.deps` (and its `.pth` entries) after the standard library and
ahead of the host site-packages, so a plugin never changes the host environment.

## Installation on the host

1. Resolve the requested or latest installable version and the package for the
   host platform; reject it if `requires` does not match the host.
2. Download into the cache (`.plugin-market/cache/packages/<sha256>.ocp`, next to
   `plugins/`), checking size and SHA-256. A cached copy is reused.
3. Extract into `.plugin-market/staging/<operation>/<id>` and verify the package.
4. Prepare `.deps`.
5. Carry the installed copy's `enabled` and `config` into the new `plugin.json`,
   together with runtimes the host downloaded into the plugin directory (the
   runtime-installer targets, such as mermaid-visio's
   `vendor/graphviz/win-x64`) when the new package does not ship them.
6. Write the install record, stop the plugin's processes and view sessions, and
   swap the directory into `plugins/<id>`. No process of the plugin starts during
   the swap.
   - If the swap fails, the old directory is restored.
   - A journal in `.plugin-backups/<id>.swap.json` lets the next host start
     restore it after a crash.
   - When `plugins/<id>` holds a different plugin or other content, the install
     is refused (`plugin_market_target_conflict`) and nothing there is touched.

The install record `plugins/<id>/.orbit-market.json`:

```json
{
  "type": "orbit.plugin-install", "spec": 1,
  "pluginId": "csv-preview", "version": "0.3.0", "platform": "any", "channel": "stable",
  "source": "market", "market": "https://www.rnncode.cn/plugin-market/v1/index.json",
  "packageSha256": "…",
  "dependencies": { "requirementsSha256": "…", "python": "cp312", "platform": "linux-x86_64" },
  "installedAt": "2026-12-20T08:10:00Z", "installedBy": "<account id>"
}
```

An uploaded package is recorded with `"source": "upload"` and an empty `market`.
The record marks the copy as market-owned, so bundled-manifest sync leaves it alone.
Installing a bundled or directory copy over it removes the record. Uninstalling
uses the existing plugin route and deletes the directory with its `.deps`.

## Host Web API

All responses use the usual `{ "ok": true, "data": … }` envelope.

| Route | Capability | Result |
|---|---|---|
| `GET /api/plugin-market[?refresh=1]` | `view_plugins` | Catalog. Fetches the index when nothing is cached or `refresh=1`. Network failures go to `lastError`, and the cached plugins are still returned. |
| `POST /api/plugin-market/operations` `{"items":[{"pluginId","version"?}]}` | `run_plugins` | `202` with a running operation; at most 50 items, installed in order. |
| `GET /api/plugin-market/operations/active` | `view_plugins` | Latest operation or `null`. |
| `GET /api/plugin-market/operations/{id}` | `view_plugins` | Operation; `404 plugin_market_operation_not_found` after a host restart. |
| `POST /api/plugin-market/packages?size=<bytes>` (multipart `file`) | `run_plugins` + `admin_ops` | `202` operation installing an uploaded `.ocp` without an index. |

Catalog fields: `enabled`, `url`, `name`, `generatedAt`, `fetchedAt`, `lastError`,
`host {version, platform, python}`, `canInstall`, `canUpload`, `updatesAvailable`,
`activeOperation`, and `plugins[]`. Each plugin has `id`, `name`, `summary`,
`description`, `publisher`, `homepage`, `license`, `categories`,
`fileExtensions`, `iconUrl`, `latestVersion`, `updateAvailable`, `installed`
(`{version, source: market|bundled|local, enabled, dependenciesStale}` or `null`)
and `versions[]`. Each version has `version`, `channel`, `publishedAt`,
`changelog`, `yanked`, `compatible`, `incompatibleReason`, `permissions` and
`packageSize`.

Operation fields:

- `operationId`, `kind` (`install` or `upload`) and `status` (`running`,
  `succeeded`, or `failed` when any item failed).
- `stage`: `queued` → `downloading` → `verifying` → `dependencies` → `activating`
  → `done`.
- `startedAt`, `finishedAt`, and `progress {downloadedBytes, totalBytes}`.
- `items[]`, each with `pluginId`, `name`, `version`, `status`,
  `installOutcome` (`installed`, `upgraded`, `reinstalled` or `downgraded`),
  `previousVersion` and `error`.
- `log`: the last 200 lines of pip output.
- `error`: the first failure.

Start errors:

| Status | Code |
|---|---|
| 400 | `invalid_plugin_market_request`; uploads also `plugin_market_upload_invalid` (empty or not `.ocp`), `plugin_market_package_invalid` |
| 404 | `plugin_market_plugin_not_found`, `plugin_market_version_not_found` |
| 409 | `plugin_market_incompatible`, `plugin_market_disabled`, `plugin_market_index_unavailable`, `plugin_market_target_conflict`, `plugin_market_operation_running` (`data.operation` is the running one) |
| 413 | `plugin_market_upload_too_large` |

Item and operation errors:

- `plugin_market_unavailable`
- `plugin_market_download_failed` (the package could not be written to the cache)
- `plugin_market_package_digest_mismatch`
- `plugin_market_package_invalid`
- `plugin_market_dependencies_failed`
- `plugin_market_target_conflict`
- `plugin_market_install_failed`
- `plugin_market_interrupted` (host shutdown; downloads and extraction stop at
  the next chunk)

Codes in the catalog's `lastError`: `plugin_market_invalid_url`,
`plugin_market_unavailable`, `plugin_market_response_too_large`,
`plugin_market_invalid_index`, `plugin_market_unsupported_spec` and
`plugin_market_cache_failed`.

One operation runs at a time per host. Operations live in memory and do not
survive a restart; a host update waits while one is running. The host refreshes
the index 15 seconds after start and then every 6 hours. It never installs or
updates on its own.

## Publishing

```bash
python -m bot.plugins.market pack examples/plugins/csv-preview --out dist/market-packages [--platform any] [--requires-orbit ">=3.3.0"]
python -m bot.plugins.market verify dist/market-packages/csv-preview-0.1.0-any.ocp
python -m bot.plugins.market build-index dist/market-packages/*.ocp --out dist/market-site --name "RNN Code 插件市场" [--changelog "…"] [--channel beta] [--metadata plugins.json]
```

`pack` builds a deterministic archive (sorted entries, fixed timestamps). It
skips `__pycache__`, `*.pyc`, `tests/`, VCS folders, `.deps/` and virtual
environments, and rejects symlinks and names that would not be valid on Windows.

`build-index` verifies each package and copies it and its icon into the market
directory. It then merges the version into the existing `index.json`: a new
platform joins the existing version entry, and re-publishing different bytes
under the same version and platform requires `--replace`. The directory is then
uploaded as is. `--metadata` adds plugin-level fields such as `summary`,
`description`, `publisher`, `homepage`, `license` and `categories`, keyed by plugin id.
