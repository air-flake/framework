from __future__ import annotations

from pathlib import Path

import pytest

from airflake.secrets import (
    SecretNotFoundError,
    SecretParseError,
    SecretProvider,
    SecretStr,
    create_local_secrets,
    parse_dotenv,
)


def test_secret_str_masks_output() -> None:
    secret = SecretStr("super-secret-token")
    assert str(secret) == "********"
    assert repr(secret) == "SecretStr('********')"
    assert "super-secret-token" not in f"{secret}"
    assert secret.reveal() == "super-secret-token"


def test_parse_dotenv_formats() -> None:
    raw = """
    # Comment line
    BASIC=hello
    export EXPORTED=world
    INLINE_COMMENT=value # trailing comment
    SINGLE='raw # not comment \\n'
    DOUBLE="line1\\nline2 \\"quoted\\" # kept"
    EMPTY=
    """
    parsed = parse_dotenv(raw)
    assert parsed == {
        "BASIC": "hello",
        "EXPORTED": "world",
        "INLINE_COMMENT": "value",
        "SINGLE": "raw # not comment \\n",
        "DOUBLE": 'line1\nline2 "quoted" # kept',
        "EMPTY": "",
    }

    with pytest.raises(SecretParseError):
        parse_dotenv("UNTERMINATED=\"abc")


def test_provider_priority_and_cloud_override(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / ".env").write_text("DB_URL=postgres://base\nAPI_KEY=from_dotenv\n", encoding="utf-8")
    (tmp_path / ".env.local").write_text("DB_URL=postgres://local\n", encoding="utf-8")
    monkeypatch.setenv("API_KEY", "from_os_env")

    secrets = create_local_secrets(tmp_path)
    assert secrets.require_str("DB_URL") == "postgres://local"
    assert secrets.require_str("API_KEY") == "from_os_env"

    with pytest.raises(SecretNotFoundError):
        secrets.require("MISSING_KEY")

    # Simulate Airflake Cloud Secrets Manager plugging in with highest priority
    class FakeCloudProvider(SecretProvider):
        @property
        def name(self) -> str:
            return "airflake-cloud"

        def get(self, key: str) -> str | None:
            return "from_cloud_vault" if key == "API_KEY" else None

    secrets.add_provider(FakeCloudProvider(), prepend=True)
    assert secrets.require_str("API_KEY") == "from_cloud_vault"


def test_toml_interpolation(tmp_path: Path) -> None:
    (tmp_path / ".env").write_text("DB_HOST=db.internal\n", encoding="utf-8")
    secrets = create_local_secrets(tmp_path)

    cfg = {
        "database": {
            "url": "postgres://${DB_HOST}:${DB_PORT:-5432}/app",
        }
    }
    resolved = secrets.interpolate(cfg)
    assert resolved == {"database": {"url": "postgres://db.internal:5432/app"}}