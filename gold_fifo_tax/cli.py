"""Command-line interface: ``gold-fifo transactions.csv [--cii-csv cii.csv]``."""

from __future__ import annotations

import argparse
import sys
from typing import List, Optional

from .cii import load_cii_table
from .core import InsufficientHoldingsError, compute
from .report import format_summary_table, write_matches_csv, write_summary_csv


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="gold-fifo",
        description="FIFO capital-gains calculator for physical gold (India), with CII indexation.",
    )
    parser.add_argument("input_csv", help="transactions CSV (Date, Type, Quantity, TotalCost)")
    parser.add_argument("cii_csv", nargs="?", default=None,
                        help="optional CII table CSV (Year, CII) overriding the built-in table")
    parser.add_argument("-o", "--output", default="matched_output.csv",
                        help="per-lot matches CSV (default: %(default)s)")
    parser.add_argument("-s", "--summary", default="fy_summary.csv",
                        help="per-financial-year summary CSV (default: %(default)s)")
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    cii_table = load_cii_table(args.cii_csv) if args.cii_csv else None

    try:
        matches, summaries, warnings = compute(args.input_csv, cii_table)
    except (ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    for w in warnings:
        print(f"warning: {w}", file=sys.stderr)

    write_matches_csv(matches, args.output)
    write_summary_csv(summaries, args.summary)

    print(f"Matched {len(matches)} lot(s). Lots -> {args.output}, summary -> {args.summary}\n")
    print(format_summary_table(summaries) if summaries else "No sales found.")
    print(
        "\nNote: estimates exclude surcharge, STCG slab tax, and loss carry-forward. "
        "Not tax advice; verify with a qualified tax professional."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
