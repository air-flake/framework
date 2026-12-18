from __future__ import annotations

import argparse
import subprocess
from pathlib import Path

from airflake.logging import AnsiSink, Logger, LogLevel
from airflake.plugins.manager import ConfigError, DependencyResolutionError, PluginManager

from ..project import CliError, find_project_config, find_project_python


def register_parser(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    parser = subparsers.add_parser(
        "run",
        help="Run the Airflake application.",
    )
    parser.add_argument(
        "path",
        nargs="?",
        default=None,
        help="Project directory or path to airflake.toml (defaults to auto-detect)."
    )
    parser.add_argument(
        "--entry",
        default=None,
        help="Python entrypoint script to execute (relative to project root or absolute)."
    )
    parser.add_argument(
        "--no-entry",
        action="store_true",
        help="Ignore main.py and boot PluginManager directly from airflake.toml",
    )
    parser.set_defaults(handler=handle_run)


def handle_run(args: argparse.Namespace) -> int:
    logger = Logger(source="cli", sinks=[AnsiSink()])
    root, toml_path = find_project_config(args.path)

    entry_path: Path | None = None
    if args.entry:
        candidate = Path(args.entry)
        entry_path = candidate.resolve() if candidate.is_absolute() else (root / candidate).resolve()
        if not entry_path.is_file():
            raise CliError(f"Entrypoint file not found: '{entry_path}'")
    elif not args.no_entry:
        default_entry = root / "main.py"
        if default_entry.is_file():
            entry_path = default_entry

    if entry_path is not None:
        python_exe = find_project_python(root)
        logger.info(f"Running {entry_path.name} using {python_exe}")
        try:
            completed = subprocess.run([python_exe, str(entry_path)], cwd=str(root), check=False)
            return int(completed.returncode)
        except KeyboardInterrupt:
            return 0

    Logger.configure(
        source="airflake",
        sinks=[AnsiSink()],
        min_level=LogLevel.INFO,
        project_root=str(root),
    )
    try:
        pm = PluginManager.from_toml(toml_path)
        logger.info(f"Starting '{pm.settings.project.name}' from {toml_path.name}")
        pm.run()
    except (ConfigError, DependencyResolutionError, FileNotFoundError, ImportError, TypeError) as exc:
        raise CliError(f"Failed to run project: {exc}") from exc

    return 0