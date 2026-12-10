import csv
import importlib.util
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("generator", ROOT / "scripts" / "generate_csv.py")
generator = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(generator)


def test_generation_includes_two_day_window(tmp_path, monkeypatch):
    mock = generator.fetch_mock(ROOT / "tests" / "mock_upstox.json")

    template_copy = tmp_path / "template.csv"
    template_copy.write_bytes(generator.TEMPLATE.read_bytes())
    monkeypatch.setattr(generator, "TEMPLATE", template_copy)
    monkeypatch.setattr(generator, "OUTPUT_DIR", tmp_path)
    monkeypatch.setattr(generator, "METADATA", tmp_path / "latest.json")

    today = generator.date(2026, 12, 10)
    count, output_path, _valid, _flagged = generator.generate(mock, today=today)

    assert count == 3
    assert output_path.name == "NSE_CM_security_10122026.csv"

    with output_path.open("r", encoding="utf-8", newline="") as file:
        output_rows = list(csv.reader(file))
    assert len(output_rows) == 4


def test_listing_filter_includes_minus_two_through_plus_two():
    ipos = []
    for offset in range(-3, 4):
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

    assert [ipo["id"] for ipo in eligible] == ["-2", "-1", "0", "1", "2"]
