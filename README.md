# IPO Security CSV Generator

A GitHub Actions + GitHub Pages project that fetches open, closed, and upcoming IPOs from Upstox and generates an NSE-security-master-shaped CSV.

## Bidding-date window

The UI and CSV include IPOs when either their bidding start date is **today through 7 calendar days from today**, or their bidding end date is **7 calendar days ago through today**, inclusive:

- today
- next 7 days for bidding start dates
- previous 7 days for bidding end dates

Dates use **Asia/Kolkata**. The generator requests all three supported Upstox statuses (`open`, `closed`, and `upcoming`). No eligible IPO means no new CSV or metadata is written.

## Manual run

```bash
actions: Run "Generate IPO CSV"
python scripts/generate_csv.py
python scripts/generate_csv.py --mock tests/mock_upstox.json --today 2026-12-10
```

## Tests

```bash
python -m pytest tests/test_generator.py -q
```
