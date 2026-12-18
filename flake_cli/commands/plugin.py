from __future__ import annotations

import argparse
from pathlib import Path

from airflake.logging import AnsiSink, Logger, LogTable
from airflake.plugins.manager import ConfigError, DependencyResolutionError, PluginManager

from ..project import CliError, add_external_plugin_to_toml, find_project_config


def _split_plugin_spec(target: str) -> tuple[str, str]:
    """Splits 'module_or_path[:ClassName]' while preserving Windows drive prefixes (e.g. 'C:')."""
    search_from = 2 if (len(target) >= 2 and target[1] == ":" and target[0].isalpha()) else 0
    colon_idx = target.find(":", search_from)
    if colon_idx == -1:
        return target, ""
    return target[:colon_idx], target[colon_idx + 1 :]


def _is_remote_repo(target: str) -> bool:
    return target.startswith(("git+", "http://", "https://", "ssh://"))


def _is_local_or_module_spec(target: str) -> bool:
    path_part, class_part = _split_plugin_spec(target)
    return (
        bool(class_part)
        or path_part.endswith(".py")
        or "/" in path_part
        or "\\" in path_part
        or Path(path_part).exists()
    )


def _normalize_local_spec(target: str, root: Path) -> str:
    path_part, class_part = _split_plugin_spec(target)
    if path_part.endswith(".py") or "/" in path_part or "\\" in path_part or Path(path_part).exists():
        candidate = Path(path_part)
        resolved = candidate.resolve() if candidate.is_absolute() else (Path.cwd() / candidate).resolve()
        if not resolved.exists():
            # Fallback: try relative to project root
            resolved = (root / candidate).resolve()
        if not resolved.exists():
            raise CliError(f"Plugin path not found: '{path_part}'")

        try:
            rel = resolved.relative_to(root).as_posix()
            normalized_path = f"./{rel}"
        except ValueError:
            normalized_path = resolved.as_posix()

        return f"{normalized_path}:{class_part}" if class_part else normalized_path

    return target


def register_parser(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    plugin_parser = subparsers.add_parser(
        "plugin",
        aliases=["plugins"],
        help="Manage Airflake plugins.",
    )
    plugin_sub = plugin_parser.add_subparsers(dest="plugin_command", required=True)

    list_parser = plugin_sub.add_parser("list", help="List plugins configured in airflake.toml.")
    list_parser.add_argument(
        "--path",
        default=None,
        help="Project directory or path to airflake.toml.",
    )
    list_parser.set_defaults(handler=handle_plugin_list)

    install_parser = plugin_sub.add_parser(
        "install",
        help="Install a plugin (official store by default, 3rd-party repo, or local spec).",
    )
    install_parser.add_argument(
        "target",
        help="Plugin ID (official store), local path/module spec, or resporitory URL.",
    )
    install_parser.add_argument(
        "--path",
        default=None,
        help="Project directory or path to airflake.toml.",
    )
    install_parser.add_argument(
        "--repo",
        action="store_true",
        help="Install plugin from a 3rd-party repository instead of the official store.",
    )
    install_parser.add_argument(
        "--local",
        action="store_true",
        help="Treat target as a local '.py' path or importable Python module spec.",
    )
    install_parser.set_defaults(handler=handle_plugin_install)


def handle_plugin_list(args: argparse.Namespace) -> int:
    logger = Logger(source="cli", sinks=[AnsiSink()])
    _, toml_path = find_project_config(args.path)

    try:
        pm = PluginManager.from_toml(toml_path)
    except (ConfigError, DependencyResolutionError, FileNotFoundError, ImportError, TypeError) as exc:
        raise CliError(f"Failed to load plugins: {exc}") from exc

    if not pm.plugins:
        logger.info("No external plugins configured in airflake.toml.")
        return 0

    rows: list[list[str]] = []
    for plugin in pm.plugins:
        manifest = plugin.myManifest()
        rows.append(
            [
                manifest.getId(),
                manifest.getVersionString(),
                manifest.getDisplayName(),
                manifest.getSourceDir() or "-",
            ]
        )

    table = LogTable(
        headers=["ID", "Version", "Display Name", "Source Dir"],
        rows=rows,
        title="Configured Plugins",
        ansi=True,
    )
    print(table.render())
    return 0


def handle_plugin_install(args: argparse.Namespace) -> int:
    logger = Logger(source="cli", sinks=[AnsiSink()])
    root, toml_path = find_project_config(args.path)
    target: str = args.target

    if args.repo or _is_remote_repo(target):
        raise CliError(
            "Installing plugins from 3rd-party repositories is not implemented yet. "
            "Use a local path or importable module spec (e.g. './plugins/my_plugin.py' or 'pkg.mod:Class').",
            exit_code=2,
        )

    if not args.local and not _is_local_or_module_spec(target):
        raise CliError(
            f"Official Airflake plugin store is not available yet (cannot fetch '{target}'). "
            "Pass a local path or module spec (e.g. './plugins/my_plugin.py' or 'pkg.mod:Class').",
            exit_code=2,
        )

    spec = _normalize_local_spec(target, root)

    try:
        pm = PluginManager.from_toml(toml_path)
    except (ConfigError, DependencyResolutionError, FileNotFoundError, ImportError, TypeError) as exc:
        raise CliError(f"Failed to load '{toml_path}': {exc}") from exc

    if spec in pm.settings.plugins.external:
        logger.info(f"Plugin '{spec}' is already listed in {toml_path.name}.")
        return 0

    try:
        instance = pm.import_plugin(spec)
    except (DependencyResolutionError, FileNotFoundError, ImportError, TypeError) as exc:
        raise CliError(f"Could not validate plugin '{spec}': {exc}") from exc

    add_external_plugin_to_toml(toml_path, spec)
    manifest = instance.myManifest()
    logger.info(
        f"Added plugin '{manifest.getId()}' v{manifest.getVersionString()} ({spec}) to {toml_path.name}"
    )
    return 0