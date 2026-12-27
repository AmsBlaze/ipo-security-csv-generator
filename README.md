# IPO Security CSV Generator

A GitHub Actions + GitHub Pages project that fetches IPOs in open, closed, listed, and upcoming states from Upstox and generates an NSE-security-master-shaped CSV.

## IPO listing window

The CSV includes IPOs whose listing dates fall from **30 calendar days before today through 30 calendar days after today**, inclusive. This includes recently closed and listed IPOs:

- IPOs listed in the past 30 days
- IPOs listing today or within the next 30 days

Dates use **Asia/Kolkata**. If no eligible IPOs are found, the generator writes a new CSV containing only the template header and refreshes metadata with zero IPOs, preventing the site from continuing to show a stale snapshot.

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
