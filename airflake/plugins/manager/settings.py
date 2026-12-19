from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from airflake.secrets import SecretsManager


class ConfigError(Exception):
    """Raised when airflake.toml is missing or invalid."""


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

        return cls.from_dict(raw)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AirflakeSettings:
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
        )

    def plugin_config(self, plugin_id: str) -> dict[str, Any]:
        """Returns the configuration table '[<plugin_id>]' from airflake.toml if present."""
        section = self.raw.get(plugin_id, {})
        return dict(section) if isinstance(section, dict) else {}