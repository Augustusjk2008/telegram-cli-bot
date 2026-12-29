# Third-Party Notices

This document records third-party components that Orbit Safe Claw directly
uses or bundles. Those components are licensed by their respective copyright
holders under their own terms. Nothing in the Orbit Safe Claw Apache License,
Version 2.0 changes a third party's license.

Inventory baseline: the Windows portable artifact of Orbit Safe Claw 1.4.10,
audited 2026-07-31. On 2026-12-22 (3.2.5) the browser list was compared with
`front/package-lock.json` and the generated frontend license file, and the
Python list with `requirements.txt`. Versions in a future artifact may differ
and must be audited again.

This file is an attribution and review index. Each production frontend build
also generates `front/dist/THIRD_PARTY_LICENSES.txt` from the exact third-party
modules emitted by Vite, reproducing their installed license files and the
KaTeX font OFL terms. The controlling license texts and notices for bundled
runtimes remain in the relevant package metadata, source distribution, or
runtime paths identified below.

## Browser bundle: direct dependencies

The following direct dependencies were found in the current browser build.
Packages grouped in one row use the same listed license family.

| Component and audited version | License and attribution notes |
| --- | --- |
| `@codemirror/autocomplete` 6.20.1, `commands` 6.10.3, `lang-cpp` 6.0.3, `lang-css` 6.3.1, `lang-html` 6.4.11, `lang-javascript` 6.2.5, `lang-json` 6.0.2, `lang-markdown` 6.5.0, `lang-python` 6.2.1, `lang-xml` 6.1.0, `lang-yaml` 6.1.3, `language` 6.12.3, `legacy-modes` 6.5.3, `lint` 6.9.5, `search` 6.6.0, `state` 6.7.1, `view` 6.43.6 | MIT; Copyright (C) 2018-2021 (`lang-yaml`: 2024) Marijn Haverbeke and others. |
| `@lezer/common` 1.5.2, `@lezer/highlight` 1.2.3, `@lezer/lr` 1.4.9 | MIT; Copyright (C) 2018 Marijn Haverbeke and others. |
| `@shopify/lang-jsonc` 1.0.1 | MIT; CP Clermont. Installed metadata does not include a standalone license file. |
| `@uiw/react-codemirror` 4.25.9 | MIT; Kenny Wong. Installed metadata does not include a standalone license file. |
| `@xterm/addon-attach` 0.12.0, `@xterm/addon-fit` 0.11.0, `@xterm/addon-web-links` 0.12.0 | MIT; xterm.js authors. |
| `@xterm/xterm` 6.0.0 | MIT; xterm.js authors, SourceLair Private Company, Christopher Jeffrey, Fabrice Bellard, and Microsoft contributors. Preserve the notices in the distributed xterm entry file. |
| `clsx` 2.1.1 | MIT; Copyright (c) Luke Edwards. |
| `tailwind-merge` 3.5.0 | MIT; Copyright (c) 2021 Dany Castillo. |
| `katex` 0.16.45 code and CSS | MIT; Copyright (c) 2013-2020 Khan Academy and other contributors. KaTeX also contains a React-derived utility identified by upstream as Apache-2.0. |
| KaTeX fonts | SIL Open Font License 1.1; Copyright (c) 2009-2010 Design Science, Inc. and Copyright (c) 2014-2018 Khan Academy. Upstream reserved font names include `KaTeX_AMS`, `Caligraphic`, `Fraktur`, `Main`, `Math`, `SansSerif`, `Script`, `Size1`, `Size2`, `Size3`, `Size4`, and `Typewriter`. |
| `react-markdown` 10.1.0 | MIT; Copyright (c) Espen Hovlandsdal. |
| `rehype-katex` 7.0.1, `remark-math` 6.0.0 | MIT; Junyoung Choi. Installed metadata does not include a standalone license file. |
| `rehype-raw` 7.0.0, `rehype-sanitize` 6.0.0, `remark-gfm` 4.0.1, `remark-parse` 11.0.0, `unified` 11.0.5 | MIT; Copyright (c) Titus Wormer. |
| `lucide-react` 0.546.0 | ISC for Lucide (Copyright (c) 2025 Lucide Contributors) and MIT for Feather-derived work (Copyright (c) 2013-2023 Cole Bemis). Preserve the complete upstream `LICENSE`. |
| `mermaid` 11.14.0 | MIT; Copyright (c) 2014-2022 Knut Sveidqvist. |
| `motion` 12.38.0 | MIT; Copyright (c) 2024 Motion B.V. |
| `pdfjs-dist` 6.3.289 | Apache-2.0; Mozilla Foundation and contributors. The build also copies its cMaps, standard fonts (Foxit and Liberation), WebAssembly decoders and ICC profile to `front/dist/assets/pdfjs/`; those keep their own terms, in the `LICENSE*` files copied beside them. |
| `react` 19.2.4, `react-dom` 19.2.4 | MIT; Copyright (c) Meta Platforms, Inc. and affiliates. |
| `spessasynth_lib` 4.4.12, `spessasynth_core` 4.4.15 | Apache-2.0; Copyright (c) 2026 Spessasus. Loaded only by the MIDI player, together with its emitted `spessasynth_processor` AudioWorklet asset. `spessasynth_core` contains tables and code ported from OpenMPT under BSD-3-Clause (Copyright (c) 2004-2026 OpenMPT Project Developers and Contributors; Copyright (c) 1997-2003 Olivier Lapicque); the full notice is preserved in the worklet asset. Transitive `fflate` 0.8.3 (MIT; Copyright (c) 2026 Arjun Barrett) and `stb-vorbis` 0.0.8 (Apache-2.0). |

`@lezer/generator` 1.8.1, `@tailwindcss/vite` 4.2.2, `@vitejs/plugin-react`
5.2.0, and `vite` 6.4.2 are build-time tools under the MIT license that
`front/package.json` also lists as dependencies. They apply when source or
build tooling is redistributed, not as direct browser runtime entries.

The browser bundle also contains transitive dependencies. Examples identified
during this audit include ISC-licensed D3 packages and dual-licensed DOMPurify.
They are included in the generated `THIRD_PARTY_LICENSES.txt`; the hand-written
table above is intentionally a direct-dependency summary, not an artifact-level
software bill of materials.

## MIDI playback SoundFont

The MIDI player bundles GeneralUser GS 2.0.3 by S. Christian Collins as
`front/public/assets/soundfonts/GeneralUserGS.sf3` (8,423,728 bytes, SHA-256
`e2ed326ff44d15f78f2fdc72403b6fa6b77ee7266d3aad0d2198bc95797bc66c`). It is
SpessaSynth's SF3 (Ogg Vorbis) repackaging from
[commit `6f7505087eba09bdbf345c97f5cf573fc547412e`](https://github.com/spessasus/SpessaSynth/blob/6f7505087eba09bdbf345c97f5cf573fc547412e/soundfonts/GeneralUserGS.sf3).
The GeneralUser GS License v2.0 permits use in software projects and changes
to the bank or its packaging; its full text ships beside the file as
`GeneralUserGS-LICENSE.txt`. The license states that the origin of some
samples, taken from freely available banks, cannot be fully confirmed. Review
that statement before commercial redistribution.
[Upstream project](https://github.com/mrbumpy409/GeneralUser-GS)

## Python application dependencies

The versions below were read from the installed Python distribution metadata of
the audited Windows portable artifact. `markdown-it-py` and `paramiko` were
added later; their rows were read from the Linux portable archive 3.2.4. The
Linux portable build pins its versions in
`.release-local/portable-linux/requirements.lock`; other installation methods
resolve the constraints in `requirements.txt` independently.

| Component and audited version | License and attribution notes |
| --- | --- |
| `python-dotenv` 1.2.2 | BSD-3-Clause; Saurabh Kumar, Ted Tieken, and Jacob Kaplan-Moss. |
| `tomli` | MIT; conditional dependency for Python versions below 3.11 and not installed in the audited Python 3.13 portable runtime. |
| `async-timeout` | Apache-2.0. Provides asyncio deadlines on Python 3.10. |
| `aiohttp` 3.14.3 | Apache-2.0 AND MIT. Its vendored `llhttp` is MIT, Copyright 2018 Fedor Indutny. Preserve both license files. |
| `markdown-it-py` 4.3.0 | MIT; ExecutableBookProject, with the notice of the original markdown-it (Vitaly Puzrin, Alex Kocharin). Installs `mdurl` 0.1.2 (MIT). |
| `paramiko` 5.1.0 | LGPL-2.1; Jeff Forcier. Installs `bcrypt` 5.0.0 (Apache-2.0), `cryptography` 50.0.2 (Apache-2.0 OR BSD-3-Clause), `PyNaCl` 1.6.2 (Apache-2.0, with a separate libsodium license file), `cffi` 2.1.1 (MIT-0), `pycparser` 3.12 (BSD-3-Clause) and `invoke` 3.0.3 (BSD-2-Clause). |
| `qrcode` 8.2 | BSD-3-Clause, with additional historical MIT attributions and an upstream QR Code trademark notice in its license file. |
| `pygdbmi` 0.11.0.0 | MIT. |
| `pypdf` 6.14.2 | BSD-3-Clause. |
| `tzdata` 2026.3 | Apache-2.0. |
| `pywinpty` 3.0.5 | MIT; Windows only. |
| `psutil` 7.2.2 | BSD-3-Clause. |
| `pytest` 9.1.1 | MIT; test dependency currently installed in the portable runtime. |
| `pytest-asyncio` 1.4.0 | Apache-2.0; test dependency currently installed in the portable runtime. |

## Word preview plugin

DOCX Preview bundles the unmodified `msdoc2docx` 0.36.6 Python wheel under the MIT License, copyright 2026 doc2docx contributors. The wheel contains the license at `msdoc2docx-0.36.6.dist-info/licenses/LICENSE`. Its SHA-256 digest is `34a1c9303188cb2fd83c7baa25624768e908ac739c3b9a5080276d6e3d0d9d38`. [Upstream release](https://pypi.org/project/msdoc2docx/0.36.6/)

## Evaluation projects

Two projects of the evaluation suite `projects@1.0` are modified versions of tasks from
[Terminal-Bench](https://github.com/harbor-framework/terminal-bench) under the Apache License 2.0, taken at
commit `9b10a685411bc3ec1cd0c6e1d4f3d3842b50c189`: `window` of `session-window-debug` (Derek Pham, Snorkel AI)
and `wal` of `wal-recovery-ordering` (Snorkel AI). The README of each folder in
`scripts/benchmarks/orbit/projects/` states the changes. The archives in
`bot/data/benchmarks/orbit/projects/` contain the same programs.

The container image for these projects is downloaded on request and not part of any release: the official
Docker image of Python 3.13 on Debian 12, with the licenses of its packages in `/usr/share/doc`.

## Windows portable bundle

The Windows portable edition aggregates third-party runtimes and tools; those
programs remain separate works under their own licenses.

| Bundled component | License and retained notice location |
| --- | --- |
| Python 3.13.14 embeddable runtime | PSF License 2.0 and bundled notices in `runtime/python/LICENSE.txt`. The patch version is selected at build time and must be rechecked. |
| Node.js 22.17.1 | MIT and bundled dependency notices in `runtime/node/LICENSE`. |
| npm 10.9.2 | Artistic-2.0; distributed as part of the Node.js runtime tree. |
| Corepack 0.33.0 | MIT; distributed as part of the Node.js runtime tree. |
| Git for Windows 2.41.0(3) | GPL-2.0-only for Git, with additional GPLv3/LGPL and component-specific terms in the copied Git distribution. Preserve `tools/git/LICENSE.txt`, `tools/git/ReleaseNotes.html`, and component notices such as `tools/git/mingw64/doc/git-credential-manager/NOTICE`. |

Git for Windows is the highest-priority redistribution review item. Copying its
complete installation does not change Orbit Safe Claw's own Apache-2.0 license,
but the portable distributor must independently satisfy all GPL/LGPL notice,
license-text, and corresponding-source obligations for the exact copied
artifact. This document does not constitute a source offer.

## Linux portable bundle

The Linux x86-64 archive includes CPython 3.12.16 from the 20261124 python-build-standalone release. Its PSF license, build metadata and native dependency notices are under `runtime/python/`. Wheel distributions retain their notices under `site-packages`. Node.js 22.23.5 and its bundled npm and Corepack notices are under `runtime/node/`.

The native Git distribution carries its copyright file at `tools/git/LICENSE.txt`. Its helper programs and redistributed libraries retain the distribution's notices, common license texts, exact binary and source package versions under `tools/git/licenses/`. The Ubuntu source packages and packaging patches can be obtained using those versions. [Ubuntu source package archive](https://launchpad.net/ubuntu/+source)

## Optional and runtime-downloaded tools

These tools are not preinstalled in all release artifacts. Their terms apply
when a user or installer obtains them:

| Component | Declared or locally recorded license |
| --- | --- |
| Pyright 1.1.410 | MIT. |
| TypeScript Language Server 4.4.1, with TypeScript 5.9.2 | Apache-2.0. |
| clangd 22.1.0 | Apache-2.0 WITH LLVM-exception. |
| Graphviz 16.1.0 for Windows x64 (Mermaid Visio plugin) | EPL-2.0. The installer writes a notice beside the runtime. |

`frpc`/`frps` are not downloaded or bundled by the audited release; Orbit Safe
Claw only invokes a user-configured executable. The installer can optionally
download cloudflared and Codex, but those binaries were not present in the
audited artifacts, so this file does not guess their license or notice content.

## Release compliance checklist

Before publishing each binary release:

1. Confirm the final frontend build generated
   `front/dist/THIRD_PARTY_LICENSES.txt`; the release scripts reject archives
   that omit it.
2. Generate an artifact-specific dependency/SBOM inventory for the Python
   environment and bundled tool directories, and retain all license
   files shipped inside those runtimes; metadata-only declarations are not
   enough where upstream requires a license text or notice.
3. Recheck KaTeX font/OFL notices, Lucide/Feather dual notices, all frontend
   transitive dependencies, and MPL-covered Python distributions.
4. For the Windows portable artifact, complete and document the Git for Windows
   GPL/LGPL corresponding-source review.
5. Re-audit when any lockfile, requirements file, runtime version, downloaded
   tool version, or packaging script changes.

Upstream license files and package metadata control if this summary conflicts
with them. Questions about redistribution obligations should be reviewed by
qualified legal counsel.

## MIT License text for metadata-only packages

The following terms apply to components identified as MIT above when their
installed package metadata declares MIT but the package root does not include a
standalone license file. Copyright attribution remains as listed in the tables
above and in the upstream package metadata.

Permission is hereby granted, free of charge, to any person obtaining a copy of
this software and associated documentation files (the "Software"), to deal in
the Software without restriction, including without limitation the rights to
use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of
the Software, and to permit persons to whom the Software is furnished to do so,
subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
