"""Cost Inflation Index (CII) lookup for Indian financial years.

The table is keyed by the *start year* of the financial year (FY 2024-25 -> 2024).
Base year FY 2001-02 = 100, as notified by CBDT. Override with your own CSV via
``load_cii_table`` if CBDT publishes a correction.
"""

from __future__ import annotations

import csv
from datetime import date
from decimal import Decimal
from typing import Dict, Optional, Union

CII_TABLE: Dict[int, int] = {
    2001: 100,
    2002: 105,
    2003: 109,
    2004: 113,
    2005: 117,
    2006: 122,
    2007: 129,
    2008: 137,
    2009: 148,
    2010: 167,
    2011: 184,
    2012: 200,
    2013: 220,
    2014: 240,
    2015: 254,
    2016: 264,
    2017: 272,
    2018: 280,
    2019: 289,
    2020: 301,
    2021: 317,
    2022: 331,
    2023: 348,
    2024: 363,
}

BASE_FY_START = 2001  # FY 2001-02 is the CII base year


def fy_start_year(d: date) -> int:
    """Start year of the Indian financial year (April-March) containing ``d``."""
    return d.year if d.month >= 4 else d.year - 1


def fy_label(d: date) -> str:
    """Financial year label such as ``'2024-25'`` for a date."""
    start = fy_start_year(d)
    return f"{start}-{(start + 1) % 100:02d}"


def cii_for_fy(start_year: int, table: Optional[Dict[int, int]] = None) -> Decimal:
    """Return the CII for a financial year given its start year.

    Years before the base year use the base value (100). Missing years raise
    ``ValueError`` rather than silently reusing a neighbouring year's index.
    """
    table = CII_TABLE if table is None else table
    if start_year < BASE_FY_START:
        return Decimal(100)
    if start_year not in table:
        raise ValueError(
            f"No CII value for FY {start_year}-{(start_year + 1) % 100:02d}. "
            "Supply an updated table with --cii-csv."
        )
    return Decimal(table[start_year])


def load_cii_table(path: str) -> Dict[int, int]:
    """Load a CII table from CSV with columns ``Year`` and ``CII``.

    ``Year`` may be the FY start year (``2024``) or the FY label (``2024-25``).
    """
    table: Dict[int, int] = {}
    with open(path, newline="", encoding="utf-8-sig") as fh:
        reader = csv.DictReader(fh)
        headers = {h.strip().lower(): h for h in (reader.fieldnames or [])}
        if "year" not in headers or "cii" not in headers:
            raise ValueError("CII CSV needs 'Year' and 'CII' columns")
        for line_no, row in enumerate(reader, start=2):
            raw_year = str(row[headers["year"]]).strip()
            raw_cii = str(row[headers["cii"]]).strip().replace(",", "")
            if not raw_year or not raw_cii:
                continue
            try:
                year = int(raw_year[:4])
                table[year] = int(Decimal(raw_cii))
            except (ValueError, ArithmeticError) as exc:
                raise ValueError(f"CII CSV line {line_no}: bad row {row!r}") from exc
    if not table:
        raise ValueError("CII CSV contains no rows")
    return table
