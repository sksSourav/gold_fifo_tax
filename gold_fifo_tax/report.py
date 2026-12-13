"""CSV and console reporting for matches and financial-year summaries."""

from __future__ import annotations

import csv
from decimal import Decimal
from typing import Iterable, List

from .core import FYSummary, Match

MATCH_COLUMNS = [
    "FinancialYear",
    "BuyDate",
    "SellDate",
    "QtyMatched",
    "BuyRate",
    "SellRate",
    "HoldingMonths",
    "GainType",
    "Regime",
    "Indexed",
    "SaleValue",
    "Cost",
    "IndexedCost",
    "CapitalGain",
]

SUMMARY_COLUMNS = [
    "FinancialYear",
    "STCG",
    "LTCG_20pct_Indexed",
    "LTCG_12.5pct_NoIndexation",
    "EstimatedLTCGTax",
]


def write_matches_csv(matches: Iterable[Match], path: str) -> None:
    with open(path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(MATCH_COLUMNS)
        for m in matches:
            writer.writerow([
                m.financial_year,
                m.buy_date.isoformat(),
                m.sell_date.isoformat(),
                f"{m.quantity.normalize():f}",
                m.buy_rate,
                m.sell_rate,
                m.holding_months,
                m.gain_type,
                m.regime,
                "Y" if m.indexed else "N",
                m.sale_value,
                m.cost,
                m.indexed_cost,
                m.gain,
            ])


def write_summary_csv(summaries: Iterable[FYSummary], path: str) -> None:
    with open(path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(SUMMARY_COLUMNS)
        for s in summaries:
            writer.writerow([
                s.financial_year,
                s.stcg,
                s.ltcg_indexed,
                s.ltcg_flat,
                s.estimated_ltcg_tax,
            ])


def _fmt(value: Decimal) -> str:
    return f"{value:,.2f}"


def format_summary_table(summaries: List[FYSummary]) -> str:
    headers = ["FY", "STCG (slab)", "LTCG 20% idx", "LTCG 12.5%", "Est. LTCG tax"]
    rows = [
        [s.financial_year, _fmt(s.stcg), _fmt(s.ltcg_indexed), _fmt(s.ltcg_flat), _fmt(s.estimated_ltcg_tax)]
        for s in summaries
    ]
    if summaries:
        rows.append([
            "TOTAL",
            _fmt(sum((s.stcg for s in summaries), Decimal(0))),
            _fmt(sum((s.ltcg_indexed for s in summaries), Decimal(0))),
            _fmt(sum((s.ltcg_flat for s in summaries), Decimal(0))),
            _fmt(sum((s.estimated_ltcg_tax for s in summaries), Decimal(0))),
        ])
    widths = [max(len(str(r[i])) for r in [headers] + rows) for i in range(len(headers))]

    def line(cells: List[str]) -> str:
        return "  ".join(c.rjust(w) if i else c.ljust(w) for i, (c, w) in enumerate(zip(cells, widths)))

    out = [line(headers), "  ".join("-" * w for w in widths)]
    out += [line(r) for r in rows]
    return "\n".join(out)
