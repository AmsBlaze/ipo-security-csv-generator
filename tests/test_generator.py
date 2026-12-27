import csv
import importlib.util
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("generator", ROOT / "scripts" / "generate_csv.py")
generator = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(generator)


def test_generation_includes_recent_closed_and_listed_ipos(tmp_path, monkeypatch):
    mock = generator.fetch_mock(ROOT / "tests" / "mock_upstox.json")

    template_copy = tmp_path / "template.csv"
    template_copy.write_bytes(generator.TEMPLATE.read_bytes())
    monkeypatch.setattr(generator, "TEMPLATE", template_copy)
    monkeypatch.setattr(generator, "OUTPUT_DIR", tmp_path)
    monkeypatch.setattr(generator, "METADATA", tmp_path / "latest.json")

    today = generator.date(2026, 12, 10)
    count, output_path, _valid, _flagged = generator.generate(mock, today=today)

    assert count == 5
    assert output_path.name == "NSE_CM_security_10122026.csv"

    with output_path.open("r", encoding="utf-8", newline="") as file:
        output_rows = list(csv.reader(file))
    assert len(output_rows) == 6


def test_listing_filter_includes_minus_thirty_through_plus_thirty():
    ipos = []
    for offset in (-31, -30, 0, 30, 31):
        listing_date = generator.date(2026, 12, 10) + generator.timedelta(days=offset)
        ipos.append({
            "id": str(offset),
            "name": f"Offset {offset}",
            "timeline": {"listing_date": listing_date.isoformat()},
        })

    eligible = generator.filter_ipos_for_generation(
        ipos,
        today=generator.date(2026, 12, 10),
    )

    assert [ipo["id"] for ipo in eligible] == ["-30", "0", "30"]


def test_no_eligible_ipos_writes_fresh_empty_output(tmp_path, monkeypatch):
    template_copy = tmp_path / "template.csv"
    template_copy.write_bytes(generator.TEMPLATE.read_bytes())
    monkeypatch.setattr(generator, "TEMPLATE", template_copy)
    monkeypatch.setattr(generator, "OUTPUT_DIR", tmp_path)
    monkeypatch.setattr(generator, "METADATA", tmp_path / "latest.json")

    count, output_path, _valid, _flagged = generator.generate(
        [{
            "id": "old-ipo",
            "symbol": "OLD",
            "name": "Old IPO",
            "status": "listed",
            "isin": "INE000000006",
            "timeline": {"listing_date": "2026-11-01"},
        }],
        today=generator.date(2026, 12, 10),
    )

    assert count == 0
    assert output_path.name == "NSE_CM_security_10122026.csv"
    with output_path.open("r", encoding="utf-8", newline="") as file:
        assert len(list(csv.reader(file))) == 1
    metadata = generator.json.loads((tmp_path / "latest.json").read_text(encoding="utf-8"))
    assert metadata["ipo_count"] == 0
    assert metadata["complete_ipos"] == []


def test_dedupe_prefers_most_advanced_status():
    ipos = [
        {"id": "shared", "status": "open", "symbol": "S", "isin": "I"},
        {"id": "shared", "status": "listed", "symbol": "S", "isin": "I"},
    ]

    assert generator.normalize_and_dedupe(ipos)[0]["status"] == "listed"
