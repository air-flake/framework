from __future__ import annotations

import tomllib
from pathlib import Path

import pytest

from flake_cli.cli import main
from flake_cli.project import add_external_plugin_to_toml


def test_create_scaffolds_project(tmp_path: Path) -> None:
    rc = main(["create", "demo-app", "--path", str(tmp_path)])
    assert rc == 0

    project_dir = tmp_path / "demo-app"
    assert (project_dir / "airflake.toml").is_file()
    assert (project_dir / ".env.example").is_file()
    assert (project_dir / ".gitignore").is_file()
    assert (project_dir / "main.py").is_file()
    assert (project_dir / "plugins").is_dir()

    cfg = tomllib.loads((project_dir / "airflake.toml").read_text(encoding="utf-8"))
    assert cfg["project"]["name"] == "demo-app"
    assert cfg["plugins"]["external"] == []

    # Second run without --force fails cleanly
    assert main(["create", "demo-app", "--path", str(tmp_path)]) == 1


def test_plugin_install_and_setup_lifecycle(tmp_path: Path) -> None:
    assert main(["create", "svc", "--path", str(tmp_path)]) == 0
    project_dir = tmp_path / "svc"

    plugin_file = project_dir / "plugins" / "hello.py"
    plugin_file.write_text(
        """
from pathlib import Path
from airflake.plugins.base import Plugin
from airflake.plugins.manifest import Manifest

class HelloPlugin(Plugin):
    def myManifest(self) -> Manifest:
        return Manifest("hello").version(0, 1, 0).sourceDir("routes")
    def onInstall(self) -> None:
        Path(self.plugman.path("installed.flag")).write_text("ok", encoding="utf-8")
    def onStart(self) -> None: pass
    def onReady(self) -> None: pass
    def onExit(self) -> None: pass
""",
        encoding="utf-8",
    )

    assert main(["plugin", "install", str(plugin_file), "--path", str(project_dir)]) == 0
    cfg = tomllib.loads((project_dir / "airflake.toml").read_text(encoding="utf-8"))
    assert cfg["plugins"]["external"] == ["./plugins/hello.py"]

    # Idempotent re-install
    assert main(["plugin", "install", str(plugin_file), "--path", str(project_dir)]) == 0
    cfg_after = tomllib.loads((project_dir / "airflake.toml").read_text(encoding="utf-8"))
    assert cfg_after["plugins"]["external"] == ["./plugins/hello.py"]

    assert main(["plugin", "list", "--path", str(project_dir)]) == 0
    assert main(["setup", str(project_dir), "--copy-env"]) == 0
    assert (project_dir / ".env").is_file()
    assert (project_dir / "routes").is_dir()
    assert (project_dir / "installed.flag").read_text(encoding="utf-8") == "ok"


def test_run_executes_custom_entry(tmp_path: Path) -> None:
    assert main(["create", "runner", "--path", str(tmp_path)]) == 0
    project_dir = tmp_path / "runner"

    entry = project_dir / "smoke.py"
    entry.write_text(
        """
from pathlib import Path
Path("ran.flag").write_text("yes", encoding="utf-8")
""",
        encoding="utf-8",
    )

    rc = main(["run", str(project_dir), "--entry", "smoke.py"])
    assert rc == 0
    assert (project_dir / "ran.flag").read_text(encoding="utf-8") == "yes"


def test_store_repo_and_deploy_stubs(tmp_path: Path) -> None:
    assert main(["create", "stubs", "--path", str(tmp_path)]) == 0
    project_dir = tmp_path / "stubs"

    # Bare plugin name -> official store stub
    assert main(["plugin", "install", "auth", "--path", str(project_dir)]) == 2
    # 3rd-party repo -> repo stub
    assert main(["plugin", "install", "https://github.com/example/plugin.git", "--path", str(project_dir)]) == 2
    # Cloud deploy -> deploy stub
    assert main(["deploy", str(project_dir)]) == 2


def test_add_external_plugin_to_toml_edge_cases(tmp_path: Path) -> None:
    toml_path = tmp_path / "airflake.toml"
    toml_path.write_text(
        '[project]\nname = "edge"\n\n[plugins]\nexternal = [\n    "pkg.a:A", # ] comment\n]\n',
        encoding="utf-8",
    )

    assert add_external_plugin_to_toml(toml_path, "pkg.b:B") is True
    assert add_external_plugin_to_toml(toml_path, "pkg.b:B") is False

    parsed = tomllib.loads(toml_path.read_text(encoding="utf-8"))
    assert parsed["plugins"]["external"] == ["pkg.a:A", "pkg.b:B"]