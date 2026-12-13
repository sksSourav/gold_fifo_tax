# Gold FIFO Tax Calculator 🇮🇳

Calculates **capital gains on physical gold in India** using **FIFO lot matching**,
with the correct **holding-period and tax regime for each sale date** and
**CII indexation** where it still applies. Output is a per-lot match ledger and a
per-financial-year summary ready to transfer to ITR Schedule CG.

> Not tax advice. Figures are estimates. Verify with a qualified tax professional before filing.

## Install

```bash
pip install gold-fifo-tax
```

From source:

```bash
git clone <this repo> && cd gold_fifo_tax
pip install -e ".[dev]"
pytest
```

No third-party runtime dependencies (pure standard library).

## Usage

```bash
gold-fifo transactions.csv                  # writes matched_output.csv and fy_summary.csv
gold-fifo transactions.csv -o lots.csv -s fy.csv
gold-fifo transactions.csv custom_cii.csv   # optional CII table override
```

Python:

```python
from gold_fifo_tax import compute

matches, summaries, warnings = compute("transactions.csv")
for s in summaries:
    print(s.financial_year, s.stcg, s.ltcg_indexed, s.ltcg_flat, s.estimated_ltcg_tax)
```

## Input format

| Column      | Meaning                                                                 |
|-------------|-------------------------------------------------------------------------|
| `Date`      | `dd/mm/yyyy`, `dd-mm-yyyy`, `yyyy-mm-dd`, `1-Feb-2024` (dd/mm is assumed for slashes) |
| `Type`      | `B` / `BUY` or `S` / `SELL`                                            |
| `Quantity`  | Grams, positive                                                         |
| `TotalCost` | **Buy:** total cost incl. making charges, GST, and other purchase costs. **Sell:** net sale proceeds after selling expenses. |

Values with commas must be quoted (`"96,000"`). Rows with unquoted commas are rejected.
See [`examples/sample_transactions.csv`](examples/sample_transactions.csv).

## Output

**`matched_output.csv`**: one row per (sale × purchase-lot) match, in FIFO order.

| Column | Meaning |
|---|---|
| FinancialYear | FY of the sale, e.g. `2024-25` |
| BuyDate, SellDate, QtyMatched | Lot and matched grams |
| BuyRate, SellRate | Per-gram cost and price |
| HoldingMonths | Complete calendar months held |
| GainType | `LTCG` or `STCG` |
| Regime | `pre-23-Jul-2024` or `post-23-Jul-2024` |
| Indexed | `Y` if CII indexation was applied |
| SaleValue, Cost, IndexedCost, CapitalGain | Amounts in ₹ (2 dp) |

**`fy_summary.csv`**: per financial year: `STCG` (net, slab-taxed), `LTCG_20pct_Indexed`,
`LTCG_12.5pct_NoIndexation`, and `EstimatedLTCGTax` (includes 4% cess, excludes surcharge).

## Tax rules modelled

Rules apply by **sale (transfer) date**. A purchase's holding period is measured to the sale date.

| Sale date | Long-term if held | LTCG rate | Indexation |
|---|---|---|---|
| before 23 Jul 2024 | more than **36** months | 20% | Yes (CII of purchase FY vs sale FY) |
| on or after 23 Jul 2024 | more than **24** months | 12.5% | No |

- Short-term gains are taxed at your slab rate. The tool reports them but does not compute slab tax.
- Losses are netted within each category. Carry-forward, and STCG-loss set-off against LTCG, are not modelled.
- Purchases before 1 Apr 2001 use CII base 100. The "FMV on 1 Apr 2001" rule is **not** applied. A warning is printed.
- The built-in CII table covers FY 2001-02 to 2024-25 and is enough for any sale before 23 Jul 2024. It is in [`gold_fifo_tax/cii.py`](gold_fifo_tax/cii.py). Check it against the CBDT notifications. Override with `cii_csv` (columns `Year`, `CII`).

Not covered: gold ETFs and funds, Sovereign Gold Bonds, and other listed instruments, which have different holding periods and rates. Surcharge and the new/old regime slab interaction are not computed.

## Matching guarantees

- **Chronological FIFO.** Sales consume the oldest lots held on the sale date.
- **No look-ahead.** A sale never matches a purchase made after it.
- **Same-day buys** are available to same-day sales.
- **Oversell is an error**, not a silent truncation.

## Project layout

```
gold_fifo_tax/
  core.py     CSV loading, FIFO engine, FY summaries
  rules.py    Regime dates, holding periods, LTCG tax
  cii.py      CII table and financial-year helpers
  report.py   CSV and console output
  cli.py      `gold-fifo` entry point
tests/test_fifo.py
examples/sample_transactions.csv
```

## Disclaimer

Provided as-is, without warranty. Tax rules change; this tool reflects the rules described above as of its release. You are responsible for your filings.

## License

See [LICENSE](LICENSE).
