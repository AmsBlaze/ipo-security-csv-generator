import csv
import importlib.util
import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("generator", ROOT / "scripts" / "generate_csv.py")
generator = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(generator)


def test_generation_includes_bidding_window(tmp_path, monkeypatch):
    mock = generator.fetch_mock(ROOT / "tests" / "mock_upstox.json")

    template_copy = tmp_path / "template.csv"
    template_copy.write_bytes(generator.TEMPLATE.read_bytes())
    monkeypatch.setattr(generator, "TEMPLATE", template_copy)
    monkeypatch.setattr(generator, "OUTPUT_DIR", tmp_path)
    monkeypatch.setattr(generator, "METADATA", tmp_path / "latest.json")

    today = generator.date(2026, 12, 10)
    count, output_path, _valid, _flagged = generator.generate(mock, today=today)

    assert count == 4
    assert output_path.name == "NSE_CM_security_10122026.csv"

    with output_path.open("r", encoding="utf-8", newline="") as file:
        output_rows = list(csv.reader(file))
    assert len(output_rows) == 5

    metadata = json.loads((tmp_path / "latest.json").read_text())
    assert metadata["closed_count"] == 1
    assert metadata["statuses"] == ["open", "closed", "upcoming"]


def test_bidding_filter_includes_start_next_seven_and_end_previous_seven_days():
    ipos = []
    today = generator.date(2026, 12, 10)
    for offset in range(-8, 9):
        date_value = (today + generator.timedelta(days=offset)).isoformat()
        ipos.append({"id": f"start-{offset}", "timeline": {"bidding_start_date": date_value}})
        ipos.append({"id": f"end-{offset}", "timeline": {"bidding_end_date": date_value}})

    eligible = generator.filter_ipos_for_generation(
        ipos,
        today=today,
    )

    assert {ipo["id"] for ipo in eligible} == {
        *(f"end-{offset}" for offset in range(-7, 1)),
        *(f"start-{offset}" for offset in range(0, 8)),
    }


def test_normalize_and_dedupe_includes_closed_status():
    ipos = [
        {"id": "closed", "status": "closed"},
        {"id": "shared", "status": "closed"},
        {"id": "shared", "status": "open"},
    ]

    assert generator.normalize_and_dedupe(ipos) == [
        {"id": "closed", "status": "closed"},
        {"id": "shared", "status": "open"},
    ]
