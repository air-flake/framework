from __future__ import annotations

import io
from pathlib import Path

import pytest

from airflake.logging import AnsiSink, Logger, LogLevel, QueryableSink
from airflake.plugins.base import Plugin
from airflake.plugins.manager import PluginManager
from airflake.plugins.manifest import Manifest


@pytest.mark.asyncio
async def test_end_to_end_toml_secrets_discovery_and_logging(tmp_path: Path) -> None:
    (tmp_path / ".env").write_text(
        "APP_ENV=production\nPAY_HOST=base.example\n",
        encoding="utf-8",
    )
    (tmp_path / ".env.production").write_text(
        "PAY_HOST=prod.payments.internal\nPAY_TOKEN=tok_live_secret\n",
        encoding="utf-8",
    )
    (tmp_path / "airflake.toml").write_text(
        """
[project]
name = "integration-app"
environment = "${APP_ENV:-development}"

[plugins]
auto_discover = true
external = []

[payments]
api_url = "https://${PAY_HOST}:${PAY_PORT:-443}/v1"
""",
        encoding="utf-8",
    )

    plugins_dir = tmp_path / "plugins"
    plugins_dir.mkdir()

    # Single-file plugin using settings, SecretStr, plugin LogGroup, and nested trace LogGroup
    (plugins_dir / "payments.py").write_text(
        """
from airflake.plugins.base import Plugin
from airflake.plugins.manifest import Manifest

class PaymentsPlugin(Plugin):
    def myManifest(self) -> Manifest:
        return Manifest("payments").version(1, 0, 0)

    def onInstall(self) -> None:
        pass

    def onStart(self) -> None:
        url = self.plugman.settings.plugin_config("payments")["api_url"]
        token = self.plugman.secrets.require("PAY_TOKEN")
        self.logger.info(f"Configured {url}", metadata={"token": token})

    def onReady(self) -> None:
        req = self.logger.group("req-77", metadata={"route": "/charge"})
        req.info("Charging card")

    def onExit(self) -> None:
        pass
""",
        encoding="utf-8",
    )

    # Multi-file package plugin verifying directory discovery and relative imports
    audit_pkg = plugins_dir / "audit"
    audit_pkg.mkdir()
    (audit_pkg / "helper.py").write_text('AUDIT_TAG = "audit-ok"\n', encoding="utf-8")
    (audit_pkg / "__init__.py").write_text(
"""
from airflake.plugins.base import Plugin
from airflake.plugins.manifest import Manifest
from .helper import AUDIT_TAG

class AuditPlugin(Plugin):
    def myManifest(self) -> Manifest:
        return Manifest("audit").version(0, 1, 0)

    def onInstall(self) -> None:
        pass

    def onStart(self) -> None:
        self.logger.info(f"Audit ready: {AUDIT_TAG}")

    def onReady(self) -> None:
        pass

    def onExit(self) -> None:
        pass
""",
    encoding="utf-8",
    )

    # Ignored underscore file and helper module without any Plugin subclass
    (plugins_dir / "_ignored.py").write_text("raise RuntimeError('should not load')\n", encoding="utf-8")
    (plugins_dir / "utils.py").write_text("def helper() -> int:\n    return 42\n", encoding="utf-8")

    console_buf = io.StringIO()
    store = QueryableSink()
    root_logger = Logger.configure(
        source="airflake",
        sinks=[AnsiSink(console_buf, use_colors=False), store],
        min_level=LogLevel.DEBUG,
    )

    pm = PluginManager.from_toml(tmp_path)

    assert pm.logger is root_logger
    assert pm.get_service("secrets") is pm.secrets
    assert pm.get_service("logger") is pm.logger
    assert pm.settings.project.environment == "production"
    assert pm.settings.plugin_config("payments")["api_url"] == "https://prod.payments.internal:443/v1"
    assert pm.get_plugin("payments") is not None
    assert pm.get_plugin("audit") is not None

    # Repeated discovery must be idempotent
    assert pm.discover_plugins() == []

    async with pm:
        pass

    payments_logs = store.get_group("payments")
    assert len(payments_logs) == 2
    assert payments_logs[0].metadata["token"] == "********"
    assert "Configured https://prod.payments.internal:443/v1" in payments_logs[0].message

    req_logs = store.get_group("req-77")
    assert len(req_logs) == 1
    assert req_logs[0].message == "Charging card"
    assert req_logs[0].groups == ("payments", "req-77")
    assert req_logs[0].metadata == {"route": "/charge"}

    audit_logs = store.get_group("audit")
    assert len(audit_logs) == 1
    assert "audit-ok" in audit_logs[0].message

    assert "tok_live_secret" not in console_buf.getvalue()
    assert "tok_live_secret" not in str(payments_logs[0].metadata)


def test_import_directory_and_skip_manual_duplicate(tmp_path: Path) -> None:
    plugins_dir = tmp_path / "plugins"
    ext_pkg = plugins_dir / "ext_pkg"
    ext_pkg.mkdir(parents=True)
    (ext_pkg / "__init__.py").write_text(
        """
from airflake.plugins.base import Plugin
from airflake.plugins.manifest import Manifest

class ExtPkg(Plugin):
    def myManifest(self) -> Manifest:
        return Manifest("ext.pkg").version(0, 2, 0)
    def onInstall(self) -> None: pass
    def onStart(self) -> None: pass
    def onReady(self) -> None: pass
    def onExit(self) -> None: pass
""",
        encoding="utf-8",
    )

    # Import package directory directly (without `__init__.py` or `.py` suffix)
    pm = PluginManager(tmp_path)
    pm.import_plugin("./plugins/ext_pkg")
    assert pm.get_plugin("ext.pkg") is not None

    # Manually registered plugin whose ID collides with a discovered file is skipped cleanly
    class ManualDup(Plugin):
        def myManifest(self) -> Manifest:
            return Manifest("manual.dup").version(1, 0, 0)

        def onInstall(self) -> None:
            pass

        def onStart(self) -> None:
            pass

        def onReady(self) -> None:
            pass

        def onExit(self) -> None:
            pass

    (plugins_dir / "dup.py").write_text(
        """
from airflake.plugins.base import Plugin
from airflake.plugins.manifest import Manifest

class FileDup(Plugin):
    def myManifest(self) -> Manifest:
        return Manifest("manual.dup").version(1, 0, 0)
    def onInstall(self) -> None: pass
    def onStart(self) -> None: pass
    def onReady(self) -> None: pass
    def onExit(self) -> None: pass
""",
        encoding="utf-8",
    )

    pm2 = PluginManager(tmp_path)
    pm2.register(ManualDup)
    discovered = pm2.discover_plugins()
    assert [p.myManifest().getId() for p in discovered] == ["ext.pkg"]