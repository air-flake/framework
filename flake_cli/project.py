from __future__ import annotations

import json
import re
import sys
import tomllib
from pathlib import Path

CONFIG_FILENAME = "airflake.toml"
_PROJECT_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_SECTION_HEADER_RE = re.compile(r"^\s*\[[^\[\]]+\]\s*(?:#.*)?$")
_EXTERNAL_KEY_RE = re.compile(r"^\s*external\s*=")


class CliError(Exception):
    """User-facing CLI error mapped cleanly to a process exit code."""

    def __init__(self, message: str, *, exit_code: int = 1) -> None:
        super().__init__(message)
        self.exit_code: int = exit_code


def validate_project_name(name: str) -> str:
    cleaned = name.strip()
    if not _PROJECT_NAME_RE.match(cleaned):
        raise CliError(
            f"Invalid project name '{name}'. "
            "Use 1-64 characters: letters, digits, '.', '_', or '-' (starting with a letter or digit)."
        )
    return cleaned


def find_project_config(target: str | Path | None = None) -> tuple[Path, Path]:
    """
    Locates '(project_root, airflake_toml_path)'.
    When 'target' is None, walks upward from the current working directory.
    """
    if target is None:
        start = Path.cwd().resolve()
        for candidate_dir in (start, *start.parents):
            config_path = candidate_dir / CONFIG_FILENAME
            if config_path.is_file():
                return candidate_dir, config_path
        raise CliError(
            f"Could not find '{CONFIG_FILENAME}' in '{start}' or any parent directory."
        )

    resolved = Path(target).resolve()
    if resolved.is_file():
        return resolved.parent, resolved
    if resolved.is_dir():
        config_path = resolved / CONFIG_FILENAME
        if config_path.is_file():
            return resolved, config_path
        raise CliError(f"Directory '{resolved}' does not contain '{CONFIG_FILENAME}'.")

    raise CliError(f"Path does not exist: '{resolved}'")


def find_project_python(root: Path) -> str:
    """
    Prefers a local `.venv`/`venv` interpreter inside the project directory,
    falling back to the interpreter currently running the CLI.
    """
    candidates = (
        root / ".venv" / "Scripts" / "python.exe",
        root / ".venv" / "bin" / "python",
        root / "venv" / "Scripts" / "python.exe",
        root / "venv" / "bin" / "python",
    )
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    return sys.executable    


def render_airflake_toml(
    name: str,
    *,
    version: str = "0.1.0",
    environment: str = "development",
) -> str:
    return (
        "[project]\n"
        f"name = {json.dumps(name)}\n"
        f"version = {json.dumps(version)}\n"
        f"environment = {json.dumps(environment)}\n"
        "\n"
        "[plugins]\n"
        "enabled = []\n"
        "external = []\n"
    )


def _format_string_array(items: list[str]) -> str:
    if not items:
        return "[]"
    inner = ",\n".join(f"    {json.dumps(item)}" for item in items)
    return f"[\n{inner},\n]"


def _find_array_end(lines: list[str], start_idx: int) -> int:
    depth = 0
    started = False
    in_quote: str | None = None
    escaped = False

    for idx in range(start_idx, len(lines)):
        line = lines[idx]
        for ch in line:
            if escaped:
                escaped = False
                continue
            if in_quote is not None:
                if ch == "\\" and in_quote == '"':
                    escaped = True
                elif ch == in_quote:
                    in_quote = None
                continue
            if ch == "#":
                break
            if ch in ('"', "'"):
                in_quote = ch
                continue
            if ch == "[":
                depth += 1
                started = True
            elif ch == "]":
                depth -= 1
                if started and depth == 0:
                    return idx

    raise CliError(f"Could not find closing ']' for '[plugins].external' in {CONFIG_FILENAME}.")


def add_external_plugin_to_toml(toml_path: Path, plugin_spec: str) -> bool:
    """
    Appends 'plugin_spec' to '[plugins].external' inside 'airflake.toml'.
    Returns True if the file was modified, or False if the spec was already listed.
    """
    content = toml_path.read_text(encoding="utf-8")
    try:
        parsed = tomllib.loads(content)
    except tomllib.TOMLDecodeError as exc:
        raise CliError(f"Invalid TOML in '{toml_path}': {exc}") from exc

    plugins_section = parsed.get("plugins", {})
    if not isinstance(plugins_section, dict):
        raise CliError(f"Section '[plugins]' in '{toml_path}' must be a TOML table.")

    existing = list(plugins_section.get("external", []))
    if plugin_spec in existing:
        return False

    updated = [*existing, plugin_spec]
    replacement_block = f"external = {_format_string_array(updated)}"

    lines = content.splitlines()
    section_start: int | None = None
    for idx, line in enumerate(lines):
        if line.strip() == "[plugins]":
            section_start = idx
            break

    if section_start is None:
        prefix = content.rstrip()
        addition = f"\n\n[plugins]\nenabled = []\n{replacement_block}\n"
        new_content = (prefix + addition) if prefix else addition.lstrip()
    else:
        section_end = len(lines)
        for idx in range(section_start + 1, len(lines)):
            if _SECTION_HEADER_RE.match(lines[idx]):
                section_end = idx
                break

        ext_start: int | None = None
        for idx in range(section_start + 1, section_end):
            if _EXTERNAL_KEY_RE.match(lines[idx]):
                ext_start = idx
                break

        if ext_start is not None:
            ext_end = _find_array_end(lines, ext_start)
            new_lines = [
                *lines[:ext_start],
                *replacement_block.splitlines(),
                *lines[ext_end + 1 :],
            ]
        else:
            new_lines = [
                *lines[: section_start + 1],
                *replacement_block.splitlines(),
                *lines[section_start + 1 :],
            ]
        new_content = "\n".join(new_lines) + "\n"

    # Validate before overwriting the user's configuration file
    try:
        tomllib.loads(new_content)
    except tomllib.TOMLDecodeError as exc:
        raise CliError(f"Refusing to write invalid TOML to '{toml_path}': {exc}") from exc

    toml_path.write_text(new_content, encoding="utf-8")
    return True