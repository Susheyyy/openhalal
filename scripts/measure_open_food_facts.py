
"""Measure OpenHalal results against an Open Food Facts export."""

import argparse
import csv
import gzip
import json
import sys
import time
from collections import Counter, defaultdict
from contextlib import nullcontext
from pathlib import Path
sys.path.insert(
    0,
    str(Path(__file__).resolve().parents[1] / "python"),
)

_max_field_size = sys.maxsize
while True:
    try:
        csv.field_size_limit(_max_field_size)
        break
    except OverflowError:
        _max_field_size //= 10
from openhalal import RULES, VERDICTS, check


def open_export(path):
    """Open a plain or gzip-compressed TSV export."""
    path = Path(path)

    if path.suffix.lower() == ".gz":
        return gzip.open(path, "rt", encoding="utf-8-sig", newline="")

    return path.open("r", encoding="utf-8-sig", newline="")


def parse_tags(value):
    """Convert an OFF comma-separated tag field into a clean list."""
    if not value:
        return []

    return [tag.strip() for tag in value.split(",") if tag.strip()]


def is_halal_label(labels):
    """Check whether OFF labels include a halal-related label."""
    recognised = {label.lower() for label in RULES["halal_labels"]}

    return any(
        label.lower() in recognised
        or (
            "halal" in label.lower().split(":")[-1]
            and not label.lower().split(":")[-1].startswith("not-")
        )
        for label in labels
    )



def analyze_export(path, limit=None, flagged_output=None):
    """Analyze an OFF export one product at a time."""

    country_counts = defaultdict(Counter)
    doubtful_words = Counter()
    doubtful_rules = Counter()

    products_processed = 0
    products_without_country = 0
    halal_flagged_count = 0
    start_time = time.perf_counter()

    flagged_path = Path(flagged_output) if flagged_output else None

    if flagged_path and flagged_path.resolve() == Path(path).resolve():
        raise ValueError("Flagged output must not overwrite the input dataset")

    output_context = (
        flagged_path.open("w", encoding="utf-8")
        if flagged_path
        else nullcontext(None)
    )

    with open_export(path) as file, output_context as flagged_file:
        reader = csv.DictReader(
    file,
    delimiter="\t",
    quoting=csv.QUOTE_NONE,
)

        required_columns = {
            "code",
            "product_name",
            "ingredients_text",
            "countries_tags",
            "labels_tags",
            "additives_tags",
            "ingredients_tags",
        }

        missing = required_columns - set(reader.fieldnames or [])

        if missing:
            raise ValueError(
                "Missing required OFF columns: "
                + ", ".join(sorted(missing))
            )

        for row in reader:
            if limit is not None and products_processed >= limit:
                break

            products_processed += 1

            ingredients = row.get("ingredients_text", "") or ""
            labels = parse_tags(row.get("labels_tags", ""))
            additives = parse_tags(row.get("additives_tags", ""))
            tags = parse_tags(row.get("ingredients_tags", ""))

            if (
                not ingredients.strip()
                and not additives
                and not tags
                and not is_halal_label(labels)
            ):
                verdict = "unknown"
                reasons = []
            else:
                result = check(
                    ingredients,
                    labels=labels,
                    additives=additives,
                    tags=tags,
                )
                verdict = result.verdict
                reasons = result.reasons

            countries = parse_tags(row.get("countries_tags", ""))

            if not countries:
                products_without_country += 1
            for country in set(countries):
                if country == "en:world":
                    continue

                country_counts[country][verdict] += 1

            if verdict == "doubtful":
                for reason in reasons:
                    if reason.level == "doubtful":
                        doubtful_words[reason.found] += 1
                        doubtful_rules[reason.rule] += 1

            if verdict == "haram" and is_halal_label(labels):
                haram_reasons = [
                    reason for reason in reasons
                    if reason.level == "haram"
                ]

                flagged_product = {
                    "code": row.get("code", ""),
                    "product_name": row.get("product_name", ""),
                    "countries": countries,
                    "ingredients": ingredients,
                    "matched": list(dict.fromkeys(
                        reason.found for reason in haram_reasons
                    )),
                    "rules": list(dict.fromkeys(
                        reason.rule for reason in haram_reasons
                    )),
                }

                halal_flagged_count += 1

                if flagged_file:
                    flagged_file.write(
                        json.dumps(flagged_product, ensure_ascii=False) + "\n"
                    )

            if products_processed % 10000 == 0:
                elapsed = time.perf_counter() - start_time
                speed = products_processed / elapsed if elapsed else 0

                print(
                    f"Processed {products_processed:,} products | "
                    f"{speed:,.0f} products/sec",
                    file=sys.stderr,
                    flush=True,
                )

    country_report = {}

    for country, counts in sorted(country_counts.items()):
        total = sum(counts.values())

        country_report[country] = {
            "total": total,
            "verdicts": {
                item: {
                    "count": counts[item],
                    "percentage": round(counts[item] * 100 / total, 2),
                }
                for item in VERDICTS
            },
        }

    return {
        "products_processed": products_processed,
        "products_without_country": products_without_country,
        "countries": country_report,
        "doubtful_words": doubtful_words.most_common(),
        "doubtful_rules": doubtful_rules.most_common(),
        "halal_labelled_but_haram_count": halal_flagged_count,
        "halal_labelled_but_haram_file": (
            str(flagged_path) if flagged_path else None
        ),
    }
def main():
    parser = argparse.ArgumentParser(
        description="Measure OpenHalal against an Open Food Facts TSV export."
    )
    parser.add_argument(
        "input",
        type=Path,
        help="Path to the Open Food Facts TSV or TSV.GZ export",
    )

    parser.add_argument(
        "--limit",
        type=int,
        help="Maximum number of products to process",
    )

    parser.add_argument(
        "--output",
        type=Path,
        help="Optional path for the JSON summary report",
    )

    parser.add_argument(
        "--flagged-output",
        type=Path,
        help="Optional JSONL output for halal-labelled products flagged as haram",
    )

    args = parser.parse_args()

    if args.limit is not None and args.limit < 0:
        parser.error("--limit must be zero or greater")

    try:
        report = analyze_export(
            args.input,
            limit=args.limit,
            flagged_output=args.flagged_output,
        )
    except (OSError, UnicodeError, csv.Error, ValueError) as error:
        parser.error(str(error))

    output = json.dumps(report, ensure_ascii=False, indent=2)

    if args.output:
        args.output.write_text(output + "\n", encoding="utf-8")
        print(f"Report saved to {args.output}")
    else:
        print(output)


if __name__ == "__main__":
    main()
