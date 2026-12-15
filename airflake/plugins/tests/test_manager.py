from __future__ import annotations

from pathlib import Path

import pytest

from airflake.plugins.base import CycleState, Plugin
from airflake.plugins.manager import DependencyResolutionError, PluginManager
from airflake.plugins.manifest import Dependency, Manifest


def _make_plugin(
    plugin_id: str,
    version: tuple[int, int, int],
    events: list[str],
    deps: list[Dependency] | None = None,
    source_dir: str | None = None,
) -> type[Plugin]:
    class _TestPlugin(Plugin):
        def myManifest(self) -> Manifest:
            m = Manifest(plugin_id).version(*version).sourceDir(source_dir)
            if deps:
                m.dependencies(*deps)
            return m

        def onInstall(self) -> None:
            events.append(f"{plugin_id}:install")

        def onStart(self) -> None:
            events.append(f"{plugin_id}:start")

        def onReady(self) -> None:
            events.append(f"{plugin_id}:ready")

        def onExit(self) -> None:
            events.append(f"{plugin_id}:exit")

    _TestPlugin.__name__ = f"Plugin_{plugin_id}"
    return _TestPlugin


@pytest.mark.asyncio
async def test_boot_order_and_after_dependency(tmp_path: Path) -> None:
    events: list[str] = []
    pm = PluginManager(tmp_path)

    # `auth` requires `http >= 0.1.0` (http boots before auth)
    # `hook` uses `Dependency("http").after(True)` (hook boots before http)
    HttpPlugin = _make_plugin("http", (0, 2, 0), events)
    AuthPlugin = _make_plugin(
        "auth",
        (1, 0, 0),
        events,
        deps=[Dependency("http")(Dependency.Ver.AT_LEAST, 0, 1, 0)],
    )
    HookPlugin = _make_plugin(
        "hook",
        (0, 1, 0),
        events,
        deps=[Dependency("http").after(True)],
    )

    pm.register(AuthPlugin)
    pm.register(HttpPlugin)
    pm.register(HookPlugin)

    async with pm:
        assert pm.state == CycleState.ACTIVE.value
        assert events == [
            "hook:start",
            "http:start",
            "auth:start",
            "hook:ready",
            "http:ready",
            "auth:ready",
        ]

    assert pm.state == CycleState.INACTIVE.value
    assert events[-3:] == ["auth:exit", "http:exit", "hook:exit"]


def test_version_mismatch_and_cycle_detection(tmp_path: Path) -> None:
    pm = PluginManager(tmp_path)
    pm.register(_make_plugin("http", (0, 1, 0), []))
    pm.register(
        _make_plugin(
            "auth",
            (1, 0, 0),
            [],
            deps=[Dependency("http")(Dependency.Ver.AT_LEAST, 1, 0, 0)],
        )
    )

    with pytest.raises(DependencyResolutionError, match="requires 'http >= 1.0.0'"):
        pm.resolve()

    pm_cycle = PluginManager(tmp_path)
    pm_cycle.register(_make_plugin("plug.a", (1, 0, 0), [], deps=[Dependency("plug.b")]))
    pm_cycle.register(_make_plugin("plug.b", (1, 0, 0), [], deps=[Dependency("plug.a")]))

    with pytest.raises(DependencyResolutionError, match="Circular dependency"):
        pm_cycle.resolve()


@pytest.mark.asyncio
async def test_install_and_external_file_import(tmp_path: Path) -> None:
    ext_file = tmp_path / "custom_ext.py"
    ext_file.write_text(
        """
from airflake.plugins.base import Plugin
from airflake.plugins.manifest import Manifest

class CustomExt(Plugin):
    def myManifest(self) -> Manifest:
        return Manifest("custom.ext").version(0, 1, 0).sourceDir("routes")
    def onInstall(self) -> None: pass
    def onStart(self) -> None: pass
    def onReady(self) -> None: pass
    def onExit(self) -> None: pass
""",
        encoding="utf-8",
    )

    pm = PluginManager(tmp_path)
    pm.import_plugin("./custom_ext.py")
    await pm.install()

    assert (tmp_path / "routes").is_dir()
    assert pm.get_plugin("custom.ext") is not None