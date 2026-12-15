from __future__ import annotations

import os
import re
from pathlib import Path

from .base import SecretParseError, SecretProvider, SecretsManager

_KEY_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

_DOUBLE_QUOTE_ESCAPES: dict[str, str] = {
    "n": "\n",
    "r": "\r",
    "t": "\t",
    "\\": "\\",
    '"': '"',
}


def _unescape_double_quoted(raw: str) -> str:
    out: list[str] = []
    i = 0
    length = len(raw)
    while i < length:
        ch = raw[i]
        if ch == "\\" and i + 1 < length:
            nxt = raw[i + 1]
            if nxt in _DOUBLE_QUOTE_ESCAPES:
                out.append(_DOUBLE_QUOTE_ESCAPES[nxt])
                i += 2
                continue
        out.append(ch)
        i += 1
    return "".join(out)


def parse_dotenv(content: str, *, source_name: str = ".env") -> dict[str, str]:
    """
    Parses '.env' formatted text into a key-value dictionary without mutating 'os.environ'.
    Supports 'export KEY=VAL', single/double quotes, escape sequences, and '#' comments.
    """
    result: dict[str, str] = {}

    for line_no, raw_line in enumerate(content.splitlines(), start=1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue

        if line.startswith("export "):
            line = line[7:].lstrip()

        if "=" not in line:
            raise SecretParseError(f"Invalid syntax in {source_name}:{line_no} (missing '=')")

        key_part, val_part = line.split("=", 1)
        key = key_part.strip()
        if not _KEY_RE.match(key):
            raise SecretParseError(f"Invalid variable name {key!r} in {source_name}:{line_no}")

        val = val_part.lstrip()
        if not val:
            result[key] = ""
            continue

        quote = val[0]
        if quote in ('"', "'"):
            end_idx = -1
            idx = 1
            while idx < len(val):
                if val[idx] == "\\" and quote == '"':
                    idx += 2
                    continue
                if val[idx] == quote:
                    end_idx = idx
                    break
                idx += 1

            if end_idx == -1:
                raise SecretParseError(
                    f"Unterminated {quote} quote for '{key}' in {source_name}:{line_no}"
                )

            trailing = val[end_idx + 1 :].strip()
            if trailing and not trailing.startswith("#"):
                raise SecretParseError(
                    f"Unexpected trailing characters after closing quote in {source_name}:{line_no}"
                )

            inner = val[1:end_idx]
            result[key] = _unescape_double_quoted(inner) if quote == '"' else inner
        else:
            # Strip inline comments proceded by whitespace ('KEY=value # comment')
            comment_split = re.split(r"\s+#", val, maxsplit=1)
            result[key] = comment_split[0].rstrip()

    return result


class EnvFileProvider(SecretProvider):
    """Loads secrets from a '.env' file on disk."""

    def __init__(self, path: str | os.PathLike[str], *, required: bool = False) -> None:
        self.path: Path = Path(path).resolve()
        self.required: bool = required
        self._values: dict[str, str] = {}
        self.reload()

    @property
    def name(self) -> str:
        return f"env-file:{self.path.name}"

    def reload(self) -> None:
        if not self.path.is_file():
            if self.required:
                raise FileNotFoundError(f"Required .env file not found: {self.path}")
            self._values = {}
            return

        content = self.path.read_text(encoding="utf-8")
        self._values = parse_dotenv(content, source_name=str(self.path))

    def get(self, key: str) -> str | None:
        return self._values.get(key)


class SystemEnvProvider(SecretProvider):
    """Reads secrets from process environment variables ('os.environ')."""

    def __init__(self, prefix: str = "") -> None:
        self.prefix: str = prefix

    @property
    def name(self) -> str:
        return f"system-env({self.prefix}*)" if self.prefix else "system-env"

    def get(self, key: str) -> str | None:
        return os.environ.get(f"{self.prefix}{key}")


def create_local_secrets(
    root_dir: str | os.PathLike[str],
    *,
    environment: str | None = None,
    env_prefix: str = "",
) -> SecretsManager:
    """
    Builds the standard local/self-hosted SecretsManager anchored to 'root_dir'.
    Priority (highest to lowest):
    1. Process environment ('os.environ')
    2. '.env.<environment>' (if 'environment' is set, e.g. '.env.production')
    3. '.env.local'
    4. '.env'
    """
    root = Path(root_dir).resolve()
    providers: list[SecretProvider] = [SystemEnvProvider(prefix=env_prefix)]

    if environment:
        providers.append(EnvFileProvider(root / f".env.{environment}"))

    providers.append(EnvFileProvider(root / ".env.local"))
    providers.append(EnvFileProvider(root / ".env"))

    return SecretsManager(providers)