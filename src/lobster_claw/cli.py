from __future__ import annotations

import argparse
from pathlib import Path

from lobster_claw.runtime import ClawRuntime, ClawRuntimeError, OpenAIModelClient


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="lobster_claw")
    subparsers = parser.add_subparsers(dest="command", required=True)

    run_parser = subparsers.add_parser("run", help="Run a Markdown claw.")
    run_parser.add_argument("--claw", required=True, type=Path)
    run_parser.add_argument("--tool-path", required=True, type=Path)
    run_parser.add_argument("--tool-module", required=True)
    run_parser.add_argument("--memory", required=True, type=Path)
    run_parser.add_argument("--out", required=True, type=Path)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "run":
        runtime = ClawRuntime(model_client=OpenAIModelClient())
        try:
            run_result = runtime.run(
                claw_path=args.claw,
                tool_path=args.tool_path,
                tool_module=args.tool_module,
                memory_path=args.memory,
                out_dir=args.out,
            )
        except ClawRuntimeError as exc:
            parser.exit(status=1, message=f"lobster_claw: {exc}\n")

        print(f"result: {run_result.result_path}")
        print(f"trace: {run_result.trace_path}")
        return 0

    parser.error(f"unknown command: {args.command}")
    return 2
