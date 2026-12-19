from __future__ import annotations

import asyncio
import hashlib
import importlib
import importlib.util
import inspect
import os
import signal
import sys
from collections import deque
from pathlib import Path
from types import ModuleType
from typing import Any, Callable

from airflake.logging import Logger
from airflake.secrets import SecretsManager, create_local_secrets

from ..base import CycleState, Plugin
from ..manifest import Dependency, Manifest
from .settings import AirflakeSettings, ConfigError, ProjectPaths


class DependencyResolutionError(Exception):
    """Raised when plugin manifests, versions, or dependency graphs are invalid."""


async def _invoke_hook(hook: Callable[[], Any]) -> None:
    """Supports both synchronous and async plugin lifecycle hooks."""
    result = hook()
    if inspect.isawaitable(result):
        await result


def _split_plugin_spec(target: str) -> tuple[str, str]:
    """Splits `module_or_path[:ClassName]` while preserving Windows drive prefixes (e.g. `C:`)."""
    search_from = 2 if (len(target) >= 2 and target[1] == ":" and target[0].isalpha()) else 0
    colon_idx = target.find(":", search_from)
    if colon_idx == -1:
        return target, ""
    return target[:colon_idx], target[colon_idx + 1 :]


def _compare_versions(
    actual: tuple[int, int, int],
    comparison: str,
    required: tuple[int, int, int],
) -> bool:
    if comparison == Dependency.Ver.BELOW:
        return actual < required
    if comparison == Dependency.Ver.AT_MOST:
        return actual <= required
    if comparison == Dependency.Ver.EQUALS:
        return actual == required
    if comparison == Dependency.Ver.AT_LEAST:
        return actual >= required
    if comparison == Dependency.Ver.ABOVE:
        return actual > required
    raise ValueError(f"Unsupported version comparison: {comparison!r}")


class PluginManager:
    def __init__(
        self,
        rootDir: str | os.PathLike[str],
        settings: AirflakeSettings | None = None,
        *,
        secrets: SecretsManager | None = None,
        logger: Logger | None = None,
    ) -> None:
        """
        :param rootDir: Path to the project's root directory.
        :param settings: Optional parsed AirflakeSettings (defaults to empty settings).
        :param secrets: Optional SecretsManager (defaults to local `.env` + `os.environ` chain).
        :param logger: Optional root Logger (defaults to `Logger.default()`).
        """
        self.paths: ProjectPaths = ProjectPaths.from_dir(rootDir)
        self.activeDirectory: str = str(self.paths.root)
        self.settings: AirflakeSettings = settings or AirflakeSettings()

        self.secrets: SecretsManager = (
            secrets
            if secrets is not None
            else create_local_secrets(
                self.paths.root,
                environment=self.settings.project.environment,
            )
        )
        self.logger: Logger = logger if logger is not None else Logger.default()

        self.plugins: list[Plugin] = []
        self._by_id: dict[str, Plugin] = {}
        self._manifests: dict[str, Manifest] = {}
        self._boot_order: list[Plugin] = []
        self._loaded_files: set[Path] = set()
        self._shared_services: dict[str, Any] = {}

        self.provide_service("secrets", self.secrets)
        self.provide_service("logger", self.logger)

        self.__state: int = CycleState.INACTIVE.value
        self._stop_event: asyncio.Event | None = None

    @classmethod
    def from_toml(
        cls,
        target: str | os.PathLike[str] = ".",
        *,
        secrets: SecretsManager | None = None,
        logger: Logger | None = None,
        auto_discover: bool | None = None,
    ) -> PluginManager:
        """
        Creates a PluginManager anchored to a project directory or an explicit `airflake.toml`.
        Resolves `${VAR:-default}` TOML placeholders via `SecretsManager`, imports external
        plugins from `[plugins].external`, and optionally auto-discovers `plugins/`.
        """
        target_path = Path(target).resolve()
        if target_path.is_dir():
            root_dir = target_path
            toml_path = root_dir / "airflake.toml"
        else:
            toml_path = target_path
            root_dir = toml_path.parent

        if secrets is None:
            initial_settings = AirflakeSettings.from_toml(toml_path)
            bootstrap_secrets = create_local_secrets(root_dir)
            resolved_env = str(bootstrap_secrets.interpolate(initial_settings.project.environment))
            resolved_secrets = create_local_secrets(root_dir, environment=resolved_env)
        else:
            resolved_secrets = secrets

        settings = AirflakeSettings.from_toml(toml_path, secrets=resolved_secrets)
        manager = cls(
            rootDir=root_dir,
            settings=settings,
            secrets=resolved_secrets,
            logger=logger,
        )

        for plugin_spec in settings.plugins.external:
            manager.import_plugin(plugin_spec)

        should_discover = (
            settings.plugins.auto_discover if auto_discover is None else auto_discover
        )
        if should_discover:
            manager.discover_plugins()

        return manager

    @property
    def state(self) -> int:
        return self.__state

    def path(self, *parts: str) -> str:
        """Returns a path relative to the project's root directory."""
        return self.paths.join_str(*parts)

    def provide_service(self, name: str, service: Any) -> None:
        """Exposes a shared runtime object (e.g. HTTP router or DB pool) to other plugins."""
        self._shared_services[name] = service

    def get_service(self, name: str) -> Any:
        return self._shared_services.get(name)

    def get_plugin(self, plugin_id: str) -> Plugin | None:
        return self._by_id.get(plugin_id)

    def get_manifest(self, plugin_id: str) -> Manifest | None:
        return self._manifests.get(plugin_id)

    # INTERNAL PLUGIN LOGIC --------
    def _load_module_from_file(self, file_path: Path, *, prefix: str) -> ModuleType:
        resolved = file_path.resolve()
        digest = hashlib.sha1(str(resolved).encode("utf-8")).hexdigest()[:12]
        mod_name = f"_airflake_{prefix}_{resolved.stem}_{digest}"
        spec = importlib.util.spec_from_file_location(mod_name, resolved)
        if spec is None or spec.loader is None:
            raise ImportError(f"Could not load module spec from {resolved}")
        module = importlib.util.module_from_spec(spec)
        sys.modules[mod_name] = module
        try:
            spec.loader.exec_module(module)
        except Exception:
            sys.modules.pop(mod_name, None)
            raise
        return module

    def _register_class(
        self,
        pl: type[Plugin],
        *,
        skip_duplicate: bool = False,
    ) -> Plugin | None:
        if not (isinstance(pl, type) and issubclass(pl, Plugin)) or pl is Plugin:
            raise TypeError(f"Expected a concrete Plugin subclass, got {pl!r}")

        instance: Plugin = pl(self)
        manifest = instance.myManifest()
        if not isinstance(manifest, Manifest) or not manifest.isValid():
            raise DependencyResolutionError(
                f"Plugin '{pl.__name__}' returned an invalid or unversioned Manifest."
            )

        plugin_id = manifest.getId()
        if plugin_id in self._by_id:
            if skip_duplicate:
                self.logger.debug(f"Skipping duplicate plugin ID '{plugin_id}' during discovery.")
                return None
            raise DependencyResolutionError(f"Duplicate plugin ID registered: '{plugin_id}'")

        instance.logger = self.logger.group(plugin_id, source=plugin_id)

        self.plugins.append(instance)
        self._by_id[plugin_id] = instance
        self._manifests[plugin_id] = manifest
        self.logger.debug(f"Registered plugin '{plugin_id}' v{manifest.getVersionString()}")

        if self.__state == CycleState.ACTIVE.value:
            self._schedule_hot_start(instance)

        return instance

    def register(self, pl: type[Plugin]) -> Plugin:
        """
        Register a plugin class into the PluginManager system.

        :param pl: Plugin subclass (not an instance)
        """
        instance = self._register_class(pl, skip_duplicate=False)
        assert instance is not None
        return instance

    def import_plugin(self, target: str) -> Plugin:
        """
        Dynamically imports and registers an external plugin.

        Supported formats:
        - `"package.module:PluginClass"`
        - `"package.module"` (auto-discovers the single concrete `Plugin` subclass in the module)
        - `"./relative/path/to/plugin.py[:PluginClass]"`
        - `"./relative/path/to/plugin_dir[:PluginClass]"` (expects `__init__.py`)
        """
        self._ensure_root_on_sys_path()

        module_part, class_name = _split_plugin_spec(target)
        loaded_file: Path | None = None

        if module_part.endswith(".py") or "/" in module_part or "\\" in module_part:
            file_path = self.paths.resolve(module_part)
            if file_path.is_dir():
                file_path = file_path / "__init__.py"
            if not file_path.is_file():
                raise FileNotFoundError(f"External plugin file not found: {file_path}")
            loaded_file = file_path.resolve()
            module = self._load_module_from_file(loaded_file, prefix="ext")
        else:
            module = importlib.import_module(module_part)

        if class_name:
            plugin_cls = getattr(module, class_name, None)
            if plugin_cls is None:
                raise ImportError(f"Plugin class '{class_name}' not found in '{module_part}'")
            instance = self.register(plugin_cls)
            if loaded_file is not None:
                self._loaded_files.add(loaded_file)
            return instance

        candidates = [
            obj
            for obj in vars(module).values()
            if isinstance(obj, type)
            and issubclass(obj, Plugin)
            and obj is not Plugin
            and not inspect.isabstract(obj)
            and obj.__module__ == module.__name__
        ]
        if len(candidates) != 1:
            raise ImportError(
                f"Expected exactly 1 concrete Plugin subclass in '{module_part}', found {len(candidates)}. "
                "Specify ':ClassName' explicitly."
            )
        instance = self.register(candidates[0])
        if loaded_file is not None:
            self._loaded_files.add(loaded_file)
        return instance

    def discover_plugins(self, directory: str = "plugins") -> list[Plugin]:
        """
        Automatically scans `directory` (relative to project root) for `.py` files
        and packages (`__init__.py`), registering every new concrete `Plugin` subclass found.
        Skips entries starting with `.` or `_`, abstract subclasses, helper modules,
        and already-loaded plugin files or IDs.
        """
        plugins_dir = self.paths.resolve(directory)
        if not plugins_dir.is_dir():
            return []

        self._ensure_root_on_sys_path()
        registered: list[Plugin] = []

        for entry in sorted(plugins_dir.iterdir(), key=lambda p: p.name):
            if entry.name.startswith((".", "_")):
                continue

            if entry.is_file() and entry.suffix == ".py":
                target_file = entry.resolve()
            elif entry.is_dir() and (entry / "__init__.py").is_file():
                target_file = (entry / "__init__.py").resolve()
            else:
                continue

            if target_file in self._loaded_files:
                continue

            module = self._load_module_from_file(target_file, prefix="disc")
            self._loaded_files.add(target_file)

            for obj in vars(module).values():
                if (
                    isinstance(obj, type)
                    and issubclass(obj, Plugin)
                    and obj is not Plugin
                    and not inspect.isabstract(obj)
                    and obj.__module__ == module.__name__
                ):
                    instance = self._register_class(obj, skip_duplicate=True)
                    if instance is not None:
                        registered.append(instance)

        return registered

    def resolve(self) -> list[Plugin]:
        """
        Validates dependency versions and computes deterministic startup order
        using Kahn's topological sort algorithm (honoring `Dependency.startAfter`).
        """
        in_degree: dict[str, int] = {pid: 0 for pid in self._by_id}
        edges: dict[str, list[str]] = {pid: [] for pid in self._by_id}

        for pid, manifest in self._manifests.items():
            for dep in manifest.getDependencies():
                target_id = dep.pluginId
                if target_id == pid:
                    raise DependencyResolutionError(f"Plugin '{pid}' cannot depend on itself.")
                if target_id not in self._by_id:
                    raise DependencyResolutionError(
                        f"Plugin '{pid}' requires '{target_id}', which is not registered."
                    )

                target_manifest = self._manifests[target_id]
                target_ver = target_manifest.getVersion()
                assert target_ver is not None  # guaranteed by Manifest.isValid()

                if not _compare_versions(target_ver, dep.comparison, dep.pluginVersion):
                    req_ver = ".".join(map(str, dep.pluginVersion))
                    raise DependencyResolutionError(
                        f"Plugin '{pid}' requires '{target_id} {dep.comparison} {req_ver}', "
                        f"but '{target_manifest.getVersionString()}' is registered."
                    )

                # startAfter=False -> Dependency boots BEFORE Plugin (target_id -> pid)
                # startAfter=True  -> Plugin boots BEFORE Dependency (pid -> target_id)
                first_id, second_id = (pid, target_id) if dep.startAfter else (target_id, pid)
                edges[first_id].append(second_id)
                in_degree[second_id] += 1

        queue: deque[str] = deque(pid for pid, deg in in_degree.items() if deg == 0)
        ordered: list[Plugin] = []

        while queue:
            current_id = queue.popleft()
            ordered.append(self._by_id[current_id])
            for next_id in edges[current_id]:
                in_degree[next_id] -= 1
                if in_degree[next_id] == 0:
                    queue.append(next_id)

        if len(ordered) != len(self._by_id):
            cycle_nodes = [pid for pid, deg in in_degree.items() if deg > 0]
            raise DependencyResolutionError(
                f"Circular dependency detected among plugins: {', '.join(cycle_nodes)}"
            )

        return ordered

    def _schedule_hot_start(self, pl: Plugin) -> None:
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError as exc:
            raise RuntimeError(
                "Cannot hot-start a plugin when manager is ACTIVE without a running event loop."
            ) from exc
        loop.create_task(self._start_plugin(pl))

    async def _start_plugin(self, pl: Plugin) -> None:
        if pl.state != CycleState.INACTIVE.value:
            raise RuntimeError(
                f"Unable to start plugin '{pl.myManifest().getId()}' as it is already busy."
            )
        pl.state = CycleState.STARTING.value
        await _invoke_hook(pl.onStart)
        await _invoke_hook(pl.onReady)
        pl.state = CycleState.ACTIVE.value

    async def _stop_plugin(self, pl: Plugin) -> None:
        if pl.state in (CycleState.ACTIVE.value, CycleState.STARTING.value):
            pl.state = CycleState.STOPPING.value
            try:
                await _invoke_hook(pl.onExit)
            finally:
                pl.state = CycleState.INACTIVE.value

    def _ensure_root_on_sys_path(self) -> None:
        root_str = str(self.paths.root)
        if root_str not in sys.path:
            sys.path.insert(0, root_str)

    # PUBLIC PLUGIN API -----------
    async def install(self) -> None:
        """Creates declared plugin source directories and executes `onInstall()` in boot order."""
        ordered = self.resolve()
        for pl in ordered:
            src_dir = pl.myManifest().getSourceDir()
            if src_dir is not None:
                self.paths.resolve(src_dir).mkdir(parents=True, exist_ok=True)
            await _invoke_hook(pl.onInstall)

    async def start(self) -> None:
        """
        Asynchronously resolves dependencies and boots all registered plugins
        (`onStart` -> `onReady` in topological order).
        """
        if self.__state != CycleState.INACTIVE.value:
            raise RuntimeError("Unable to start application as it is already busy.")

        self._ensure_root_on_sys_path()
        self.__state = CycleState.STARTING.value
        started: list[Plugin] = []

        try:
            self._boot_order = self.resolve()

            for pl in self._boot_order:
                pl.state = CycleState.STARTING.value
                started.append(pl)
                await _invoke_hook(pl.onStart)

            for pl in self._boot_order:
                await _invoke_hook(pl.onReady)
                pl.state = CycleState.ACTIVE.value

            self.__state = CycleState.ACTIVE.value
        except Exception:
            self.__state = CycleState.STOPPING.value
            for pl in reversed(started):
                try:
                    await _invoke_hook(pl.onExit)
                finally:
                    pl.state = CycleState.INACTIVE.value
            self.__state = CycleState.INACTIVE.value
            raise

    async def stop(self) -> None:
        """Gracefully stops all active plugins in reverse boot order (`onExit`)."""
        if self.__state == CycleState.INACTIVE.value:
            return

        self.__state = CycleState.STOPPING.value
        try:
            for pl in reversed(self._boot_order):
                await self._stop_plugin(pl)
        finally:
            self.__state = CycleState.INACTIVE.value

    async def restart_plugin(self, plugin_id: str) -> None:
        """Stops and restarts a single plugin without shutting down the rest of the application."""
        pl = self._by_id.get(plugin_id)
        if pl is None:
            raise KeyError(f"Unknown plugin ID: '{plugin_id}'")
        await self._stop_plugin(pl)
        await self._start_plugin(pl)

    def shutdown(self) -> None:
        """Signals a blocking `run()` loop to begin graceful shutdown."""
        if self._stop_event is not None:
            self._stop_event.set()

    async def _run_forever(self) -> None:
        stop_event = asyncio.Event()
        self._stop_event = stop_event
        loop = asyncio.get_running_loop()

        for sig in (signal.SIGINT, signal.SIGTERM):
            try:
                loop.add_signal_handler(sig, stop_event.set)
            except NotImplementedError:
                signal.signal(sig, lambda *_: stop_event.set())

        await self.start()
        try:
            await stop_event.wait()
        finally:
            await self.stop()
            self._stop_event = None

    def run(self) -> None:
        """
        Programmatic blocking entrypoint for starting the AirFlake application.
        Manages the asyncio event loop and handles SIGINT/SIGTERM graceful shutdown.
        """
        if self.__state != CycleState.INACTIVE.value:
            raise RuntimeError("Unable to start application as it is already busy.")

        try:
            asyncio.run(self._run_forever())
        except KeyboardInterrupt:
            pass

    async def __aenter__(self) -> PluginManager:
        await self.start()
        return self

    async def __aexit__(self, *_: Any) -> None:
        await self.stop()


__all__ = [
    "AirflakeSettings",
    "ConfigError",
    "DependencyResolutionError",
    "PluginManager",
    "ProjectPaths",
]