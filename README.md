# IPO Security CSV Generator

A GitHub Actions + GitHub Pages project that fetches open and upcoming IPOs from Upstox and generates an NSE-security-master-shaped CSV.

## Listing-date window

The CSV includes IPOs whose listing dates fall from **2 calendar days before today through 2 calendar days after today**, inclusive:

- 2 days ago
- yesterday
- today
- tomorrow
- 2 days from today

Dates use **Asia/Kolkata**. No eligible IPO means no new CSV or metadata is written.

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
