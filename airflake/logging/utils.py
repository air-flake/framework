from __future__ import annotations

import os
import re
import sys
import traceback
from dataclasses import dataclass, field
from typing import Any, Literal, Sequence

from airflake.secrets.base import SecretStr

_ANSI_ESCAPE_RE = re.compile(r"\x1b\[[0-9;]*m")


def strip_ansi(text: str) -> str:
    return _ANSI_ESCAPE_RE.sub("", text)


def _visible_len(text: str) -> int:
    return len(strip_ansi(text))


def sanitize_value(value: Any) -> Any:
    """Recursively masks SecretStr instances before rendering or serializing."""
    if isinstance(value, SecretStr):
        return "********"
    if isinstance(value, dict):
        return {str(k): sanitize_value(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [sanitize_value(v) for v in value]
    return value


# Stacktraces


@dataclass(slots=True, frozen=True)
class StackFrame:
    filename: str
    lineno: int
    function: str
    line: str | None = None
    is_internal: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "filename": self.filename,
            "lineno": self.lineno,
            "function": self.function,
            "line": self.line,
            "is_internal": self.is_internal,
        }


@dataclass(slots=True, frozen=True)
class TracebackInfo:
    exc_type: str
    message: str
    frames: list[StackFrame] = field(default_factory=list)
    formatted: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "exc_type": self.exc_type,
            "message": self.message,
            "frames": [frame.to_dict() for frame in self.frames],
            "formatted": self.formatted,
        }


def _is_internal_frame(filename: str) -> bool:
    normalized = filename.replace("\\", "/")
    return (
        "/airflake/logging/" in normalized
        or "/site-packages/" in normalized
        or normalized.startswith("<frozen ")
    )


def capture_exception(
    exc: BaseException | None = None,
    *,
    project_root: str | None = None,
) -> TracebackInfo:
    """Extracts structured frames and formatted traceback from an expection or active exc_info."""
    if exc is None:
        _, current_exc, _ = sys.exc_info()
        if current_exc is None:
            raise RuntimeError("capture_exception() called with no active exception.")
        exc = current_exc

    tb_exc = traceback.TracebackException.from_exception(exc)
    frames: list[StackFrame] = []

    for frame in tb_exc.stack:
        display_file = frame.filename
        if project_root:
            try:
                rel = os.path.relpath(frame.filename, project_root)
                if not rel.startswith(".."):
                    display_file = rel
            except ValueError:
                pass

        frames.append(
            StackFrame(
                filename=display_file,
                lineno=frame.lineno or 0,
                function=frame.name,
                line=frame.line.strip() if frame.line else None,
                is_internal=_is_internal_frame(frame.filename),
            )
        )

    formatted = "".join(tb_exc.format()).rstrip()
    return TracebackInfo(
        exc_type=type(exc).__qualname__,
        message=str(exc),
        frames=frames,
        formatted=formatted,
    )


def format_stacktrace(info: TracebackInfo, *, ansi: bool = True) -> str:
    """Renders a TracebackInfo into a readable CLI block (with optional ANSI highlighting)."""
    if not info.frames:
        if not ansi:
            return f"{info.exc_type}: {info.message}"
        return f"\x1b[1;31m{info.exc_type}\x1b[0m: {info.message}"

    lines: list[str] = []
    header = "Traceback (most recent call last):"
    lines.append(f"\x1b[2m{header}\x1b[0m" if ansi else header)

    for frame in info.frames:
        if ansi:
            if frame.is_internal:
                lines.append(
                    f"  \x1b[2mFile \"{frame.filename}\", line {frame.lineno}, in {frame.function}\x1b[0m"
                )
                if frame.line:
                    lines.append(f"    \x1b[2m{frame.line}\x1b[0m")
            else:
                lines.append(
                    f"  File \x1b[36m\"{frame.filename}\"\x1b[0m, line \x1b[33m{frame.lineno}\x1b[0m, "
                    f"in \x1b[1m{frame.function}\x1b[0m"
                )
                if frame.line:
                    lines.append(f"    \x1b[97m{frame.line}\x1b[0m")
        else:
            lines.append(f"  File \"{frame.filename}\", line {frame.lineno}, in {frame.function}")
            if frame.line:
                lines.append(f"    {frame.line}")

    if ansi:
        lines.append(f"\x1b[1;31m{info.exc_type}\x1b[0m: \x1b[31m{info.message}\x1b[0m")
    else:
        lines.append(f"{info.exc_type}: {info.message}")

    return "\n".join(lines)


# Tables

Alignment = Literal["left", "right", "center"]


def _pad_cell(text: str, width: int, align: Alignment) -> str:
    pad = max(0, width - _visible_len(text))
    if align == "right":
        return (" " * pad) + text
    if align == "center":
        left = pad // 2
        return (" " * left) + text + (" " * (pad - left))
    return text + (" " * pad)


class LogTable:
    """Utility for rendering aligned Unicode/ASCII tables in CLI logs."""

    def __init__(
        self,
        headers: Sequence[str],
        rows: Sequence[Sequence[Any]] = (),
        *,
        title: str | None = None,
        align: Sequence[Alignment] | None = None,
        ansi: bool = True,
    ) -> None:
        if not headers:
            raise ValueError("LogTable requires at least one column header.")
        self.headers: list[str] = [str(h) for h in headers]
        self.rows: list[list[str]] = []
        self.title: str | None = title
        self.align: list[Alignment] = (
            list(align) if align is not None else ["left"] * len(self.headers)
        )
        if len(self.align) != len(self.headers):
            raise ValueError("Alignment sequence length must match headers length.")
        self.ansi: bool = ansi

        for row in rows:
            self.add_row(row)

    @classmethod
    def from_dicts(
        cls,
        items: Sequence[dict[str, Any]],
        *,
        title: str | None = None,
        ansi: bool = True,
    ) -> LogTable:
        if not items:
            return cls(headers=["(empty)"], rows=[], title=title, ansi=ansi)
        headers = list(items[0].keys())
        rows = [[item.get(h, "") for h in headers] for item in items]
        return cls(headers=headers, rows=rows, title=title, ansi=ansi)

    def add_row(self, row: Sequence[Any]) -> LogTable:
        if len(row) != len(self.headers):
            raise ValueError(
                f"Row has {len(row)} columns, expected {len(self.headers)}."
            )
        self.rows.append([str(sanitize_value(cell)) for cell in row])
        return self

    def render(self) -> str:
        col_count = len(self.headers)
        widths = [_visible_len(h) for h in self.headers]
        for row in self.rows:
            for idx, cell in enumerate(row):
                widths[idx] = max(widths[idx], _visible_len(cell))

        def _border(left: str, mid: str, right: str) -> str:
            segments = ["─" * (w + 2) for w in widths]
            line = f"{left}{mid.join(segments)}{right}"
            return f"\x1b[2m{line}\x1b[0m" if self.ansi else line

        v_sep = "\x1b[2m|\x1b[0m" if self.ansi else "|"

        out: list[str] = []
        if self.title:
            out.append(f"\x1b[1;36m{self.title}\x1b[0m" if self.ansi else self.title)

        out.append(_border("┌", "┬", "┐"))

        header_cells: list[str] = []
        for idx, header in enumerate(self.headers):
            padded = _pad_cell(header, widths[idx], self.align[idx])
            header_cells.append(f" \x1b[1m{padded}\x1b[0m " if self.ansi else f" {padded} ")
        out.append(f"{v_sep}{v_sep.join(header_cells)}{v_sep}")

        out.append(_border("├", "┼", "┤"))

        for row in self.rows:
            cells = [
                f" {_pad_cell(row[idx], widths[idx], self.align[idx])} "
                for idx in range(col_count)
            ]
            out.append(f"{v_sep}{v_sep.join(cells)}{v_sep}")

        out.append(_border("└", "┴", "┘"))
        return "\n".join(out)

    def __str__(self) -> str:
        return self.render()


def format_table(
    headers: Sequence[str],
    rows: Sequence[Sequence[Any]],
    *,
    title: str | None = None,
    align: Sequence[Alignment] | None = None,
    ansi: bool = True,
) -> str:
    return LogTable(headers=headers, rows=rows, title=title, align=align, ansi=ansi).render()