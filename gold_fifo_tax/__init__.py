"""Gold FIFO capital-gains calculator for India."""

from .cii import CII_TABLE, cii_for_fy, fy_label, load_cii_table
from .core import (
    FYSummary,
    InsufficientHoldingsError,
    Match,
    Transaction,
    compute,
    fifo_match,
    load_transactions,
    remaining_holdings,
    summarise,
)
from .rules import INDEXATION_CUTOFF, regime_for_sale

__version__ = "0.2.0"

__all__ = [
    "CII_TABLE",
    "FYSummary",
    "INDEXATION_CUTOFF",
    "InsufficientHoldingsError",
    "Match",
    "Transaction",
    "cii_for_fy",
    "compute",
    "fifo_match",
    "fy_label",
    "load_cii_table",
    "load_transactions",
    "regime_for_sale",
    "remaining_holdings",
    "summarise",
]
