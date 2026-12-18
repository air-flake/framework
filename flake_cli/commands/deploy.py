from __future__ import annotations

import argparse

from ..project import CliError, find_project_config


def register_parser(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    parser = subparsers.add_parser(
        "deploy",
        help="Deploy the Airflake project to Airflake Cloud.",
    )
    parser.add_argument(
        "path",
        nargs="?",
        default=None,
        help="Project directory or path to airflake.toml (defaults to auto-detect)."
    )
    parser.set_defaults(handler=handle_deploy)


def handle_deploy(args: argparse.Namespace) -> int:
    # Validate that the caller is targeting a real project before returning stub status
    find_project_config(args.path)
    raise CliError(
        "Airflake Cloud deployment is not available yet.",
        exit_code=2,
    )