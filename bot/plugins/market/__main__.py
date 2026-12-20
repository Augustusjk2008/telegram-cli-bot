"""Command line for plugin publishers.

    python -m bot.plugins.market pack examples/plugins/csv-preview --out dist/market-packages
    python -m bot.plugins.market verify dist/market-packages/csv-preview-0.1.0-any.ocp
    python -m bot.plugins.market build-index dist/market-packages/*.ocp --out dist/market-site
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path

from bot.plugins.archive_safety import sha256_file

from .package import DEFAULT_PYTHON_REQUIREMENT, build_package
from .protocol import PLATFORMS, MarketProtocolError
from .publish import build_market_tree, verify_package


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m bot.plugins.market", description="Orbit 插件市场打包与发布工具")
    commands = parser.add_subparsers(dest="command", required=True)

    pack = commands.add_parser("pack", help="把插件目录打包为 .ocp")
    pack.add_argument("plugin_dirs", nargs="+", type=Path, help="含 plugin.json 的插件目录")
    pack.add_argument("--out", type=Path, default=Path("dist/market-packages"), help="输出目录")
    pack.add_argument("--platform", default="any", choices=PLATFORMS, help="包适用的平台")
    pack.add_argument("--requires-orbit", default="", help='Orbit 版本范围，例如 ">=3.3.0 <4.0.0"')
    pack.add_argument("--requires-python", default=DEFAULT_PYTHON_REQUIREMENT, help="Python 版本范围")

    verify = commands.add_parser("verify", help="完整解压并校验 .ocp")
    verify.add_argument("packages", nargs="+", type=Path)

    index = commands.add_parser("build-index", help="把 .ocp 加入静态市场目录并重写 index.json")
    index.add_argument("packages", nargs="+", type=Path)
    index.add_argument("--out", type=Path, required=True, help="市场目录（index.json 所在目录）")
    index.add_argument("--name", default="", help="市场显示名称")
    index.add_argument("--channel", default="stable", choices=("stable", "beta"))
    index.add_argument("--changelog", default="", help="本次版本的更新说明")
    index.add_argument("--changelog-file", type=Path, default=None, help="从文件读取更新说明")
    index.add_argument("--metadata", type=Path, default=None, help="插件级字段 JSON：{id: {summary, description, publisher, homepage, license, categories}}")
    index.add_argument("--replace", action="store_true", help="允许替换已发布的同版本同平台包")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        if args.command == "pack":
            for plugin_dir in args.plugin_dirs:
                path, metadata = build_package(
                    plugin_dir,
                    args.out,
                    platform_name=args.platform,
                    orbit_requirement=args.requires_orbit,
                    python_requirement=args.requires_python,
                )
                print(json.dumps({
                    "package": str(path),
                    "pluginId": metadata.plugin_id,
                    "version": metadata.version,
                    "platform": metadata.platform,
                    "sha256": sha256_file(path),
                    "size": path.stat().st_size,
                }, ensure_ascii=False))
        elif args.command == "verify":
            for package in args.packages:
                metadata = verify_package(package)
                print(json.dumps({"package": str(package), "pluginId": metadata["pluginId"], "version": metadata["version"],
                                  "platform": metadata["platform"], "files": len(metadata["files"])}, ensure_ascii=False))
        else:
            changelog = args.changelog
            if args.changelog_file is not None:
                changelog = args.changelog_file.read_text(encoding="utf-8").strip()
            overrides = json.loads(args.metadata.read_text(encoding="utf-8")) if args.metadata else None
            result = build_market_tree(
                args.packages,
                args.out,
                name=args.name,
                channel=args.channel,
                changelog=changelog,
                plugin_overrides=overrides,
                replace=args.replace,
            )
            print(json.dumps(result, ensure_ascii=False, indent=2))
    except (MarketProtocolError, OSError, ValueError) as exc:
        print(f"错误: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
