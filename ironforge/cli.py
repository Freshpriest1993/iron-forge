"""Command-line entry point."""

import argparse
from pathlib import Path
import sys

from .audit import audit_file
from .report import render


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="ironforge", description="Audit HOI IV error logs.")
    commands = parser.add_subparsers(dest="command", required=True)
    audit = commands.add_parser("audit", help="Read one log and generate an audit report.")
    audit.add_argument("log", type=Path, help="Input error log")
    audit.add_argument("--format", choices=("text", "json"), default="text")
    audit.add_argument("--encoding", help="Explicit input encoding, e.g. utf-16-le")
    audit.add_argument("--output", type=Path, help="Create a new UTF-8 report file")
    args = parser.parse_args(argv)
    try:
        result = render(audit_file(args.log, args.encoding), args.format)
        if args.output:
            # Exclusive creation also protects an input reached through a path alias.
            with args.output.open("x", encoding="utf-8", newline="\n") as report:
                report.write(result)
        elif not sys.stdout.isatty() and hasattr(sys.stdout, "buffer"):
            # Pipes and redirected files carry UTF-8 bytes regardless of the Windows code page.
            sys.stdout.buffer.write(result.encode("utf-8"))
        else:
            sys.stdout.write(result)
    except (OSError, ValueError, LookupError) as error:
        print(f"ironforge: {error}", file=sys.stderr)
        return 1
    return 0
