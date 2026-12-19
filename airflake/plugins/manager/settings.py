from __future__ import annotations

import json
import os
import re
import tomllib
from dataclasses import asdict, dataclass, field, fields, is_dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, TypeVar, cast

if TYPE_CHECKING:
    from airflake.secrets import SecretsManager

T = TypeVar("T")

_BARE_KEY_RE = re.compile(r"^[A-Za-z0-9_-]+$")
_SECTION_HEADER_RE = re.compile(r"^\s*\[([^\[\]]+)\]\s*(?:#.*)?$")
_TABLE_OR_ARRAY_HEADER_RE = re.compile(r"^\s*\[{1,2}[^\[\]]+\]{1,2}\s*(?:#.*)?$")


class ConfigError(Exception):
    """Raised when airflake.toml is missing or invalid."""


def _lookup_section(data: dict[str, Any], plugin_id: str) -> dict[str, Any]:
    """Resolves both literal keys (`["af.panel"]`) and dotted TOML tables (`[af.panel]`)."""
    direct = data.get(plugin_id)
    if isinstance(direct, dict):
        return dict(direct)

    node: Any = data
    for part in plugin_id.split("."):
        if not isinstance(node, dict) or part not in node:
            return {}
        node = node[part]
    return dict(node) if isinstance(node, dict) else {}


def _format_toml_key(key: str) -> str:
    return key if _BARE_KEY_RE.match(key) else json.dumps(key, ensure_ascii=False)


def _format_toml_value(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return repr(value)
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, (list, tuple)):
        return "[" + ", ".join(_format_toml_value(item) for item in value) + "]"
    if isinstance(value, dict):
        pairs = ", ".join(
            f"{_format_toml_key(str(k))} = {_format_toml_value(v)}"
            for k, v in value.items()
            if v is not None
        )
        return "{ " + pairs + " }" if pairs else "{}"
    raise ConfigError(f"Unsupported TOML value type: {type(value).__name__}")


def _write_missing_section_keys(
    toml_path: Path,
    plugin_id: str,
    defaults: dict[str, Any],
) -> bool:
    """
    Appends missing keys for `[plugin_id]` directly into `toml_path` without
    overwriting user-defined values or writing interpolated secrets.
    """
    if not defaults:
        return False

    content = toml_path.read_text(encoding="utf-8")
    try:
        disk_data = tomllib.loads(content)
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"Failed to parse {toml_path}: {exc}") from exc

    existing = _lookup_section(disk_data, plugin_id)
    missing = {k: v for k, v in defaults.items() if k not in existing}
    if not missing:
        return False

    new_entries = [
        f"{_format_toml_key(k)} = {_format_toml_value(v)}"
        for k, v in missing.items()
    ]

    lines = content.splitlines()
    accepted_headers = {plugin_id, json.dumps(plugin_id), f"'{plugin_id}'"}
    section_start: int | None = None
    for idx, line in enumerate(lines):
        match = _SECTION_HEADER_RE.match(line)
        if match and match.group(1).strip() in accepted_headers:
            section_start = idx
            break

    if section_start is None:
        prefix = content.rstrip()
        block = f"[{plugin_id}]\n" + "\n".join(new_entries) + "\n"
        new_content = f"{prefix}\n\n{block}" if prefix else block
    else:
        section_end = len(lines)
        for idx in range(section_start + 1, len(lines)):
            if _TABLE_OR_ARRAY_HEADER_RE.match(lines[idx]):
                section_end = idx
                break

        insert_at = section_end
        while insert_at > section_start + 1 and not lines[insert_at - 1].strip():
            insert_at -= 1

        new_lines = [*lines[:insert_at], *new_entries, *lines[insert_at:]]
        new_content = "\n".join(new_lines) + "\n"

    # Validate before overwriting airflake.toml
    try:
        tomllib.loads(new_content)
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"Refusing to write invalid TOML to {toml_path}: {exc}") from exc

    toml_path.write_text(new_content, encoding="utf-8")
    return True


@dataclass(slots=True, frozen=True)
class ProjectPaths:
    """Resolves project-relative paths deterministically against 'root'."""

    root: Path

    @classmethod
    def from_dir(cls, root_dir: str | os.PathLike[str]) -> ProjectPaths:
        resolved = Path(root_dir).resolve()
        if not resolved.exists() or not resolved.is_dir():
            raise NotADirectoryError(f"Active directory does not exist or is not a directory: {resolved}")
        return cls(root=resolved)

    def resolve(self, *parts: str | os.PathLike[str]) -> Path:
        if not parts:
            return self.root
        first = Path(parts[0])
        if first.is_absolute():
            return first.joinpath(*parts[1:]).resolve()
        return self.root.joinpath(*parts).resolve()

    def join_str(self, *parts: str) -> str:
        return os.path.join(str(self.root), *parts)


@dataclass(slots=True)
class ProjectSettings:
    name: str = "airflake-app"
    version: str = "0.1.0"
    environment: str = "development"
    hide_validation_details: bool = False


@dataclass(slots=True)
class PluginSettings:
    enabled: list[str] = field(default_factory=list)
    external: list[str] = field(default_factory=list)
    auto_discover: bool = False


@dataclass(slots=True)
class AirflakeSettings:
    project: ProjectSettings = field(default_factory=ProjectSettings)
    plugins: PluginSettings = field(default_factory=PluginSettings)
    raw: dict[str, Any] = field(default_factory=dict)
    config_path: Path | None = None

    @classmethod
    def from_toml(
        cls,
        path: str | os.PathLike[str],
        *,
        secrets: SecretsManager | None = None,
    ) -> AirflakeSettings:
        config_path = Path(path).resolve()
        if not config_path.is_file():
            raise ConfigError(f"Configuration file not found: {config_path}")

        try:
            raw: dict[str, Any] = tomllib.loads(config_path.read_text(encoding="utf-8"))
        except tomllib.TOMLDecodeError as exc:
            raise ConfigError(f"Failed to parse {config_path}: {exc}") from exc

        if secrets is not None:
            interpolated = secrets.interpolate(raw)
            if not isinstance(interpolated, dict):
                raise ConfigError(f"Interpolated configuration from {config_path} must be a mapping.")
            raw = interpolated

        return cls.from_dict(raw, config_path=config_path)

    @classmethod
    def from_dict(
        cls,
        data: dict[str, Any],
        *,
        config_path: Path | None = None,
    ) -> AirflakeSettings:
        project_raw = data.get("project", {})
        plugins_raw = data.get("plugins", {})

        return cls(
            project=ProjectSettings(
                name=str(project_raw.get("name", "airflake-app")),
                version=str(project_raw.get("version", "0.1.0")),
                environment=str(project_raw.get("environment", "development")),
                hide_validation_details=bool(project_raw.get("hide_validation_details", False)),
            ),
            plugins=PluginSettings(
                enabled=list(plugins_raw.get("enabled", [])),
                external=list(plugins_raw.get("external", [])),
                auto_discover=bool(plugins_raw.get("auto_discover", False)),
            ),
            raw=data,
            config_path=config_path,
        )

    def plugin_config(self, plugin_id: str) -> dict[str, Any]:
        """Returns the configuration table '[<plugin_id>]' from airflake.toml if present."""
        return _lookup_section(self.raw, plugin_id)

    def _merge_plugin_defaults(self, plugin_id: str, defaults: dict[str, Any]) -> None:
        direct = self.raw.get(plugin_id)
        if isinstance(direct, dict):
            for k, v in defaults.items():
                direct.setdefault(k, v)
            return

        node: dict[str, Any] = self.raw
        parts = plugin_id.split(".")
        for part in parts[:-1]:
            nxt = node.get(part)
            if not isinstance(nxt, dict):
                nxt = {}
                node[part] = nxt
            node = nxt

        leaf = node.get(parts[-1])
        if not isinstance(leaf, dict):
            leaf = {}
            node[parts[-1]] = leaf
        for k, v in defaults.items():
            leaf.setdefault(k, v)

    def load_plugin_config(self, plugin_id: str, cls: type[T]) -> T:
        """Instantiates a plugin config dataclass from `airflake.toml` with defaults."""
        target_cls: Any = cls
        if not (is_dataclass(target_cls) and isinstance(target_cls, type)):
            raise TypeError(f"Expected a dataclass type, got {cls!r}")
        raw_section = self.plugin_config(plugin_id)
        allowed = {f.name for f in fields(target_cls) if f.init}
        kwargs = {k: v for k, v in raw_section.items() if k in allowed}
        return cast(T, target_cls(**kwargs))

    def ensure_plugin_config(self, plugin_id: str, defaults: T) -> T:
        """
        Writes missing default fields for `plugin_id` into `airflake.toml` (never overwriting
        existing user values), updates in-memory settings, and returns the merged dataclass.
        """
        target: Any = defaults
        if not is_dataclass(target) or isinstance(target, type):
            raise TypeError(f"Expected a dataclass instance, got {defaults!r}")

        default_data = {k: v for k, v in asdict(target).items() if v is not None}

        if self.config_path is not None and self.config_path.is_file():
            _write_missing_section_keys(self.config_path, plugin_id, default_data)

        self._merge_plugin_defaults(plugin_id, default_data)
        return self.load_plugin_config(plugin_id, type(defaults))