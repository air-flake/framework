from __future__ import annotations

import sys
import threading
import time
import tomllib
from pathlib import Path

import pytest

from airflake.logging import AnsiSink, Logger
from flake_cli.cli import main
from flake_cli.commands.run import (
    diff_snapshots,
    is_watched_file,
    snapshot_files,
    watch_and_run,
)


def test_plugin_new_single_package_and_auto_discover(tmp_path: Path) -> None:
    assert main(["create", "dx-app", "--path", str(tmp_path)]) == 0
    project_dir = tmp_path / "dx-app"

    # Single-file plugin registers automatically when auto_discover=False
    rc = main(
        [
            "plugin",
            "new",
            "billing.v2",
            "--path",
            str(project_dir),
            "--author",
            "FluffyCZ",
            "--source-dir",
            "billing_src",
        ]
    )
    assert rc == 0
    plugin_file = project_dir / "plugins" / "billing_v2.py"
    assert plugin_file.is_file()

    cfg = tomllib.loads((project_dir / "airflake.toml").read_text(encoding="utf-8"))
    assert cfg["plugins"]["external"] == ["./plugins/billing_v2.py"]

    # Package plugin with --package
    assert main(["plugin", "new", "audit", "--package", "--path", str(project_dir)]) == 0
    assert (project_dir / "plugins" / "audit" / "__init__.py").is_file()

    # Duplicate without --force fails
    assert main(["plugin", "new", "audit", "--package", "--path", str(project_dir)]) == 1
    # Invalid plugin IDs fail
    assert main(["plugin", "new", "Bad_ID", "--path", str(project_dir)]) == 1
    assert main(["plugin", "new", "ab", "--path", str(project_dir)]) == 1
    assert main(["plugin", "new", "a..b", "--path", str(project_dir)]) == 1

    # Generated plugins immediately pass list & check
    assert main(["plugin", "list", "--path", str(project_dir)]) == 0
    assert main(["check", str(project_dir)]) == 0

    # With auto_discover=true, `plugin new` does not duplicate into external
    toml_path = project_dir / "airflake.toml"
    toml_path.write_text(
        toml_path.read_text(encoding="utf-8").replace(
            "[plugins]\n", "[plugins]\nauto_discover = true\n"
        ),
        encoding="utf-8",
    )
    assert main(["plugin", "new", "metrics", "--path", str(project_dir)]) == 0
    assert (project_dir / "plugins" / "metrics.py").is_file()
    cfg_after = tomllib.loads(toml_path.read_text(encoding="utf-8"))
    assert "./plugins/metrics.py" not in cfg_after["plugins"]["external"]


def test_check_reports_all_missing_secrets_without_leaking_values(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["create", "sec-app", "--path", str(tmp_path)]) == 0
    project_dir = tmp_path / "sec-app"

    (project_dir / ".env").write_text("KNOWN_SECRET=super_hidden_value\n", encoding="utf-8")
    (project_dir / "airflake.toml").write_text(
        """
[project]
name = "sec-app"
environment = "development"

[plugins]
external = []

[db]
known = "${KNOWN_SECRET}"
url = "${DB_URL}"
jwt = "${JWT_SECRET}"
port = "${DB_PORT:-5432}"
""",
        encoding="utf-8",
    )

    rc = main(["doctor", str(project_dir)])
    out = capsys.readouterr().out
    assert rc == 1
    assert "DB_URL" in out
    assert "JWT_SECRET" in out
    assert "super_hidden_value" not in out


def test_check_detects_dependency_cycle_and_bad_dotenv(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["create", "cyc-app", "--path", str(tmp_path)]) == 0
    project_dir = tmp_path / "cyc-app"

    (project_dir / "plugins" / "a.py").write_text(
        """
from airflake.plugins.base import Plugin
from airflake.plugins.manifest import Dependency, Manifest

class PlugA(Plugin):
    def myManifest(self) -> Manifest:
        return Manifest("plug.a").version(1, 0, 0).dependencies(Dependency("plug.b"))
    def onInstall(self) -> None: pass
    def onStart(self) -> None: pass
    def onReady(self) -> None: pass
    def onExit(self) -> None: pass
""",
        encoding="utf-8",
    )
    (project_dir / "plugins" / "b.py").write_text(
        """
from airflake.plugins.base import Plugin
from airflake.plugins.manifest import Dependency, Manifest

class PlugB(Plugin):
    def myManifest(self) -> Manifest:
        return Manifest("plug.b").version(1, 0, 0).dependencies(Dependency("plug.a"))
    def onInstall(self) -> None: pass
    def onStart(self) -> None: pass
    def onReady(self) -> None: pass
    def onExit(self) -> None: pass
""",
        encoding="utf-8",
    )
    (project_dir / ".env").write_text('BROKEN="unterminated\n', encoding="utf-8")
    (project_dir / "airflake.toml").write_text(
        """
[project]
name = "cyc-app"

[plugins]
auto_discover = true
external = []
""",
        encoding="utf-8",
    )

    rc = main(["check", str(project_dir)])
    out = capsys.readouterr().out
    assert rc == 1
    assert "Env Files" in out
    assert "FAIL" in out
    assert "Circular dependency" in out


def test_watch_helpers_ignore_noise_dirs(tmp_path: Path) -> None:
    assert is_watched_file(tmp_path / "app.py") is True
    assert is_watched_file(tmp_path / "airflake.toml") is True
    assert is_watched_file(tmp_path / ".env") is True
    assert is_watched_file(tmp_path / ".env.production") is True
    assert is_watched_file(tmp_path / ".env.example") is False
    assert is_watched_file(tmp_path / "app.jsonl") is False

    (tmp_path / "main.py").write_text("print(1)\n", encoding="utf-8")
    for ignored in ("__pycache__", ".venv", ".git", "logs"):
        d = tmp_path / ignored
        d.mkdir()
        (d / "noise.py").write_text("x = 1\n", encoding="utf-8")

    snap1 = snapshot_files(tmp_path)
    assert list(snap1.keys()) == [(tmp_path / "main.py").resolve()]

    (tmp_path / "main.py").write_text("print(222)\n", encoding="utf-8")
    (tmp_path / ".env").write_text("FOO=bar\n", encoding="utf-8")
    snap2 = snapshot_files(tmp_path)
    changed = diff_snapshots(snap1, snap2)
    assert changed == sorted([(tmp_path / "main.py").resolve(), (tmp_path / ".env").resolve()])


def test_watch_and_run_restarts_on_file_change(tmp_path: Path) -> None:
    marker = tmp_path / "starts.log"
    script = tmp_path / "app.py"
    script.write_text(
        f"""
import time
from pathlib import Path
with Path({str(marker)!r}).open("a", encoding="utf-8") as fh:
    fh.write("start\\n")
time.sleep(30)
""",
        encoding="utf-8",
    )

    stop_event = threading.Event()
    logger = Logger(source="cli", sinks=[AnsiSink()])
    worker = threading.Thread(
        target=watch_and_run,
        kwargs={
            "cmd": [sys.executable, str(script)],
            "root": tmp_path,
            "logger": logger,
            "poll_interval": 0.1,
            "stop_event": stop_event,
        },
        daemon=True,
    )
    worker.start()

    try:
        deadline = time.monotonic() + 5.0
        while not marker.exists() and time.monotonic() < deadline:
            time.sleep(0.05)
        assert marker.exists()

        # Trigger restart by modifying the watched `.py` file
        (tmp_path / "extra.py").write_text("VALUE = 1\n", encoding="utf-8")

        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline:
            lines = marker.read_text(encoding="utf-8").splitlines()
            if len(lines) >= 2:
                break
            time.sleep(0.05)

        assert len(marker.read_text(encoding="utf-8").splitlines()) >= 2
    finally:
        stop_event.set()
        worker.join(timeout=5.0)