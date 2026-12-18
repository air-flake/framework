from __future__ import annotations

import argparse
from pathlib import Path

from airflake.logging import AnsiSink, Logger

from ..project import CONFIG_FILENAME, CliError, render_airflake_toml, validate_project_name

_ENV_EXAMPLE = (
    "# Copy this file to '.env' for local development.\n"
    "APP_ENV=development\n"
    "# API_SECRET=change-me\n"
)

_GITIGNORE = (
    ".env\n"
    ".env.local\n"
    ".env.*.local\n"
    "__pycache__/\n"
    "*.py[cod]\n"
    ".venv/\n"
    "logs/\n"
    "*.jsonl\n"
)

_MAIN_PY = """from __future__ import annotations

from pathlib import Path

from airflake.logging import AnsiSink, Logger, LogLevel
from airflake.plugins.manager import PluginManager


def main() -> None:
    root = Path(__file__).resolve().parent
    Logger.configure(
        source="airflake",
        sinks=[AnsiSink()],
        min_level=LogLevel.INFO,
        project_root=str(root),
    )
    manager = PluginManager.from_toml(root)
    manager.run()


if __name__ == "__main__":
    main()
"""


def register_parser(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    parser = subparsers.add_parser(
        "create",
        aliases=["new", "init"],
        help="Create a new Airflake project scaffold."
    )
    parser.add_argument(
        "name",
        nargs="?",
        help="Project directory/name (use '.' or --here to initialize in place)."
    )
    parser.add_argument(
        "--path",
        default=None,
        help="Parent directory where the project should be created (defaults to CWD).",
    )
    parser.add_argument(
        "--here",
        action="store_true",
        help="Initialize project files directly inside the target directory."
    )
    parser.add_argument(
        "--project-name",
        default=None,
        help="Override the '[project].name' value in airflake.toml."
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Overwrite existing scaffold files if present.",
    )
    parser.set_defaults(handler=handle_create)


def handle_create(args: argparse.Namespace) -> int:
    logger = Logger(source="cli", sinks=[AnsiSink()])
    base_dir = Path(args.path).resolve() if args.path else Path.cwd().resolve()

    initialize_here = bool(args.here) or args.name == "."
    if initialize_here:
        target_dir = base_dir
        raw_name = args.project_name or target_dir.name
    else:
        if not args.name:
            raise CliError("Specify a project name (e.g. 'airflake create my-app') or use '--here'.")
        raw_name = args.project_name or args.name
        target_dir = base_dir / args.name

    project_name = validate_project_name(raw_name)
    target_dir.mkdir(parents=True, exist_ok=True)

    config_path = target_dir / CONFIG_FILENAME
    if config_path.exists() and not args.force:
        raise CliError(
            f"'{config_path}' already exists. Use '--force' to overwrite scaffold files."
        )

    files: dict[Path, str] = {
        config_path: render_airflake_toml(project_name),
        target_dir / ".env.example": _ENV_EXAMPLE,
        target_dir / ".gitignore": _GITIGNORE,
        target_dir / "main.py": _MAIN_PY,
        target_dir / "plugins" / ".gitkeep": "",
    }

    for file_path, content in files.items():
        if file_path.exists() and not args.force:
            continue
        file_path.parent.mkdir(parents=True, exist_ok=True)
        file_path.write_text(content, encoding="utf-8")

    logger.info(f"Created Airflake project '{project_name}' at {target_dir}")
    if initialize_here:
        logger.info("Next steps: airflake setup && airflake run")
    else:
        logger.info(f"Next steps: cd {target_dir.name} && airflake setup && airflake run")
    return 0