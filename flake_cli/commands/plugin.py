from __future__ import annotations

import argparse
import json
import keyword
import tomllib
from pathlib import Path
from string import ascii_letters, ascii_lowercase, digits

from airflake.logging import AnsiSink, Logger, LogTable
from airflake.plugins.manager import ConfigError, DependencyResolutionError, PluginManager

from ..project import CliError, add_external_plugin_to_toml, find_project_config

_VALID_PLUGIN_ID_CHARS = frozenset(ascii_lowercase + digits + ".")
_VALID_SOURCE_DIR_CHARS = frozenset(ascii_letters + digits + "_.")


def _split_plugin_spec(target: str) -> tuple[str, str]:
    """Splits `module_or_path[:ClassName]` while preserving Windows drive prefixes (e.g. `C:`)."""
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


def validate_plugin_id(plugin_id: str) -> str:
    cleaned = plugin_id.strip()
    if len(cleaned) < 3 or len(cleaned) > 48:
        raise CliError(f"Invalid plugin ID '{plugin_id}'. Length must be 3-48 characters.")
    if any(ch not in _VALID_PLUGIN_ID_CHARS for ch in cleaned):
        raise CliError(
            f"Invalid plugin ID '{plugin_id}'. Only lowercase a-z, digits 0-9, and dots are allowed."
        )
    if cleaned.startswith(".") or cleaned.endswith(".") or ".." in cleaned:
        raise CliError(
            f"Invalid plugin ID '{plugin_id}'. Cannot start/end with '.' or contain '..'."
        )
    return cleaned


def _plugin_slug(plugin_id: str) -> str:
    slug = plugin_id.replace(".", "_")
    if keyword.iskeyword(slug):
        slug = f"{slug}_plugin"
    return slug


def _plugin_class_name(plugin_id: str) -> str:
    parts = [part for part in plugin_id.split(".") if part]
    name = "".join(part.capitalize() for part in parts) + "Plugin"
    if name[0].isdigit():
        name = f"P{name}"
    return name


def _render_plugin_template(
    plugin_id: str,
    class_name: str,
    display_name: str,
    authors: list[str],
    source_dir: str | None,
) -> str:
    secret_env_name = f"{plugin_id.replace('.', '_').upper()}_API_KEY"
    manifest_parts = [
        f"Manifest({json.dumps(plugin_id)})",
        ".version(0, 1, 0)",
        f".displayName({json.dumps(display_name)})",
    ]
    if authors:
        authors_args = ", ".join(json.dumps(a) for a in authors)
        manifest_parts.append(f".authors({authors_args})")
    if source_dir is not None:
        manifest_parts.append(f".sourceDir({json.dumps(source_dir)})")

    manifest_block = "\n                ".join(manifest_parts)

    return (
        "from __future__ import annotations\n"
        "\n"
        "from airflake.plugins.base import Plugin\n"
        "from airflake.plugins.manifest import Manifest  # , Dependency\n"
        "\n"
        "\n"
        f"class {class_name}(Plugin):\n"
        "    def myManifest(self) -> Manifest:\n"
        "        return (\n"
        f"            {manifest_block}\n"
        "        )\n"
        "\n"
        "    def onInstall(self) -> None:\n"
        '        """Called during `airflake setup` to prepare files or directories."""\n'
        f"        self.logger.info(\"Installing plugin '{plugin_id}'\")\n"
        "\n"
        "    def onStart(self) -> None:\n"
        '        """Called before plugins are ready; wire dependencies and read config/secrets here."""\n'
        f"        config = self.plugman.settings.plugin_config({json.dumps(plugin_id)})\n"
        f"        api_key = self.plugman.secrets.get({json.dumps(secret_env_name)})\n"
        f"        # Use self.plugman.secrets.require({json.dumps(secret_env_name)}) if mandatory.\n"
        "        self.logger.info(\n"
        f"            f\"Starting '{plugin_id}' (config keys: {{list(config.keys())}}, \"\n"
        '            f"secret set: {api_key is not None})"\n'
        "        )\n"
        "\n"
        "    def onReady(self) -> None:\n"
        '        """Called after all plugins have initialized."""\n'
        f"        self.logger.info(\"Plugin '{plugin_id}' is ready\")\n"
        "        # Example nested trace group:\n"
        f"        # req_log = self.logger.group('req-1', metadata={{'plugin': {json.dumps(plugin_id)}}})\n"
        '        # req_log.debug("Handled request")\n'
        "\n"
        "    def onExit(self) -> None:\n"
        '        """Called when the application is shutting down."""\n'
        f"        self.logger.info(\"Stopping '{plugin_id}'\")\n"
    )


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

    new_parser = plugin_sub.add_parser(
        "new",
        aliases=["create"],
        help="Scaffold a new local plugin inside `plugins/`.",
    )
    new_parser.add_argument(
        "id",
        help="Unique plugin ID (3-48 chars, lowercase a-z, 0-9, and dots).",
    )
    new_parser.add_argument(
        "--path",
        default=None,
        help="Project directory or path to airflake.toml.",
    )
    new_parser.add_argument(
        "--display-name",
        default=None,
        help="Human-readable plugin display name (max 48 characters).",
    )
    new_parser.add_argument(
        "--author",
        action="append",
        default=[],
        help="Plugin author name (repeatable, max 96 characters each).",
    )
    new_parser.add_argument(
        "--source-dir",
        default=None,
        help="Optional user source directory created on `setup` (3-48 chars: a-zA-Z0-9_.).",
    )
    new_parser.add_argument(
        "--package",
        action="store_true",
        help="Generate a package directory (`plugins/<name>/__init__.py`) instead of a single file.",
    )
    new_parser.add_argument(
        "--no-register",
        action="store_true",
        help="Do not add the new plugin to `[plugins].external` in airflake.toml.",
    )
    new_parser.add_argument(
        "--force",
        action="store_true",
        help="Overwrite existing plugin file if it already exists.",
    )
    new_parser.set_defaults(handler=handle_plugin_new)

    install_parser = plugin_sub.add_parser(
        "install",
        help="Install a plugin (official store by default, 3rd-party repo, or local spec).",
    )
    install_parser.add_argument(
        "target",
        help="Plugin ID (official store), local path/module spec, or repository URL.",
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
        help="Treat target as a local `.py` path or importable Python module spec.",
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
        logger.info("No plugins configured in airflake.toml.")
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


def handle_plugin_new(args: argparse.Namespace) -> int:
    logger = Logger(source="cli", sinks=[AnsiSink()])
    root, toml_path = find_project_config(args.path)

    plugin_id = validate_plugin_id(args.id)

    display_name = (
        args.display_name
        if args.display_name is not None
        else " ".join(part.capitalize() for part in plugin_id.split("."))[:48]
    )
    if not display_name or len(display_name) > 48:
        raise CliError("Display name must be between 1 and 48 characters.")

    authors: list[str] = list(args.author)
    for author in authors:
        if not author or len(author) > 96:
            raise CliError("Author names must be between 1 and 96 characters.")

    source_dir: str | None = args.source_dir
    if source_dir is not None:
        if len(source_dir) < 3 or len(source_dir) > 48:
            raise CliError("Source directory name must be between 3 and 48 characters.")
        if any(ch not in _VALID_SOURCE_DIR_CHARS for ch in source_dir):
            raise CliError(
                "Source directory name may only contain letters, digits, '_' and '.'."
            )

    slug = _plugin_slug(plugin_id)
    class_name = _plugin_class_name(plugin_id)
    plugins_dir = root / "plugins"

    if args.package:
        target_file = plugins_dir / slug / "__init__.py"
        spec = f"./plugins/{slug}"
    else:
        target_file = plugins_dir / f"{slug}.py"
        spec = f"./plugins/{slug}.py"

    if target_file.exists() and not args.force:
        raise CliError(f"Plugin file '{target_file}' already exists. Use '--force' to overwrite.")

    try:
        raw_toml = tomllib.loads(toml_path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        raise CliError(f"Invalid TOML in '{toml_path}': {exc}") from exc

    auto_discover = bool(
        isinstance(raw_toml.get("plugins"), dict)
        and raw_toml["plugins"].get("auto_discover", False)
    )

    target_file.parent.mkdir(parents=True, exist_ok=True)
    target_file.write_text(
        _render_plugin_template(plugin_id, class_name, display_name, authors, source_dir),
        encoding="utf-8",
    )

    logger.info(f"Created plugin '{plugin_id}' ({class_name}) at {target_file}")

    if auto_discover:
        logger.info("`auto_discover` is enabled — plugin will be loaded automatically.")
    elif not args.no_register:
        added = add_external_plugin_to_toml(toml_path, spec)
        if added:
            logger.info(f"Registered '{spec}' in {toml_path.name}")
    else:
        logger.info(f"Skipped TOML registration (add '{spec}' via `airflake plugin install`).")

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