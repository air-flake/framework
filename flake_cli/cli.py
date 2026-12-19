from __future__ import annotations

import argparse
import sys
from typing import Callable, Sequence

from .commands import check, create, deploy, plugin, run, setup
from .project import CliError

Handler = Callable[[argparse.Namespace], int]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="airflake",
        description="Airflake CLI — create, setup, check, run, manage plugins, and deploy projects.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    create.register_parser(subparsers)
    setup.register_parser(subparsers)
    check.register_parser(subparsers)
    run.register_parser(subparsers)
    plugin.register_parser(subparsers)
    deploy.register_parser(subparsers)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)
    handler: Handler = args.handler

    try:
        return int(handler(args))
    except CliError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return exc.exit_code
    except KeyboardInterrupt:
        return 0