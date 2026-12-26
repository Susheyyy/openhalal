
import csv
import importlib.util
import json
from pathlib import Path

import pytest


SCRIPT = (
    Path(__file__).resolve().parents[2]
    / "scripts"
    / "measure_open_food_facts.py"
)

spec = importlib.util.spec_from_file_location(
    "measure_open_food_facts", SCRIPT
)
measure = importlib.util.module_from_spec(spec)
spec.loader.exec_module(measure)


@pytest.fixture
def sample_export(tmp_path):
    path = tmp_path / "sample.tsv"

    rows = [
        {
            "code": "1001",
            "product_name": "Plain salt",
            "ingredients_text": "salt",
            "countries_tags": "en:france,en:germany,en:world",
            "labels_tags": "",
            "additives_tags": "",
            "ingredients_tags": "",
        },
        {
            "code": "1002",
            "product_name": "Pork sausage",
            "ingredients_text": "pork, salt",
            "countries_tags": "en:france",
            "labels_tags": "en:halal",
            "additives_tags": "",
            "ingredients_tags": "",
        },
        {
            "code": "1003",
            "product_name": "Gelatin sweets",
            "ingredients_text": "sugar, gelatin",
            "countries_tags": "en:germany",
            "labels_tags": "",
            "additives_tags": "",
            "ingredients_tags": "",
        },
        {
            "code": "1004",
            "product_name": "Unknown product",
            "ingredients_text": "",
            "countries_tags": "en:france",
            "labels_tags": "",
            "additives_tags": "",
            "ingredients_tags": "",
        },
    ]

    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(
            file,
            fieldnames=rows[0].keys(),
            delimiter="\t",
        )
        writer.writeheader()
        writer.writerows(rows)

    return path


def test_country_verdict_statistics(sample_export):
    report = measure.analyze_export(sample_export)

    assert report["products_processed"] == 4

    france = report["countries"]["en:france"]
    assert france["total"] == 3
    assert france["verdicts"]["no_forbidden"]["count"] == 1
    assert france["verdicts"]["haram"]["count"] == 1
    assert france["verdicts"]["unknown"]["count"] == 1

    germany = report["countries"]["en:germany"]
    assert germany["total"] == 2
    assert germany["verdicts"]["no_forbidden"]["count"] == 1
    assert germany["verdicts"]["doubtful"]["count"] == 1


def test_doubtful_matches_are_counted(sample_export):
    report = measure.analyze_export(sample_export)

    assert report["doubtful_words"]
    assert report["doubtful_rules"]


def test_halal_labelled_haram_products_are_streamed(sample_export, tmp_path):
    flagged_path = tmp_path / "flagged.jsonl"

    report = measure.analyze_export(
        sample_export,
        flagged_output=flagged_path,
    )

    assert report["halal_labelled_but_haram_count"] == 1
    assert report["halal_labelled_but_haram_file"] == str(flagged_path)

    flagged = [
        json.loads(line)
        for line in flagged_path.read_text(encoding="utf-8").splitlines()
    ]

    assert len(flagged) == 1
    assert flagged[0]["code"] == "1002"
    assert flagged[0]["product_name"] == "Pork sausage"
    assert flagged[0]["matched"]


def test_limit_stops_after_requested_rows(sample_export):
    report = measure.analyze_export(sample_export, limit=2)

    assert report["products_processed"] == 2


def test_zero_limit_processes_no_products(sample_export):
    report = measure.analyze_export(sample_export, limit=0)

    assert report["products_processed"] == 0
    assert report["countries"] == {}


def test_missing_columns_are_rejected(tmp_path):
    path = tmp_path / "invalid.tsv"
    path.write_text("code\tproduct_name\n1001\tSample\n", encoding="utf-8")

    with pytest.raises(ValueError, match="Missing required OFF columns"):
        measure.analyze_export(path)


def test_product_name_starting_with_quote_does_not_merge_rows(tmp_path):
    path = tmp_path / "quoted_name.tsv"

    columns = [
        "code",
        "product_name",
        "ingredients_text",
        "countries_tags",
        "labels_tags",
        "additives_tags",
        "ingredients_tags",
    ]

    with path.open("w", encoding="utf-8", newline="") as file:
        file.write("\t".join(columns) + "\n")

        for index in range(5):
            name = '"Organic product' if index == 1 else f"Product {index}"
            values = [
                str(index),
                name,
                "salt",
                "en:france",
                "",
                "",
                "",
            ]
            file.write("\t".join(values) + "\n")

    report = measure.analyze_export(path)

    assert report["products_processed"] == 5
    assert report["countries"]["en:france"]["total"] == 5


def test_fields_larger_than_default_csv_limit_are_supported(tmp_path):
    path = tmp_path / "long_field.tsv"

    long_name = "A" * 140_000

    columns = [
        "code",
        "product_name",
        "ingredients_text",
        "countries_tags",
        "labels_tags",
        "additives_tags",
        "ingredients_tags",
    ]

    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file, delimiter="\t")
        writer.writerow(columns)
        writer.writerow([
            "2001",
            long_name,
            "salt",
            "en:france",
            "",
            "",
            "",
        ])

    report = measure.analyze_export(path)

    assert report["products_processed"] == 1
