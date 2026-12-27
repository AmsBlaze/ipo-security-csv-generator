#!/usr/bin/env python3
"""Generate an NSE-shaped IPO security CSV for eligible IPOs."""

from __future__ import annotations

import argparse
import csv
import json
import os
import secrets
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import NoReturn
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = ROOT / "template" / "NSE_CM_security_template.csv"
OUTPUT_DIR = ROOT / "output"
METADATA = OUTPUT_DIR / "latest.json"
UPSTOX_URL = "https://api.upstox.com/v2/ipos"
STATUSES = ("open", "closed", "upcoming")
REQUIRED_REPLACEMENTS = ("FinInstrmId", "TckrSymb", "FinInstrmNm", "ISIN")
REQUIRED_IPO_FIELDS = ("symbol", "name", "isin")
IST = ZoneInfo("Asia/Kolkata")


def fail(message: str) -> NoReturn:
    print(f"ERROR: {message}", file=sys.stderr)
    raise SystemExit(1)


def load_template() -> tuple[list[str], list[str]]:
    if not TEMPLATE.exists():
        fail(f"Template not found: {TEMPLATE}")
    with TEMPLATE.open("r", encoding="utf-8-sig", newline="") as file:
        rows = list(csv.reader(file))
    if len(rows) < 2:
        fail("Template CSV must contain a header and at least one data row.")
    header, template_row = rows[0], rows[1]
    if len(header) != len(template_row):
        fail(f"Template header has {len(header)} columns but row 2 has {len(template_row)} columns.")
    missing = [column for column in REQUIRED_REPLACEMENTS if column not in header]
    if missing:
        fail("Template is missing required columns: " + ", ".join(missing))
    return header, template_row


def make_request(url: str, token: str) -> urllib.request.Request:
    return urllib.request.Request(url, headers={
        "Accept": "application/json",
        "Authorization": f"Bearer {token}",
        "User-Agent": "IPO-Security-CSV-Generator/1.0",
    }, method="GET")


def fetch_page(token: str, status: str, page: int) -> dict:
    query = urllib.parse.urlencode({"status": status, "page_number": page, "records": 30})
    url = f"{UPSTOX_URL}?{query}"
    try:
        with urllib.request.urlopen(make_request(url, token), timeout=30) as response:
            body = response.read().decode("utf-8")
            if response.status != 200:
                fail(f"Upstox returned HTTP {response.status}: {body[:500]}")
            return json.loads(body)
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        fail(f"Upstox request failed for status={status}, page={page}. HTTP {exc.code}: {body[:500]}")
    except urllib.error.URLError as exc:
        fail(f"Upstox request failed for status={status}, page={page}: {exc.reason}")
    except json.JSONDecodeError as exc:
        fail(f"Upstox returned invalid JSON for status={status}, page={page}: {exc}")


def fetch_ipo_details(token: str, ipo_id: str) -> dict:
    encoded_id = urllib.parse.quote(str(ipo_id), safe="")
    try:
        with urllib.request.urlopen(make_request(f"{UPSTOX_URL}/{encoded_id}", token), timeout=30) as response:
            payload = json.loads(response.read().decode("utf-8"))
            if payload.get("status") not in (None, "success"):
                return {}
            data = payload.get("data")
            return data if isinstance(data, dict) else {}
    except Exception as exc:
        print(f"WARNING: Could not fetch details for IPO {ipo_id}: {exc}")
        return {}


def get_bidding_date(ipo: dict, field: str) -> date | None:
    timeline = ipo.get("timeline") or {}
    bidding_date = next((
        value for value in (
            timeline.get(field),
            ipo.get(field),
        ) if value
    ), None)
    if not bidding_date:
        return None
    try:
        return date.fromisoformat(str(bidding_date).strip())
    except ValueError:
        return None


def filter_ipos_for_generation(ipos: list[dict], today: date | None = None) -> list[dict]:
    """Include IPOs bidding within the next or previous seven days, inclusive."""
    if today is None:
        today = datetime.now(IST).date()
    earliest_end_date = today - timedelta(days=7)
    latest_start_date = today + timedelta(days=7)
    eligible: list[dict] = []
    for ipo in ipos:
        bidding_start_date = get_bidding_date(ipo, "bidding_start_date")
        bidding_end_date = get_bidding_date(ipo, "bidding_end_date")
        if (
            (bidding_start_date and today <= bidding_start_date <= latest_start_date)
            or (bidding_end_date and earliest_end_date <= bidding_end_date <= today)
        ):
            eligible.append(ipo)
            print(
                f"ELIGIBLE IPO: {ipo.get('name') or ipo.get('id')} | "
                f"Bidding start: {bidding_start_date} | Bidding end: {bidding_end_date}"
            )
        elif bidding_start_date is None and bidding_end_date is None:
            print(f"FLAGGED / SKIPPED: {ipo.get('name') or ipo.get('id')}: missing or invalid bidding dates.")
    return eligible


def get_missing_fields(ipo: dict) -> list[str]:
    return [field for field in REQUIRED_IPO_FIELDS if not str(ipo.get(field) or "").strip()]


def enrich_missing_fields(token: str, ipos: list[dict]) -> tuple[list[dict], list[dict]]:
    valid_ipos: list[dict] = []
    flagged_ipos: list[dict] = []
    details_cache: dict[str, dict] = {}
    for ipo in ipos:
        ipo_copy = dict(ipo)
        if (
            get_missing_fields(ipo_copy)
            or any(
                get_bidding_date(ipo_copy, field) is None
                for field in ("bidding_start_date", "bidding_end_date")
            )
        ):
            ipo_id = str(ipo_copy.get("id") or "").strip()
            if ipo_id:
                if ipo_id not in details_cache:
                    print(f"Fetching details for incomplete IPO: {ipo_id}")
                    details_cache[ipo_id] = fetch_ipo_details(token, ipo_id)
                details = details_cache[ipo_id]
                for field in REQUIRED_IPO_FIELDS:
                    if not str(ipo_copy.get(field) or "").strip():
                        detail_value = str(details.get(field) or "").strip()
                        if detail_value:
                            ipo_copy[field] = detail_value
                for field in ("bidding_start_date", "bidding_end_date"):
                    if get_bidding_date(ipo_copy, field) is None:
                        detail_date = get_bidding_date(details, field)
                        if detail_date:
                            timeline = dict(ipo_copy.get("timeline") or {})
                            timeline[field] = detail_date.isoformat()
                            ipo_copy["timeline"] = timeline
        missing = get_missing_fields(ipo_copy)
        if missing:
            flagged_ipos.append({"id": str(ipo_copy.get("id") or ""), "name": str(ipo_copy.get("name") or ""), "status": str(ipo_copy.get("status") or "").lower(), "missing_fields": missing})
            print(f"FLAGGED / SKIPPED: {ipo_copy.get('name') or ipo_copy.get('id')} missing {', '.join(missing)}")
            continue
        valid_ipos.append(ipo_copy)
    return valid_ipos, flagged_ipos


def fetch_all_real(token: str) -> list[dict]:
    if not token.strip():
        fail("UPSTOX_ACCESS_TOKEN is empty.")
    all_ipos: list[dict] = []
    for status in STATUSES:
        page, total_pages = 1, 1
        while page <= total_pages:
            payload = fetch_page(token, status, page)
            if payload.get("status") not in (None, "success"):
                fail(f"Upstox API reported an error: {payload}")
            records = payload.get("data") or []
            if not isinstance(records, list):
                fail("Unexpected Upstox response: `data` is not a list.")
            all_ipos.extend(records)
            page_info = ((payload.get("meta_data") or {}).get("page") or {})
            total_pages = int(page_info.get("total_pages") or 1)
            print(f"Fetched {len(records)} IPOs: status={status}, page={page}/{total_pages}")
            page += 1
    return all_ipos


def fetch_mock(path: Path) -> list[dict]:
    if not path.exists():
        fail(f"Mock file not found: {path}")
    with path.open("r", encoding="utf-8") as file:
        payload = json.load(file)
    if isinstance(payload, list):
        return payload
    records: list[dict] = []
    for status in STATUSES:
        records.extend(payload.get(status, []))
    return records


def normalize_and_dedupe(ipos: list[dict]) -> list[dict]:
    """Keep supported IPO statuses, preferring open over upcoming over closed."""
    priority = {"open": 0, "upcoming": 1, "closed": 2}
    selected: dict[str, dict] = {}
    for ipo in ipos:
        status = str(ipo.get("status") or "").lower()
        if status not in STATUSES:
            continue
        ipo_id = str(ipo.get("id") or "").strip()
        key = (ipo_id or f"{ipo.get('symbol', '')}|{ipo.get('isin', '')}|{ipo.get('name', '')}").strip()
        if not key:
            print("FLAGGED / SKIPPED: IPO record has no usable identifier.")
            continue
        existing = selected.get(key)
        if existing is None or priority[status] < priority[str(existing.get("status") or "").lower()]:
            selected[key] = ipo
    return list(selected.values())


def build_fin_instrm_name(ipo: dict) -> str:
    name = str(ipo.get("name") or "").strip()
    if name.upper().endswith(" IPO"):
        name = name[:-4].strip()
    return name


def generate_unique_ids(count: int) -> list[str]:
    if count > 900_000:
        fail("Cannot generate enough unique 6-digit IDs.")
    values: set[int] = set()
    while len(values) < count:
        values.add(secrets.randbelow(900_000) + 100_000)
    return [str(value) for value in values]


def get_output_filename(today: date | None = None) -> str:
    india_now = datetime.now(IST)
    date_string = (today or india_now.date()).strftime("%d%m%Y")
    return f"NSE_CM_security_{date_string}.csv"


def generate(ipos: list[dict], token: str | None = None, today: date | None = None) -> tuple[int, Path, list[dict], list[dict]]:
    header, template_row = load_template()
    ipos = normalize_and_dedupe(ipos)
    if token:
        valid_ipos, flagged_ipos = enrich_missing_fields(token, ipos)
    else:
        valid_ipos, flagged_ipos = [], []
        for ipo in ipos:
            missing = get_missing_fields(ipo)
            if missing:
                flagged_ipos.append({"id": str(ipo.get("id") or ""), "name": str(ipo.get("name") or ""), "status": str(ipo.get("status") or "").lower(), "missing_fields": missing})
            else:
                valid_ipos.append(ipo)

    valid_ipos = filter_ipos_for_generation(valid_ipos, today=today)
    if not valid_ipos:
        print("No IPOs have bidding dates within the previous or next seven days.")
        print("Skipping CSV generation. Previous CSV and metadata will be preserved.")
        return 0, Path(""), [], flagged_ipos

    indices = {column: header.index(column) for column in REQUIRED_REPLACEMENTS}
    instrument_ids = generate_unique_ids(len(valid_ipos))
    rows: list[list[str]] = []
    complete_ipos: list[dict] = []

    for ipo, instrument_id in zip(valid_ipos, instrument_ids):
        symbol = str(ipo.get("symbol") or "").strip()
        isin = str(ipo.get("isin") or "").strip()
        fin_instrm_name = build_fin_instrm_name(ipo)
        missing_fields = [name for name, value in (("symbol", symbol), ("isin", isin), ("FinInstrmNm", fin_instrm_name)) if not value]
        if missing_fields:
            print(f"FLAGGED / SKIPPED: {ipo.get('name', '<unknown>')} missing {', '.join(missing_fields)}")
            flagged_ipos.append({"id": str(ipo.get("id") or ""), "name": str(ipo.get("name") or ""), "status": str(ipo.get("status") or "").lower(), "missing_fields": missing_fields})
            continue
        row = template_row.copy()
        row[indices["FinInstrmId"]] = instrument_id
        row[indices["TckrSymb"]] = symbol
        row[indices["FinInstrmNm"]] = fin_instrm_name
        row[indices["ISIN"]] = isin
        rows.append(row)
        complete_ipos.append({"ipo_name": str(ipo.get("name") or "").strip(), "status": str(ipo.get("status") or "").strip().lower(), "symbol": symbol, "instrument_name": fin_instrm_name, "isin": isin})

    if not rows:
        print("No complete IPOs are available for CSV generation.")
        return 0, Path(""), [], flagged_ipos

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    india_today = today or datetime.now(IST).date()
    output_filename = get_output_filename(india_today)
    output_path = OUTPUT_DIR / output_filename
    with output_path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(header)
        writer.writerows(rows)

    india_now = datetime.now(IST)
    metadata = {
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "generated_ist": india_now.isoformat(),
        "generated_date_ddmmyyyy": india_now.strftime("%d/%m/%Y"),
        "filename": output_filename,
        "csv_filename": output_filename,
        "ipo_count": len(rows),
        "skipped_count": len(flagged_ipos),
        "open_count": sum(1 for ipo in complete_ipos if ipo["status"] == "open"),
        "upcoming_count": sum(1 for ipo in complete_ipos if ipo["status"] == "upcoming"),
        "closed_count": sum(1 for ipo in complete_ipos if ipo["status"] == "closed"),
        "complete_ipos": complete_ipos,
        "statuses": list(STATUSES),
        "template": TEMPLATE.name,
        "replaced_columns": list(REQUIRED_REPLACEMENTS),
        "skipped_ipos": flagged_ipos,
    }
    METADATA.parent.mkdir(parents=True, exist_ok=True)
    with METADATA.open("w", encoding="utf-8") as file:
        json.dump(metadata, file, indent=2, ensure_ascii=False)
    return len(rows), output_path, valid_ipos, flagged_ipos


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate an NSE security-master-shaped CSV from Upstox IPO data.")
    parser.add_argument("--mock", type=Path, help="Use a local mock Upstox JSON file instead of the real API.")
    parser.add_argument("--today", type=str, help="Override today's IST date (YYYY-MM-DD), mainly for testing.")
    args = parser.parse_args()
    today = None
    if args.today:
        try:
            today = date.fromisoformat(args.today)
        except ValueError:
            fail("--today must be a valid ISO date (YYYY-MM-DD)")

    if args.mock:
        ipos = fetch_mock(args.mock)
        count, output_path, valid_ipos, flagged_ipos = generate(ipos, today=today)
    else:
        token = os.environ.get("UPSTOX_ACCESS_TOKEN", "")
        ipos = fetch_all_real(token)
        count, output_path, valid_ipos, flagged_ipos = generate(ipos, token, today=today)

    print()
    print("==========================================")
    print("IPO SECURITY CSV GENERATION COMPLETE")
    print("==========================================")
    print(f"Generated file : {output_path.name if count > 0 else 'No new CSV generated'}")
    print(f"Generated rows : {count}")
    print(f"Skipped IPOs   : {len(flagged_ipos)}")
    print(f"Open rows      : {sum(1 for ipo in valid_ipos if str(ipo.get('status', '')).lower() == 'open')}")
    print(f"Closed rows    : {sum(1 for ipo in valid_ipos if str(ipo.get('status', '')).lower() == 'closed')}")
    print(f"Upcoming rows  : {sum(1 for ipo in valid_ipos if str(ipo.get('status', '')).lower() == 'upcoming')}")
    print("==========================================")


if __name__ == "__main__":
    main()
