"""Generate the labelled evaluation fixtures described in Phase 1.5.

Run from the Coding folder with the backend environment active:
    python evaluation/generate_fixtures.py

Outputs (always the same, because the random seed is fixed):
    fixtures/quality_records.csv    – service records with seeded quality issues
    fixtures/quality_records.xlsx   – the same rows as an Excel workbook
    fixtures/numeric_anomalies.csv  – normal measurements plus injected extreme values
    ground_truth/ground_truth.csv   – one row per expected issue (NEVER upload this)
    samples/invalid/*               – broken files for demonstrating upload errors
"""

import csv
import json
import random
from pathlib import Path

from openpyxl import Workbook

ROOT = Path(__file__).resolve().parent
FIXTURES = ROOT / "fixtures"
GROUND_TRUTH = ROOT / "ground_truth"
INVALID = ROOT / "samples" / "invalid"
SEED = 20261129

COLUMNS = ["record_id", "category", "quantity", "unit_price", "total", "event_date"]
CATEGORIES = ["repair", "install", "inspection", "maintenance"]


def clean_records(rng: random.Random, count: int = 50) -> list[dict]:
    rows = []
    for i in range(1, count + 1):
        quantity = rng.randint(1, 10)
        unit_price = float(rng.choice([20, 25, 30, 35, 40]))
        rows.append(
            {
                "record_id": f"R{i:03d}",
                "category": rng.choice(CATEGORIES),
                "quantity": str(quantity),
                "unit_price": f"{unit_price:.2f}",
                "total": f"{quantity * unit_price:.2f}",
                "event_date": f"2026-03-{(i % 28) + 1:02d}",
            }
        )
    return rows


def seed_quality_issues(rows: list[dict]) -> list[dict]:
    """Insert one clear case per supported check. Returns the ground-truth labels."""
    labels = []

    def label(record_id, issue_type, column, value, check):
        labels.append(
            {
                "fixture_name": "quality_records",
                "record_id": record_id,
                "issue_type": issue_type,
                "column_name": column,
                "expected_value": value,
                "expected_check": check,
            }
        )

    by_id = {row["record_id"]: row for row in rows}

    by_id["R007"]["category"] = ""  # completeness
    label("R007", "missing_required", "category", "", "completeness.required")

    duplicate = dict(by_id["R011"])  # uniqueness: repeated record_id, different values
    duplicate["category"] = "inspection" if duplicate["category"] != "inspection" else "repair"
    rows.insert(rows.index(by_id["R012"]), duplicate)
    label("R011", "duplicate_key", "record_id", "R011", "uniqueness.key")

    by_id["R020"]["quantity"] = "5000"  # validity: out of range (allowed 0–1000)
    by_id["R020"]["total"] = f"{5000 * float(by_id['R020']['unit_price']):.2f}"
    label("R020", "out_of_range", "quantity", "5000", "validity.range")

    by_id["R025"]["event_date"] = "2026-13-45"  # validity: impossible date
    label("R025", "invalid_date", "event_date", "2026-13-45", "validity.date")

    expected = int(by_id["R030"]["quantity"]) * float(by_id["R030"]["unit_price"])
    by_id["R030"]["total"] = f"{expected + 24:.2f}"  # consistency: wrong total
    label("R030", "inconsistent_total", "total", by_id["R030"]["total"], "consistency.product")

    return labels


def numeric_anomalies(rng: random.Random) -> tuple[list[dict], list[dict]]:
    rows, labels = [], []
    injected = {13: 412.0, 27: -95.0, 41: 380.5}
    for i in range(1, 61):
        value = injected.get(i, round(rng.gauss(100, 8), 2))
        rows.append({"record_id": f"M{i:03d}", "measurement": f"{value:.2f}"})
        if i in injected:
            labels.append(
                {
                    "fixture_name": "numeric_anomalies",
                    "record_id": f"M{i:03d}",
                    "issue_type": "injected_anomaly",
                    "column_name": "measurement",
                    "expected_value": f"{value:.2f}",
                    "expected_check": "anomaly.iqr",
                }
            )
    return rows, labels


# ---------------------------------------------------------------- messy_customers (A3)

CUSTOMER_COLUMNS = ["customer_id", "name", "city", "signup_date", "amount"]
FIRST_NAMES = ["Aigul", "Bakyt", "Chyngyz", "Dina", "Emil", "Farida", "Gulnara", "Hamid", "Iskender", "Jamila"]
LAST_NAMES = ["Asanov", "Bekova", "Kasymov", "Toktogulova", "Usenov"]
CITIES = ["Bishkek", "Bishkek", "Bishkek", "Osh", "Osh", "Karakol", "Naryn"]  # Bishkek is the most common


def messy_customers() -> tuple[list[dict], list[dict]]:
    """A file with formatting problems only: spaces, spelling variants, date formats,
    empty rows and two bad amounts. Its own random generator, so the other fixtures
    stay byte-for-byte the same."""
    rng = random.Random(SEED + 1)
    rows = []
    for i in range(1, 41):
        rows.append(
            {
                "customer_id": f"C{i:03d}",
                "name": f"{FIRST_NAMES[i % 10]} {LAST_NAMES[i % 5]}",
                "city": CITIES[rng.randrange(len(CITIES))],
                "signup_date": f"2026-{rng.randint(1, 3):02d}-{rng.randint(10, 28):02d}",
                "amount": f"{rng.randint(10, 500)}.{rng.choice(['0', '5'])}",
            }
        )
    for index in (4, 11):  # leading / trailing spaces
        rows[index]["name"] = f"  {rows[index]['name']}" if index == 4 else f"{rows[index]['name']}  "
    rows[19]["name"] = rows[19]["name"].replace(" ", "   ")  # repeated inner spaces
    rows[2]["city"], rows[8]["city"], rows[13]["city"] = "bishkek", "BISHKEK", "osh"
    for index, day in zip((5, 15, 25, 35), ("05", "12", "21", "28")):
        rows[index]["signup_date"] = f"{day}.01.2026"  # DD.MM.YYYY
    for index in (9, 29):
        rows[index]["signup_date"] = "2026/02/06"  # YYYY/MM/DD
    rows[7]["amount"] = "12,5"  # decimal comma
    rows[24]["amount"] = "abc"  # not a number
    empty = {column: "" for column in CUSTOMER_COLUMNS}
    rows.insert(17, dict(empty))  # file rows 18 and 34 are fully empty
    rows.insert(33, dict(empty))
    labels = [
        {"rule_id": "empty_rows", "columns": CUSTOMER_COLUMNS},
        {"rule_id": "stray_whitespace", "columns": ["name"]},
        {"rule_id": "spelling_variants", "columns": ["city"]},
        {"rule_id": "mixed_date_formats", "columns": ["signup_date"]},
        {"rule_id": "wrong_type", "columns": ["amount"]},
    ]
    return rows, labels


def write_csv(path: Path, rows: list[dict], columns: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def write_xlsx(path: Path, rows: list[dict], columns: list[str]) -> None:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "records"
    sheet.append(columns)
    for row in rows:
        sheet.append([row[column] if row[column] != "" else None for column in columns])
    workbook.save(path)


def write_invalid_samples() -> None:
    INVALID.mkdir(parents=True, exist_ok=True)
    (INVALID / "empty.csv").write_bytes(b"")
    (INVALID / "header_only.csv").write_text("record_id,category,quantity\n", encoding="utf-8")
    (INVALID / "malformed.csv").write_text("a,b\n1,2\n3,4,5,6\n", encoding="utf-8")
    (INVALID / "duplicate_columns.csv").write_text("id,id\n1,2\n", encoding="utf-8")
    (INVALID / "not_really_excel.xlsx").write_text("a,b\n1,2\n", encoding="utf-8")
    (INVALID / "notes.txt").write_text("not a dataset\n", encoding="utf-8")


def main() -> None:
    rng = random.Random(SEED)
    records = clean_records(rng)
    record_labels = seed_quality_issues(records)
    write_csv(FIXTURES / "quality_records.csv", records, COLUMNS)
    write_xlsx(FIXTURES / "quality_records.xlsx", records, COLUMNS)

    measurements, anomaly_labels = numeric_anomalies(rng)
    write_csv(FIXTURES / "numeric_anomalies.csv", measurements, ["record_id", "measurement"])

    labels = record_labels + anomaly_labels
    write_csv(GROUND_TRUTH / "ground_truth.csv", labels, list(labels[0]))
    write_invalid_samples()

    customers, customer_labels = messy_customers()
    write_csv(FIXTURES / "messy_customers.csv", customers, CUSTOMER_COLUMNS)
    (GROUND_TRUTH / "recommendations_messy_customers.json").write_text(
        json.dumps(customer_labels, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    quality_expected = [
        {"rule_id": "invalid_date", "columns": ["event_date"]},
        {"rule_id": "duplicate_key", "columns": ["record_id"]},
        {"rule_id": "missing_required", "columns": ["category"]},
        {"rule_id": "out_of_range", "columns": ["quantity"]},
        {"rule_id": "inconsistent_total", "columns": ["total"]},
        {"rule_id": "anomaly_review", "columns": ["total"]},
    ]
    (GROUND_TRUTH / "recommendations_quality_records.json").write_text(
        json.dumps(quality_expected, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    print(f"Wrote {len(records)} records, {len(measurements)} measurements, {len(labels)} labels.")


if __name__ == "__main__":
    main()
