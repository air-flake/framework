from __future__ import annotations

import json
import os
import sys
import threading
from collections import deque
from pathlib import Path
from typing import Any, TextIO

from .base import LogLevel, LogRecord, LogSink
from .utils import format_stacktrace, strip_ansi

_LEVEL_STYLES: dict[LogLevel, tuple[str, str]] = {
    LogLevel.TRACE: ("TRACE", "\x1b[2;37m"),
    LogLevel.DEBUG: ("DEBUG", "\x1b[36m"),
    LogLevel.INFO: ("INFO ", "\x1b[1;32m"),
    LogLevel.WARN: ("WARN ", "\x1b[1;33m"),
    LogLevel.ERROR: ("ERROR", "\x1b[1;31m"),
    LogLevel.FATAL: ("FATAL", "\x1b[1;41;97m"),    
}

def _supports_ansi(stream: TextIO) -> bool:
    if os.environ.get("NO_COLOR"):
        return False
    isatty = getattr(stream, "isatty", None)
    return bool(isatty and isatty())


class AnsiSink(LogSink):
    """
    Human-readable ANSI console/CLI sink.
    Displays '[source]' (e.g. plugin group name) while keeping nested trace IDs
    and structured metadata hidden unless explicitly enabled.
    """

    def __init__(
        self,
        stream: TextIO | None = None,
        *,
        use_colors: bool | None = None,
        show_trace_id: bool = False,
        show_metadata: bool = False,
    ) -> None:
        self.stream: TextIO = stream if stream is not None else sys.stdout
        self.use_colors: bool = (
            _supports_ansi(self.stream) if use_colors is None else use_colors
        )
        self.show_trace_id: bool = show_trace_id
        self.show_metadata: bool = show_metadata
        self._lock = threading.Lock()

    def format_record(self, record: LogRecord) -> str:
        ts = record.timestamp.astimezone().strftime("%H:%M:%S.%f")[:-3]
        label, color = _LEVEL_STYLES.get(record.level, (record.level.name.ljust(5), ""))
        msg = record.message if self.use_colors else strip_ansi(record.message)
        group_chain = " > ".join(record.groups)

        parts: list[str] = []
        if self.use_colors:
            parts.append(f"\x1b[2m{ts}\x1b[0m")
            parts.append(f"{color}{label}\x1b[0m")
            parts.append(f"\x1b[35m[{record.source}]\x1b[0m")
            if self.show_trace_id and group_chain:
                parts.append(f"\x1b[2m({group_chain})\x1b[0m")
        else:
            parts.append(ts)
            parts.append(label)
            parts.append(f"[{record.source}]")
            if self.show_trace_id and group_chain:
                parts.append(f"({group_chain})")

        parts.append(msg)

        if self.show_metadata and record.metadata:
            kv = " ".join(f"{k}={v!r}" for k, v in record.metadata.items())
            parts.append(f"\x1b[2m{{{kv}}}\x1b[0m" if self.use_colors else f"{{{kv}}}")

        line = " ".join(parts)

        if record.exception is not None:
            tb_block = format_stacktrace(record.exception, ansi=self.use_colors)
            line = f"{line}\n{tb_block}"

        return line      

    def emit(self, record: LogRecord) -> None:
        formatted = self.format_record(record)
        with self._lock:
            self.stream.write(formatted + "\n")
            self.stream.flush()

    def flush(self) -> None:
        with self._lock:
            self.stream.flush()

class JsonSink(LogSink):
    """
    Structured JSON Lines (`.jsonl`) sink for external web rendering, log aggregation,
    and querying by `group_id` / `trace_id` or hidden metadata.
    """

    def __init__(
        self,
        target: str | os.PathLike[str] | TextIO | None = None,
    ) -> None:
        self._lock = threading.Lock()
        self._owns_stream = False

        if target is None:
            self._stream: TextIO = sys.stdout
        elif isinstance(target, (str, os.PathLike)):
            file_path = Path(target).resolve()
            file_path.parent.mkdir(parents=True, exist_ok=True)
            self._stream = file_path.open("a", encoding="utf-8")
            self._owns_stream = True
        else:
            self._stream = target

    def emit(self, record: LogRecord) -> None:
        payload = record.to_dict()
        payload["message"] = strip_ansi(record.message)
        serialized = json.dumps(payload, ensure_ascii=False)
        with self._lock:
            self._stream.write(serialized + "\n")
            self._stream.flush()

    def flush(self) -> None:
        with self._lock:
            self._stream.flush()

    def close(self) -> None:
        with self._lock:
            if self._owns_stream and not self._stream.closed:
                self._stream.close()


class QueryableSink(LogSink):
    """
    In-memory queryable log store for WebPanel streaming, hierarchical group filtering,
    and diagnostics.
    """

    def __init__(self, max_records: int = 5000) -> None:
        if max_records < 1:
            raise ValueError("max_records must be >= 1.")
        self._records: deque[LogRecord] = deque(maxlen=max_records)
        self._lock = threading.Lock()

    def emit(self, record: LogRecord) -> None:
        with self._lock:
            self._records.append(record)

    def clear(self) -> None:
        with self._lock:
            self._records.clear()

    def get_group(self, group_id: str) -> list[LogRecord]:
        """
        Returns all log records belonging to `group_id` (including any nested child groups)
        in chronological order.
        """
        return self.query(group_id=group_id, limit=None)

    def query(
        self,
        *,
        group_id: str | None = None,
        trace_id: str | None = None,
        level: LogLevel | None = None,
        min_level: LogLevel | None = None,
        source: str | None = None,
        search: str | None = None,
        limit: int | None = 100,
    ) -> list[LogRecord]:
        needle = search.lower() if search else None
        with self._lock:
            snapshot = list(self._records)

        matched: list[LogRecord] = []
        for rec in snapshot:
            if group_id is not None and group_id not in rec.groups:
                continue
            if trace_id is not None and rec.trace_id != trace_id and trace_id not in rec.groups:
                continue
            if level is not None and rec.level != level:
                continue
            if min_level is not None and rec.level < min_level:
                continue
            if source is not None and rec.source != source:
                continue
            if needle is not None and needle not in strip_ansi(rec.message).lower():
                continue
            matched.append(rec)

        if limit is not None and limit >= 0:
            return matched[-limit:] if limit > 0 else []
        return matched

    def export_json(
        self,
        *,
        group_id: str | None = None,
        trace_id: str | None = None,
        min_level: LogLevel | None = None,
        source: str | None = None,
        limit: int | None = 100,
    ) -> list[dict[str, Any]]:
        records = self.query(
            group_id=group_id,
            trace_id=trace_id,
            min_level=min_level,
            source=source,
            limit=limit,
        )
        return [rec.to_dict() for rec in records]


def query_jsonl_file(
    path: str | os.PathLike[str],
    *,
    group_id: str | None = None,
    trace_id: str | None = None,
    level: str | None = None,
    source: str | None = None,
    limit: int | None = None,
) -> list[dict[str, Any]]:
    """Queries persisted JSON Lines log entries from disk."""
    file_path = Path(path).resolve()
    if not file_path.is_file():
        return []

    results: list[dict[str, Any]] = []
    with file_path.open("r", encoding="utf-8") as fh:
        for raw_line in fh:
            line = raw_line.strip()
            if not line:
                continue
            entry: dict[str, Any] = json.loads(line)
            entry_groups: list[str] = entry.get("groups", [])
            if group_id is not None and group_id not in entry_groups:
                continue
            if (
                trace_id is not None
                and entry.get("trace_id") != trace_id
                and trace_id not in entry_groups
            ):
                continue
            if level is not None and entry.get("level") != level.upper():
                continue
            if source is not None and entry.get("source") != source:
                continue
            results.append(entry)

    if limit is not None and limit >= 0:
        return results[-limit:] if limit > 0 else []
    return results              