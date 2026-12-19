from __future__ import annotations

import argparse
import os
import subprocess
import threading
from pathlib import Path
from typing import Sequence

from airflake.logging import AnsiSink, Logger, LogLevel
from airflake.plugins.manager import ConfigError, DependencyResolutionError, PluginManager

from ..project import CliError, find_project_config, find_project_python

IGNORED_DIRS: frozenset[str] = frozenset(
    {
        "__pycache__",
        ".venv",
        "venv",
        ".git",
        "logs",
        ".mypy_cache",
        ".pytest_cache",
    }
)

_WATCHED_SUFFIXES: frozenset[str] = frozenset({".py", ".toml"})

_DIRECT_BOOT_SNIPPET = (
    "import sys\n"
    "from pathlib import Path\n"
    "from airflake.logging import AnsiSink, Logger, LogLevel\n"
    "from airflake.plugins.manager import PluginManager\n"
    "toml_path = Path(sys.argv[1]).resolve()\n"
    "Logger.configure("
    "source='airflake', "
    "sinks=[AnsiSink()], "
    "min_level=LogLevel.INFO, "
    "project_root=str(toml_path.parent)"
    ")\n"
    "PluginManager.from_toml(toml_path).run()\n"
)


def is_watched_file(path: Path) -> bool:
    """Returns True for '.py', '.toml', and '.env' / '.env.*' files (excluding '.env.example')."""
    name = path.name
    if name == ".env.example":
        return False
    if name == ".env" or name.startswith(".env."):
        return True
    return path.suffix.lower() in _WATCHED_SUFFIXES


def snapshot_files(
    root: Path,
    *,
    extra_files: Sequence[Path] = (),
) -> dict[Path, tuple[int, int]]:
    """Captures '(st_mtime_ns, st_size)' for all watched files under 'root'."""
    snapshot: dict[Path, tuple[int, int]] = {}
    for dirpath, dirnames, filenames in os.walk(root, topdown=True):
        dirnames[:] = [d for d in dirnames if d not in IGNORED_DIRS]
        base = Path(dirpath)
        for filename in filenames:
            candidate = base / filename
            if not is_watched_file(candidate):
                continue
            try:
                st = candidate.stat()
            except OSError:
                continue
            snapshot[candidate.resolve()] = (st.st_mtime_ns, st.st_size)

    for extra in extra_files:
        resolved = extra.resolve()
        try:
            st = resolved.stat()
        except OSError:
            continue
        snapshot[resolved] = (st.st_mtime_ns, st.st_size)

    return snapshot


def diff_snapshots(
    previous: dict[Path, tuple[int, int]],
    current: dict[Path, tuple[int, int]],
) -> list[Path]:
    """Returns sorted list of paths that were added, modified, or removed."""
    return sorted(
        path
        for path in (previous.keys() | current.keys())
        if previous.get(path) != current.get(path)
    )


def _format_changed_paths(changed: Sequence[Path], root: Path) -> str:
    labels: list[str] = []
    resolved_root = root.resolve()
    for path in changed[:3]:
        try:
            labels.append(path.relative_to(resolved_root).as_posix())
        except ValueError:
            labels.append(path.as_posix())
    if len(changed) > 3:
        labels.append(f"(+{len(changed) - 3} more)")
    return ", ".join(labels)


def _stop_process(proc: subprocess.Popen[bytes], *, timeout: float = 5.0) -> None:
    if proc.poll() is not None:
        return
    try:
        proc.terminate()
    except OSError:
        return
    try:
        proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        try:
            proc.kill()
            proc.wait(timeout=timeout)
        except OSError:
            pass


def watch_and_run(
    cmd: Sequence[str],
    *,
    root: Path,
    logger: Logger,
    poll_interval: float = 0.5,
    extra_files: Sequence[Path] = (),
    stop_event: threading.Event | None = None,
) -> int:
    """
    Runs 'cmd' as a child process and restarts it cleanly whenever a watched file changes.
    """
    event = stop_event if stop_event is not None else threading.Event()
    debounce = min(0.15, poll_interval)
    last_snapshot = snapshot_files(root, extra_files=extra_files)
    proc: subprocess.Popen[bytes] | None = None
    exit_reported = False

    logger.info(f"Watching '{root}' for changes (.py, .toml, .env)... Press Ctrl+C to stop.")
    try:
        proc = subprocess.Popen(list(cmd), cwd=str(root))
        while not event.is_set():
            event.wait(poll_interval)
            if event.is_set():
                break

            if proc is not None and proc.poll() is not None and not exit_reported:
                logger.warn(
                    f"Process exited with code {proc.returncode}. Waiting for file changes..."
                )
                exit_reported = True

            current = snapshot_files(root, extra_files=extra_files)
            changed = diff_snapshots(last_snapshot, current)
            if not changed:
                continue

            # Brief debounce so atomic / multi-file saves trigger a single restart
            event.wait(debounce)
            if event.is_set():
                break
            current = snapshot_files(root, extra_files=extra_files)
            changed = diff_snapshots(last_snapshot, current)
            last_snapshot = current
            if not changed:
                continue

            logger.info(f"Change detected ({_format_changed_paths(changed, root)}) - restarting...")
            if proc is not None:
                _stop_process(proc)
            proc = subprocess.Popen(list(cmd), cwd=str(root))
            exit_reported = False
    except KeyboardInterrupt:
        logger.info("Stopping watcher...")
    finally:
        if proc is not None:
            _stop_process(proc)

    return 0


def register_parser(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    parser = subparsers.add_parser(
        "run",
        help="Run the Airflake application.",
    )
    parser.add_argument(
        "path",
        nargs="?",
        default=None,
        help="Project directory or path to airflake.toml (defaults to auto-detect).",
    )
    parser.add_argument(
        "--entry",
        default=None,
        help="Python entrypoint script to execute (relative to project root or absolute).",
    )
    parser.add_argument(
        "--no-entry",
        action="store_true",
        help="Ignore main.py and boot PluginManager directly from airflake.toml.",
    )
    parser.add_argument(
        "--watch",
        action="store_true",
        help="Watch .py, .toml, and .env files and automatically restart on changes.",
    )
    parser.add_argument(
        "--watch-interval",
        type=float,
        default=0.5,
        help="Polling interval in seconds for --watch mode (default: 0.5).",
    )
    parser.set_defaults(handler=handle_run)


def handle_run(args: argparse.Namespace) -> int:
    logger = Logger(source="cli", sinks=[AnsiSink()])
    if args.watch_interval <= 0:
        raise CliError("--watch-interval must be greater than 0.")

    root, toml_path = find_project_config(args.path)

    entry_path: Path | None = None
    if args.entry:
        candidate = Path(args.entry)
        entry_path = candidate.resolve() if candidate.is_absolute() else (root / candidate).resolve()
        if not entry_path.is_file():
            raise CliError(f"Entrypoint file not found: '{entry_path}'")
    elif not args.no_entry:
        default_entry = root / "main.py"
        if default_entry.is_file():
            entry_path = default_entry

    python_exe = find_project_python(root)

    if args.watch:
        if entry_path is not None:
            cmd = [python_exe, str(entry_path)]
            extra_files: tuple[Path, ...] = (
                () if entry_path.resolve().is_relative_to(root.resolve()) else (entry_path,)
            )
        else:
            cmd = [python_exe, "-c", _DIRECT_BOOT_SNIPPET, str(toml_path)]
            extra_files = ()
        return watch_and_run(
            cmd,
            root=root,
            logger=logger,
            poll_interval=args.watch_interval,
            extra_files=extra_files,
        )

    if entry_path is not None:
        logger.info(f"Running {entry_path.name} using {python_exe}")
        try:
            completed = subprocess.run([python_exe, str(entry_path)], cwd=str(root), check=False)
            return int(completed.returncode)
        except KeyboardInterrupt:
            return 0

    Logger.configure(
        source="airflake",
        sinks=[AnsiSink()],
        min_level=LogLevel.INFO,
        project_root=str(root),
    )
    try:
        pm = PluginManager.from_toml(toml_path)
        logger.info(f"Starting '{pm.settings.project.name}' from {toml_path.name}")
        pm.run()
    except (ConfigError, DependencyResolutionError, FileNotFoundError, ImportError, TypeError) as exc:
        raise CliError(f"Failed to run project: {exc}") from exc

    return 0