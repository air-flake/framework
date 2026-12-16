from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import IntEnum
from typing import Any, ClassVar, Sequence

from .utils import (
    Alignment,
    LogTable,
    TracebackInfo,
    capture_exception,
    sanitize_value,
)


class LogLevel(IntEnum):
    TRACE = 10
    DEBUG = 20
    INFO = 30
    WARN = 40
    ERROR = 50
    FATAL = 60


@dataclass(slots=True, frozen=True)
class LogRecord:
    timestamp: datetime
    level: LogLevel
    source: str
    message: str
    trace_id: str | None = None
    groups: tuple[str, ...] = ()
    metadata: dict[str, Any] = field(default_factory=dict)
    exception: TracebackInfo | None = None

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "timestamp": self.timestamp.isoformat(),
            "level": self.level.name,
            "level_num": int(self.level),
            "source": self.source,
            "message": self.message,
            "trace_id": self.trace_id,
            "groups": list(self.groups),
            "metadata": dict(self.metadata),
        }
        if self.exception is not None:
            payload["exception"] = self.exception.to_dict()
        return payload


class LogSink(ABC):
    """Abstract destination for formatted or structured LogRecord instances."""

    @abstractmethod
    def emit(self, record: LogRecord) -> None:
        """Processes a single LogRecord."""

    def flush(self) -> None:
        """Optional flush hook for buffered sinks."""

    def close(self) -> None:
        """Optional cleanup hook for file or network sinks."""


class Logger:
    """
    Core Airflake logger.
    Supports hierarchical, nestable 'LogGroup' instances:
    - PluginManager assigns a top-level group per plugin ('logger.group("http")').
    - Requests/tasks nest sub-groups ('plugin.logger.group("req-123")').
    """

    Group: ClassVar[type[LogGroup]]
    _default_logger: ClassVar[Logger | None] = None

    def __init__(
        self,
        source: str = "airflake",
        *,
        sinks: Sequence[LogSink] | None = None,
        min_level: LogLevel = LogLevel.INFO,
        groups: tuple[str, ...] = (),
        metadata: dict[str, Any] | None = None,
        project_root: str | None = None,
    ) -> None:
        self.source: str = source
        self.min_level: LogLevel = min_level
        self.groups: tuple[str, ...] = groups
        self.project_root: str | None = project_root
        self._metadata: dict[str, Any] = sanitize_value(dict(metadata)) if metadata else {}
        self._sinks: list[LogSink] = list(sinks) if sinks is not None else []

    @property
    def trace_id(self) -> str | None:
        """Returns the innermost active group/trace ID, or None if ungrouped."""
        return self.groups[-1] if self.groups else None

    @classmethod
    def default(cls) -> Logger:
        if cls._default_logger is None:
            from .sinks import AnsiSink

            cls._default_logger = cls(source="airflake", sinks=[AnsiSink()])
        return cls._default_logger

    @classmethod
    def configure(
        cls,
        *,
        source: str = "airflake",
        sinks: Sequence[LogSink] | None = None,
        min_level: LogLevel = LogLevel.INFO,
        project_root: str | None = None,
    ) -> Logger:
        """Configures and returns the application-wide default logger."""
        if sinks is None:
            from .sinks import AnsiSink

            resolved_sinks: list[LogSink] = [AnsiSink()]
        else:
            resolved_sinks = list(sinks)

        instance = cls(
            source=source,
            sinks=resolved_sinks,
            min_level=min_level,
            project_root=project_root,
        )
        cls._default_logger = instance
        return instance

    @property
    def sinks(self) -> tuple[LogSink, ...]:
        return tuple(self._sinks)

    @property
    def metadata(self) -> dict[str, Any]:
        return dict(self._metadata)

    def add_sink(self, sink: LogSink) -> None:
        self._sinks.append(sink)

    def set_metadata(self, **fields: Any) -> Logger:
        """Updates hidden metadata attached to all records emitted by this logger/group."""
        sanitized = sanitize_value(fields)
        self._metadata.update(sanitized)
        return self

    def child(self, source: str) -> Logger:
        """Creates a named child logger sharing sinks, group chain, and hidden metadata."""
        return Logger(
            source=source,
            sinks=self._sinks,
            min_level=self.min_level,
            groups=self.groups,
            metadata=self.metadata,
            project_root=self.project_root,
        )

    def group(
        self,
        group_id: str,
        *,
        metadata: dict[str, Any] | None = None,
        source: str | None = None,
    ) -> LogGroup:
        """
        Creates a nested 'LogGroup' inside this logger's hierarchy.
        Example: '¨http_group = root.group("http")' -> 'req_group = http_group.group("req-42")'
        """
        return LogGroup(
            group_id,
            metadata=metadata,
            source=source,
            parent=self,
        )

    def log(
        self,
        level: LogLevel,
        message: Any,
        *,
        metadata: dict[str, Any] | None = None,
        exc_info: BaseException | bool | None = None,
    ) -> LogRecord | None:
        if level < self.min_level:
            return None

        merged_meta = dict(self._metadata)
        if metadata:
            merged_meta.update(sanitize_value(metadata))

        tb_info: TracebackInfo | None = None
        if isinstance(exc_info, BaseException):
            tb_info = capture_exception(exc_info, project_root=self.project_root)
        elif exc_info is True:
            tb_info = capture_exception(None, project_root=self.project_root)

        record = LogRecord(
            timestamp=datetime.now(timezone.utc),
            level=level,
            source=self.source,
            message=str(sanitize_value(message)),
            trace_id=self.trace_id,
            groups=self.groups,
            metadata=merged_meta,
            exception=tb_info,
        )

        for sink in self._sinks:
            sink.emit(record)

        return record

    def trace(self, message: Any, *, metadata: dict[str, Any] | None = None) -> LogRecord | None:
        return self.log(LogLevel.TRACE, message, metadata=metadata)

    def debug(self, message: Any, *, metadata: dict[str, Any] | None = None) -> LogRecord | None:
        return self.log(LogLevel.DEBUG, message, metadata=metadata)

    def info(self, message: Any, *, metadata: dict[str, Any] | None = None) -> LogRecord | None:
        return self.log(LogLevel.INFO, message, metadata=metadata)

    def warn(self, message: Any, *, metadata: dict[str, Any] | None = None) -> LogRecord | None:
        return self.log(LogLevel.WARN, message, metadata=metadata)

    def error(
        self,
        message: Any,
        *,
        metadata: dict[str, Any] | None = None,
        exc_info: BaseException | bool | None = None,
    ) -> LogRecord | None:
        return self.log(LogLevel.ERROR, message, metadata=metadata, exc_info=exc_info)

    def fatal(
        self,
        message: Any,
        *,
        metadata: dict[str, Any] | None = None,
        exc_info: BaseException | bool | None = None,
    ) -> LogRecord | None:
        return self.log(LogLevel.FATAL, message, metadata=metadata, exc_info=exc_info)

    def exception(
        self,
        message: Any,
        *,
        exc: BaseException | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> LogRecord | None:
        """Logs an ERROR record with an attached formatted stacktrace."""
        return self.log(
            LogLevel.ERROR,
            message,
            metadata=metadata,
            exc_info=exc if exc is not None else True,
        )

    def table(
        self,
        headers: Sequence[str],
        rows: Sequence[Sequence[Any]],
        *,
        title: str | None = None,
        align: Sequence[Alignment] | None = None,
        level: LogLevel = LogLevel.INFO,
        ansi: bool = True,
    ) -> LogRecord | None:
        """Renders a formatted table and emits it as a log entry."""
        rendered = LogTable(
            headers=headers,
            rows=rows,
            title=title,
            align=align,
            ansi=ansi,
        ).render()
        return self.log(level, f"\n{rendered}")

    def flush(self) -> None:
        for sink in self._sinks:
            sink.flush()

    def close(self) -> None:
        for sink in self._sinks:
            sink.close()


class LogGroup(Logger):
    """
    Nestable, trace-scoped logger group.
    Can be created via `Logger.Group(group_id, parent=...)` or `parent_logger.group(group_id)`.
    """

    def __init__(
        self,
        group_id: str,
        *,
        metadata: dict[str, Any] | None = None,
        source: str | None = None,
        parent: Logger | None = None,
    ) -> None:
        if not isinstance(group_id, str) or not group_id.strip():
            raise ValueError("group_id must be a non-empty string.")

        base = parent or Logger.default()
        self.parent_group: LogGroup | None = base if isinstance(base, LogGroup) else None

        merged_meta = dict(base._metadata)
        if metadata:
            merged_meta.update(metadata)

        nested_groups = (*base.groups, group_id)

        # If this is the first group created directly from a root Logger (e.g. plugin group),
        # default `source` to `group_id` unless explicitly overridden.
        if source is not None:
            resolved_source = source
        elif not base.groups:
            resolved_source = group_id
        else:
            resolved_source = base.source

        super().__init__(
            source=resolved_source,
            sinks=base._sinks,
            min_level=base.min_level,
            groups=nested_groups,
            metadata=merged_meta,
            project_root=base.project_root,
        )


Logger.Group = LogGroup