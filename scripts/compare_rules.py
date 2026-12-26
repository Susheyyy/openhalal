"""Compare two OpenHalal rule files on shared cases and optional extra ingredient lists."""

import argparse
from collections import Counter
import json
from pathlib import Path
import re
import runpy
import shutil
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]


def load_checker(path):
    # The engine compiles its neighbouring rules.json at import time. Give each
    # version its own module globals without replacing any working-tree files.
    with TemporaryDirectory() as directory:
        engine = Path(directory) / "engine.py"
        shutil.copyfile(ROOT / "python/openhalal/__init__.py", engine)
        shutil.copyfile(path, engine.with_name("rules.json"))
        try:
            return runpy.run_path(str(engine))["check"]
        except (ValueError, KeyError, TypeError, AttributeError, re.error) as error:
            raise ValueError(f"{path}: invalid rules ({error})") from error


def cases(inputs):
    yield from json.loads((ROOT / "tests/cases.json").read_text(encoding="utf-8"))
    if inputs:
        with inputs.open(encoding="utf-8-sig") as source:
            for number, line in enumerate(source, 1):
                yield {"name": f"{inputs}:{number}", "ingredients": line.rstrip("\n")}


def screen(check, case):
    result = check(case.get("ingredients", ""), labels=case.get("labels", []),
                   additives=case.get("additives", []), tags=case.get("tags", []))
    return result.verdict, Counter((r.found, r.rule) for r in result.reasons)


def compare(old_check, new_check, inputs):
    changes = []
    verdict_changes = 0
    for case in cases(inputs):
        old, before = screen(old_check, case)
        new, after = screen(new_check, case)
        if old == new and before == after:
            continue
        if old != new:
            verdict_changes += 1
        changes.append({
            "name": case["name"],
            "old": old,
            "new": new,
            "review": old in ("haram", "doubtful") and new == "no_forbidden",
            "added": sorted((after - before).elements()),
            "removed": sorted((before - after).elements()),
        })
    changes.sort(key=lambda change: not change["review"])
    return {"verdict_changes": verdict_changes, "changes": changes}


def print_report(report):
    print(f"Verdicts changed: {report['verdict_changes']}")
    for change in report["changes"]:
        flag = "[REVIEW] " if change["review"] else ""
        print(f"{flag}{change['name']}: {change['old']} -> {change['new']}")
        for action in ("added", "removed"):
            for found, rule in change[action]:
                print(f"  {action}: {found!r} ({rule})")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("old_rules", type=Path)
    parser.add_argument("new_rules", type=Path)
    parser.add_argument("--inputs", type=Path, metavar="FILE",
                        help="also check a UTF-8 file with one ingredient list per line")
    parser.add_argument("--json", action="store_true", help="print the report as JSON")
    args = parser.parse_args()
    try:
        report = compare(load_checker(args.old_rules), load_checker(args.new_rules), args.inputs)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print_report(report)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
