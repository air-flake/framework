from __future__ import annotations

import re
from abc import ABC, abstractmethod
from typing import Any


class SecretNotFoundError(KeyError):
    """Raised when a required secret key is missing across all configured providers."""

    def __init__(self, key: str) -> None:
        self.key: str = key
        super().__init__(f"Required secret '{key}' is not set in any active secret provider.")


class SecretParseError(ValueError):
    """Raised when a secret value cannot be parsed into the requested type or .env syntax is invalid."""


class SecretStr:
    """
    Wraps a sensitive string so accidental printing, logging, or exception tracebacks
    never expose the raw secret value.
    """

    __slots__ = ("_value",)

    def __init__(self, value: str) -> None:
        if not isinstance(value, str):
            raise TypeError(f"SecretStr requires str, got {type(value).__name__}")
        self._value: str = value

    def reveal(self) -> str:
        """Explicitly returns the underlying plaintext secret."""
        return self._value

    def is_empty(self) -> bool:
        return len(self._value) == 0

    def __str__(self) -> str:
        return "********"

    def __repr__(self) -> str:
        return "SecretStr('********')"

    def __eq__(self, other: object) -> bool:
        if isinstance(other, SecretStr):
            return self._value == other._value
        return False

    def __hash__(self) -> int:
        return hash(self._value)

    def __bool__(self) -> bool:
        return bool(self._value)


class SecretProvider(ABC):
    """
    Abstract source of secrets.
    Core provides '.env' and 'os.environ' providers; Airflake Cloud plugs in its own 
    managed provider implementing this interface.
    """

    @property
    @abstractmethod
    def name(self) -> str:
        """Human-readable provider identifier (e.g. 'env-file', 'system-env', 'airflake-cloud')."""

    @abstractmethod
    def get(self, key: str) -> str | None:
        """Returns the raw secret value for 'key', or None if this provider does not define it."""

    def has(self, key: str) -> bool:
        return self.get(key) is not None

    def reload(self) -> None:
        """Optional hook to refresh cached secrets from disk or remote backend."""


_INTERPOLATION_RE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)(?::-(.*?))?\}")


class SecretsManager:
    """
    Resolves secrets across an ordered chain of 'SecretProvider' instances.
    Earlier providers in the list take precedence over later ones.
    """

    def __init__(self, providers: list[SecretProvider] | None = None) -> None:
        self._providers: list[SecretProvider] = list(providers) if providers else []

    @property
    def providers(self) -> tuple[SecretProvider, ...]:
        return tuple(self._providers)

    def add_provider(self, provider: SecretProvider, *, prepend: bool = False) -> None:
        """Registers an additional provider (use 'prepend=True' to give it highest priority)."""
        if prepend:
            self._providers.insert(0, provider)
        else:
            self._providers.append(provider)

    def reload(self) -> None:
        for provider in self._providers:
            provider.reload()

    def has(self, key: str) -> bool:
        return any(provider.has(key) for provider in self._providers)

    def get(self, key: str, default: str | None = None) -> SecretStr | None:
        for provider in self._providers:
            val = provider.get(key)
            if val is not None:
                return SecretStr(val)
        return SecretStr(default) if default is not None else None

    def get_str(self, key: str, default: str | None = None) -> str | None:
        secret = self.get(key, default=default)
        return secret.reveal() if secret is not None else None

    def require(self, key: str) -> SecretStr:
        secret = self.get(key)
        if secret is None:
            raise SecretNotFoundError(key)
        return secret

    def require_str(self, key: str) -> str:
        return self.require(key).reveal()

    def require_many(self, *keys: str) -> dict[str, SecretStr]:
        """Validates all required keys up front and reports every missing key at once."""
        missing = [k for k in keys if not self.has(k)]
        if missing:
            raise SecretNotFoundError(", ".join(missing))
        return {k: self.require(k) for k in keys}

    def get_int(self, key: str, default: int | None = None) -> int | None:
        raw = self.get_str(key)
        if raw is None:
            return default
        try:
            return int(raw.strip())
        except ValueError as exc:
            raise SecretParseError(f"Secret '{key}' must be an integer, got {raw!r}")

    def get_bool(self, key: str, default: bool | None = None) -> bool | None:
        raw = self.get_str(key)
        if raw is None:
            return default
        normalized = raw.strip().lower()
        if normalized in ("1", "true", "yes", "on"):
            return True
        if normalized in ("0", "false", "no", "off"):
            return False
        raise SecretParseError(f"Secret '{key}' must be a boolean, got {raw!r}")

    def interpolate(self, value: Any) -> Any:
        """
        Recursively resolves '${SECRET_KEY}' and '${SECRET_KEY:-fallback}' placeholders
        inside strings, dicts, and lists (e.g. parsed 'airflake.toml' data).
        """
        if isinstance(value, str):
            def _replace(match: re.Match[str]) -> str:
                var_name = match.group(1)
                fallback = match.group(2)
                resolved = self.get_str(var_name)
                if resolved is not None and (resolved != "" or fallback is None):
                    return resolved
                if fallback is not None:
                    return fallback
                raise SecretNotFoundError(var_name)

            return _INTERPOLATION_RE.sub(_replace, value)

        if isinstance(value, dict):
            return {k: self.interpolate(v) for k, v in value.items()}

        if isinstance(value, list):
            return [self.interpolate(item) for item in value]

        return value