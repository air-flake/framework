from __future__ import annotations

import argparse
import asyncio
import shutil

from airflake.logging import AnsiSink, Logger, LogTable
from airflake.plugins.manager import ConfigError, DependencyResolutionError, PluginManager

from ..project import CliError, find_project_config


def register_parser(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    parser = subparsers.add_parser(
        "setup",
        aliases=["install"],
        help="Prepare project environment and run plugin installation hooks.",
    )
    parser.add_argument(
        "path",
        nargs="?",
        default=None,
        help="Project directory or path to ariflake.toml (defaults to auto-detect)."
    )
    parser.add_argument(
        "--copy-env",
        action="store_true",
        help="Copy '.env.example' to '.env' if '.env' does not exist yet.",
    )
    parser.set_defaults(handler=handle_setup)


def handle_setup(args: argparse.Namespace) -> int:
    logger = Logger(source="cli", sinks=[AnsiSink()])
    root, toml_path = find_project_config(args.path)

    env_file = root / ".env"
    env_example = root / ".env.example"
    if not env_file.exists() and env_example.is_file():
        if args.copy_env:
            shutil.copyfile(env_example, env_file)
            logger.info(f"Created {env_file.name} from {env_example.name}")
        else:
            logger.warn(
                "Missing '.env' file. Run 'airflake setup --copy-env' or copy '.env.example' manually."
            )


    try:
        pm = PluginManager.from_toml(toml_path)
        ordered = pm.resolve()
        asyncio.run(pm.install())
    except (ConfigError, DependencyResolutionError, FileNotFoundError, ImportError, TypeError) as exc:
        raise CliError(f"Setup failed: {exc}") from exc

    logger.info(f"Setup completed for '{pm.settings.project.name}' ({len(ordered)} plugin(s)).")
    if ordered:
        rows: list[list[str]] = []
        for idx, plugin in enumerate(ordered, start=1):
            manifest = plugin.myManifest()
            rows.append(
                [
                    str(idx),
                    manifest.getId(),
                    manifest.getVersionString(),
                    manifest.getSourceDir() or "-",
                ]
            )
        table = LogTable(
            headers=["#", "Plugin ID", "Version", "Source Dir"],
            rows=rows,
            title="Boot Order",
            ansi=True,
        )
        print(table.render())

    return 0