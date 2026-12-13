from datetime import date
from decimal import Decimal

import pytest

from gold_fifo_tax import cii
from gold_fifo_tax.cli import main
from gold_fifo_tax.core import (
    InsufficientHoldingsError,
    Transaction,
    compute,
    fifo_match,
    load_transactions,
    parse_date,
    summarise,
)
from gold_fifo_tax.rules import add_months, is_long_term, regime_for_sale, whole_months_between


def tx(d, kind, qty, amount, line=0):
    return Transaction(d, kind, Decimal(qty), Decimal(amount), line)


# ---------- regimes & holding period -------------------------------------- #

def test_regime_switches_on_23_july_2024():
    assert regime_for_sale(date(2024, 7, 22)).indexation is True
    assert regime_for_sale(date(2024, 7, 23)).indexation is False


def test_long_term_threshold_is_strictly_more_than(  ):
    # Pre-cutoff: 36 months. Exactly 36 months is short-term.
    pre = regime_for_sale(date(2023, 1, 14))
    assert not is_long_term(date(2020, 1, 15), date(2023, 1, 14), pre)
    assert is_long_term(date(2020, 1, 15), date(2023, 1, 16), pre)
    # Post-cutoff: 24 months.
    post = regime_for_sale(date(2026, 1, 1))
    assert not is_long_term(date(2024, 8, 1), date(2026, 8, 1), post)
    assert is_long_term(date(2024, 8, 1), date(2026, 8, 2), post)


def test_whole_months_handles_day_boundaries():
    assert whole_months_between(date(2020, 1, 15), date(2023, 1, 14)) == 35
    assert whole_months_between(date(2020, 1, 15), date(2023, 1, 15)) == 36
    assert whole_months_between(date(2024, 1, 31), date(2024, 2, 29)) == 1
    assert add_months(date(2024, 1, 31), 1) == date(2024, 2, 29)


# ---------- FIFO matching -------------------------------------------------- #

def test_post_regime_stcg_and_ltcg_split():
    txs = [
        tx(date(2023, 1, 10), "B", "10", "60000"),
        tx(date(2024, 8, 1), "B", "5", "35000"),
        tx(date(2025, 3, 1), "S", "12", "96000"),
    ]
    matches, warnings = fifo_match(txs)
    assert warnings == []
    assert len(matches) == 2
    lt, st = matches
    assert lt.buy_date == date(2023, 1, 10) and lt.long_term and lt.gain == Decimal("20000.00")
    assert not lt.indexed
    assert st.buy_date == date(2024, 8, 1) and not st.long_term and st.gain == Decimal("2000.00")

    (summary,) = summarise(matches)
    assert summary.financial_year == "2024-25"
    assert summary.stcg == Decimal("2000.00")
    assert summary.ltcg_flat == Decimal("20000.00")
    assert summary.ltcg_indexed == Decimal("0.00")
    assert summary.estimated_ltcg_tax == Decimal("2600.00")  # 20000 * 12.5% * 1.04


def test_pre_regime_indexation_applied():
    txs = [
        tx(date(2010, 6, 1), "B", "1", "10000"),
        tx(date(2020, 6, 1), "S", "1", "25000"),
    ]
    (m,), _ = fifo_match(txs)
    # CII FY2010-11 = 167, FY2020-21 = 301
    assert m.indexed and m.long_term
    assert m.indexed_cost == Decimal("18023.95")
    assert m.gain == Decimal("6976.05")
    (s,) = summarise([m])
    assert s.estimated_ltcg_tax == Decimal("1451.02")  # 6976.05 * 20% * 1.04


def test_36_month_boundary_pre_regime():
    txs = [
        tx(date(2020, 1, 15), "B", "1", "1000"),
        tx(date(2023, 1, 14), "S", "0.5", "600"),
        tx(date(2023, 1, 16), "S", "0.5", "600"),
    ]
    matches, _ = fifo_match(txs)
    assert [m.long_term for m in matches] == [False, True]
    assert [m.holding_months for m in matches] == [35, 36]


def test_fifo_consumes_oldest_lot_first():
    txs = [
        tx(date(2020, 1, 1), "B", "5", "5000"),
        tx(date(2021, 1, 1), "B", "5", "10000"),
        tx(date(2025, 1, 1), "S", "7", "14000"),
    ]
    matches, _ = fifo_match(txs)
    assert [(m.buy_date, m.quantity) for m in matches] == [
        (date(2020, 1, 1), Decimal(5)),
        (date(2021, 1, 1), Decimal(2)),
    ]


def test_sale_cannot_use_later_purchase():
    txs = [
        tx(date(2024, 1, 1), "B", "5", "35000"),
        tx(date(2023, 6, 1), "S", "5", "30000"),
    ]
    with pytest.raises(InsufficientHoldingsError):
        fifo_match(txs)


def test_oversell_raises():
    txs = [tx(date(2024, 1, 1), "B", "5", "35000"), tx(date(2024, 2, 1), "S", "6", "42000")]
    with pytest.raises(InsufficientHoldingsError):
        fifo_match(txs)


def test_same_day_buy_is_available_for_sale():
    txs = [tx(date(2024, 5, 1), "S", "2", "16000", line=3), tx(date(2024, 5, 1), "B", "2", "14000", line=2)]
    matches, _ = fifo_match(txs)
    assert len(matches) == 1 and matches[0].gain == Decimal("2000.00")


# ---------- parsing & CSV ------------------------------------------------- #

@pytest.mark.parametrize("text", ["01/02/2024", "01-02-2024", "2024-02-01", "1-Feb-2024", "01.02.2024"])
def test_date_formats(text):
    assert parse_date(text) == date(2024, 2, 1)


def test_bad_date_raises():
    with pytest.raises(ValueError):
        parse_date("2024/13/45")


def test_fy_labels():
    assert cii.fy_label(date(2024, 3, 31)) == "2023-24"
    assert cii.fy_label(date(2024, 4, 1)) == "2024-25"


def test_missing_cii_year_is_error_not_silent():
    with pytest.raises(ValueError):
        cii.cii_for_fy(2030)


def test_load_csv_and_compute(tmp_path):
    src = tmp_path / "tx.csv"
    src.write_text(
        "Date,Type,Quantity,TotalCost\n"
        "10/01/2023,BUY,10,\"60,000\"\n"
        "\n"
        "01/08/2024,B,5,35000\n"
        "01/03/2025,SELL,12,\"₹96,000\"\n",
        encoding="utf-8",
    )
    matches, summaries, warnings = compute(str(src))
    assert [m.gain_type for m in matches] == ["LTCG", "STCG"]
    assert summaries[0].estimated_ltcg_tax == Decimal("2600.00")


def test_unquoted_comma_is_rejected(tmp_path):
    src = tmp_path / "bad.csv"
    src.write_text("Date,Type,Quantity,TotalCost\n01/03/2025,SELL,12,96,000\n", encoding="utf-8")
    with pytest.raises(ValueError, match="too many fields"):
        load_transactions(str(src))


def test_bad_type_reports_line(tmp_path):
    src = tmp_path / "bad.csv"
    src.write_text("Date,Type,Quantity,TotalCost\n01/01/2024,X,1,100\n", encoding="utf-8")
    with pytest.raises(ValueError, match="line 2"):
        load_transactions(str(src))


def test_cli_writes_outputs(tmp_path, capsys):
    src = tmp_path / "tx.csv"
    src.write_text("Date,Type,Quantity,TotalCost\n01/06/2010,B,1,10000\n01/06/2020,S,1,25000\n", encoding="utf-8")
    out = tmp_path / "lots.csv"
    summ = tmp_path / "fy.csv"
    assert main([str(src), "-o", str(out), "-s", str(summ)]) == 0
    lots = out.read_text().splitlines()
    assert lots[0].startswith("FinancialYear,BuyDate,SellDate")
    assert lots[1].startswith("2020-21,2010-06-01,2020-06-01")
    fy_rows = summ.read_text().splitlines()
    assert fy_rows[1] == "2020-21,0.00,6976.05,0.00,1451.02"
    assert "Est. LTCG tax" in capsys.readouterr().out
