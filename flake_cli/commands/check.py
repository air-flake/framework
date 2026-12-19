from __future__ import annotations

import argparse
import os
import re
import sys
import tomllib
from pathlib import Path
from typing import Any

from airflake.logging import LogTable
from airflake.plugins.manager import (
    AirflakeSettings,
    DependencyResolutionError,
    PluginManager,
)
from airflake.secrets import (
    SecretNotFoundError,
    SecretParseError,
    SecretsManager,
    SystemEnvProvider,
    create_local_secrets,
)

from ..project import find_project_config

# Mirrors airflake.secrets.base._INTERPOLATION_RE
_INTERPOLATION_RE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)(?::-(.*?))?\}")


def _collect_placeholders(value: Any, found: list[tuple[str, str | None]]) -> None:
    if isinstance(value, str):
        for match in _INTERPOLATION_RE.finditer(value):
            found.append((match.group(1), match.group(2)))
    elif isinstance(value, dict):
        for item in value.values():
            _collect_placeholders(item, found)
    elif isinstance(value, list):
        for item in value:
            _collect_placeholders(item, found)


def _format_status(status: str, *, use_ansi: bool) -> str:
    if not use_ansi:
        return status
    colors = {
        "PASS": "\x1b[1;32m",
        "WARN": "\x1b[1;33m",
        "FAIL": "\x1b[1;31m",
    }
    color = colors.get(status, "")
    return f"{color}{status}\x1b[0m" if color else status


def _format_deps(deps: list[Any]) -> str:
    if not deps:
        return "-"
    parts: list[str] = []
    for dep in deps:
        ver = ".".join(map(str, dep.pluginVersion))
        suffix = " (after)" if dep.startAfter else ""
        parts.append(f"{dep.pluginId} {dep.comparison} {ver}{suffix}")
    return ", ".join(parts)


def register_parser(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    parser = subparsers.add_parser(
        "check",
        aliases=["doctor"],
        help="Run dry-run diagnostics on airflake.toml, secrets, plugins, and dependencies.",
    )
    parser.add_argument(
        "path",
        nargs="?",
        default=None,
        help="Project directory or path to airflake.toml (defaults to auto-detect).",
    )
    parser.set_defaults(handler=handle_check)


def handle_check(args: argparse.Namespace) -> int:
    use_ansi = sys.stdout.isatty() and not bool(os.environ.get("NO_COLOR"))
    checks: list[tuple[str, str, str]] = []
    root, toml_path = find_project_config(args.path)

    # 1. Validate airflake.toml syntax & top-level schema
    try:
        raw_toml: dict[str, Any] = tomllib.loads(toml_path.read_text(encoding="utf-8"))
        checks.append(("Config", "PASS", f"Parsed {toml_path.name}"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        checks.append(("Config", "FAIL", f"Invalid {toml_path.name}: {exc}"))
        _print_report(root, checks, [], use_ansi=use_ansi)
        return 1

    project_raw = raw_toml.get("project", {})
    plugins_raw = raw_toml.get("plugins", {})
    if not isinstance(project_raw, dict):
        checks.append(("Config Schema", "FAIL", "Section '[project]' must be a TOML table."))
        project_raw = {}
    if not isinstance(plugins_raw, dict):
        checks.append(("Config Schema", "FAIL", "Section '[plugins]' must be a TOML table."))
        plugins_raw = {}

    external_raw = plugins_raw.get("external", [])
    external_specs: list[str] = []
    if not isinstance(external_raw, list) or not all(isinstance(x, str) for x in external_raw):
        checks.append(
            ("Plugins Config", "FAIL", "'[plugins].external' must be a list of strings.")
        )
    else:
        external_specs = list(external_raw)

    # 2. Load .env files and resolve target environment
    resolved_env = "development"
    raw_env = str(project_raw.get("environment", "development"))
    secrets: SecretsManager

    try:
        bootstrap = create_local_secrets(root)
        try:
            resolved_env = str(bootstrap.interpolate(raw_env))
        except SecretNotFoundError:
            resolved_env = "development"

        secrets = create_local_secrets(root, environment=resolved_env)
        present_env_files = [
            name
            for name in (f".env.{resolved_env}", ".env.local", ".env")
            if (root / name).is_file()
        ]
        if present_env_files:
            checks.append(("Env Files", "PASS", f"Loaded: {', '.join(present_env_files)}"))
        elif (root / ".env.example").is_file():
            checks.append(
                ("Env Files", "WARN", "No .env file found ('.env.example' exists).")
            )
        else:
            checks.append(("Env Files", "PASS", "No .env file present (using os.environ only)."))
    except SecretParseError as exc:
        checks.append(("Env Files", "FAIL", str(exc)))
        secrets = SecretsManager([SystemEnvProvider()])

    # 3. Scan ALL ${VAR} placeholders across airflake.toml without leaking secret values
    placeholders: list[tuple[str, str | None]] = []
    _collect_placeholders(raw_toml, placeholders)

    missing_required: list[str] = []
    fallback_used: list[str] = []
    resolved_vars: list[str] = []
    seen_missing: set[str] = set()
    seen_fallback: set[str] = set()
    seen_resolved: set[str] = set()

    for var_name, fallback in placeholders:
        raw_val = secrets.get_str(var_name)
        if raw_val is not None and (raw_val != "" or fallback is None):
            if var_name not in seen_resolved:
                seen_resolved.add(var_name)
                resolved_vars.append(var_name)
        elif fallback is not None:
            if var_name not in seen_fallback:
                seen_fallback.add(var_name)
                fallback_used.append(var_name)
        else:
            if var_name not in seen_missing:
                seen_missing.add(var_name)
                missing_required.append(var_name)

    if missing_required:
        checks.append(
            (
                "Secrets",
                "FAIL",
                f"Missing required: {', '.join(missing_required)}",
            )
        )
    elif fallback_used:
        checks.append(
            (
                "Secrets",
                "WARN",
                f"{len(resolved_vars)} resolved, default used for: {', '.join(fallback_used)}",
            )
        )
    elif resolved_vars:
        checks.append(("Secrets", "PASS", f"{len(resolved_vars)} variable(s) resolved."))
    else:
        checks.append(("Secrets", "PASS", "No ${VAR} placeholders in airflake.toml."))

    # 4. Dry-run plugin loading (never invokes lifecycle hooks)
    if not missing_required:
        try:
            interpolated = secrets.interpolate(raw_toml)
            settings_data = interpolated if isinstance(interpolated, dict) else raw_toml
        except SecretNotFoundError:
            settings_data = raw_toml
    else:
        settings_data = raw_toml

    settings = AirflakeSettings.from_dict(settings_data)
    pm = PluginManager(root, settings=settings, secrets=secrets)

    plugin_import_errors: list[str] = []
    for spec in external_specs:
        try:
            pm.import_plugin(spec)
        except (
            DependencyResolutionError,
            FileNotFoundError,
            ImportError,
            TypeError,
            ValueError,
            SyntaxError,
        ) as exc:
            plugin_import_errors.append(f"{spec}: {exc}")

    if settings.plugins.auto_discover:
        try:
            pm.discover_plugins()
        except Exception as exc:
            plugin_import_errors.append(f"auto_discover: {exc}")

    if plugin_import_errors:
        checks.append(("Plugin Imports", "FAIL", " | ".join(plugin_import_errors)))
    else:
        checks.append(("Plugin Imports", "PASS", f"Loaded {len(pm.plugins)} plugin(s)."))

    # 5. Validate semver dependency constraints & detect cycles via Kahn's sort
    ordered: list[Any] = []
    try:
        ordered = pm.resolve()
        checks.append(
            (
                "Dependencies",
                "PASS",
                f"Resolved boot order for {len(ordered)} plugin(s).",
            )
        )
    except (DependencyResolutionError, ValueError) as exc:
        checks.append(("Dependencies", "FAIL", str(exc)))

    _print_report(root, checks, ordered, use_ansi=use_ansi)
    return 1 if any(status == "FAIL" for _, status, _ in checks) else 0


def _print_report(
    root: Path,
    checks: list[tuple[str, str, str]],
    ordered: list[Any],
    *,
    use_ansi: bool,
) -> None:
    report_table = LogTable(
        headers=["Check", "Status", "Details"],
        rows=[
            [name, _format_status(status, use_ansi=use_ansi), details]
            for name, status, details in checks
        ],
        title=f"Airflake Check — {root.name}",
        ansi=use_ansi,
    )
    print(report_table.render())

    if ordered:
        boot_rows: list[list[str]] = []
        for idx, plugin in enumerate(ordered, start=1):
            manifest = plugin.myManifest()
            boot_rows.append(
                [
                    str(idx),
                    manifest.getId(),
                    manifest.getVersionString(),
                    _format_deps(manifest.getDependencies()),
                    manifest.getSourceDir() or "-",
                ]
            )
        boot_table = LogTable(
            headers=["#", "Plugin ID", "Version", "Dependencies", "Source Dir"],
            rows=boot_rows,
            title="Boot Order",
            ansi=use_ansi,
        )
        print(boot_table.render())