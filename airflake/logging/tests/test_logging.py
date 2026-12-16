from __future__ import annotations

import io
from pathlib import Path

from airflake.logging import (
    AnsiSink,
    JsonSink,
    Logger,
    LogLevel,
    LogTable,
    QueryableSink,
    query_jsonl_file,
)
from airflake.logging.utils import strip_ansi
from airflake.secrets import SecretStr


def test_nested_groups_and_hidden_metadata() -> None:
    console_buf = io.StringIO()
    store = QueryableSink()

    root = Logger.configure(
        source="airflake",
        sinks=[AnsiSink(console_buf, use_colors=False), store],
        min_level=LogLevel.DEBUG,
    )

    # 1. PluginManager assigns a top-level group to each plugin
    http_group = root.group("http")
    http_group.info("Listening on :8080")

    # 2. HTTP request handler nests a trace group inside the plugin group
    req_group = http_group.group("trace-abc-123", metadata={"route": "/users", "user_id": 7})
    req_group.info("Handling request")

    # 3. Sub-operation nests even deeper inside the request group
    db_group = req_group.group("sql-1")
    db_group.set_metadata(rows=1)
    db_group.debug("SELECT * FROM users")

    # Another plugin's group stays completely isolated
    auth_group = root.group("auth")
    auth_group.info("Token verified")

    # ANSI CLI output shows plugin source `[http]` / `[auth]` without dumping trace IDs or metadata
    cli_lines = console_buf.getvalue().strip().splitlines()
    assert len(cli_lines) == 4
    assert "[http] Listening on :8080" in cli_lines[0]
    assert "[http] Handling request" in cli_lines[1]
    assert "trace-abc-123" not in cli_lines[1]
    assert "user_id" not in cli_lines[1]

    # Querying by `http` returns the plugin log + all nested request/sql logs
    http_logs = store.get_group("http")
    assert len(http_logs) == 3

    # Querying by `trace-abc-123` returns only logs within that request and its nested children
    req_logs = store.get_group("trace-abc-123")
    assert [r.message for r in req_logs] == ["Handling request", "SELECT * FROM users"]
    assert req_logs[1].groups == ("http", "trace-abc-123", "sql-1")
    assert req_logs[1].metadata == {"route": "/users", "user_id": 7, "rows": 1}


def test_json_sink_and_disk_query(tmp_path: Path) -> None:
    log_file = tmp_path / "app.jsonl"
    json_sink = JsonSink(log_file)
    root = Logger(source="airflake", sinks=[json_sink])

    auth_group = root.group("auth")
    req_log = auth_group.group("req-42", metadata={"ip": "127.0.0.1"})
    req_log.warn("Invalid token", metadata={"token": SecretStr("super-secret")})
    root.close()

    rows = query_jsonl_file(log_file, group_id="req-42")
    assert len(rows) == 1
    assert rows[0]["source"] == "auth"
    assert rows[0]["groups"] == ["auth", "req-42"]
    assert rows[0]["level"] == "WARN"
    assert rows[0]["metadata"] == {"ip": "127.0.0.1", "token": "********"}


def test_table_and_stacktrace_utils() -> None:
    buf = io.StringIO()
    store = QueryableSink()
    logger = Logger(source="core", sinks=[AnsiSink(buf, use_colors=True), store])

    table = LogTable(
        headers=["Plugin", "Version", "Secret"],
        rows=[["http", "0.1.0", SecretStr("hidden")]],
        title="Loaded Plugins",
        ansi=True,
    )
    rendered = strip_ansi(table.render())
    assert "Loaded Plugins" in rendered
    assert "http" in rendered
    assert "********" in rendered
    assert "hidden" not in rendered

    try:
        raise ValueError("boom")
    except ValueError:
        logger.exception("Unhandled failure")

    records = store.query(min_level=LogLevel.ERROR)
    assert len(records) == 1
    assert records[0].exception is not None
    assert records[0].exception.exc_type == "ValueError"
    assert records[0].exception.message == "boom"
    assert "ValueError: boom" in strip_ansi(buf.getvalue())