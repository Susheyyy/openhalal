"""Compare Python and JavaScript screening results on shared cases and optional extra lists."""

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "python"))
from openhalal import RULES, check


NODE = """
const { createChecker } = require('./js/engine.js');
const { rules, cases } = JSON.parse(require('fs').readFileSync(0, 'utf8'));
const { check } = createChecker(rules);
const results = cases.map(({ ingredients = '', labels, additives, tags }) => {
  const { verdict, reasons } = check(ingredients, { labels, additives, tags });
  return [verdict, reasons.map(r => [r.found, r.rule])];
});
process.stdout.write(JSON.stringify(results));
"""


def compare(cases):
    # Send the same rules to Node even when the JS package hasn't been built.
    process = subprocess.run(
        ["node", "-e", NODE], cwd=ROOT, check=True, encoding="utf-8",
        input=json.dumps({"rules": RULES, "cases": cases}), stdout=subprocess.PIPE,
    )
    results = json.loads(process.stdout)
    if len(results) != len(cases):
        raise ValueError(f"Expected {len(cases)} JavaScript results, received {len(results)}")

    differences = 0
    for case, (verdict, pairs) in zip(cases, results):
        result = check(case.get("ingredients", ""), labels=case.get("labels", []),
                       additives=case.get("additives", []), tags=case.get("tags", []))
        python = result.verdict, sorted((r.found, r.rule) for r in result.reasons)
        javascript = verdict, sorted((found, rule) for found, rule in pairs)
        if python != javascript:
            differences += 1
            print(f"{case['name']} (verdict, [(found, rule)])")
            print(f"  Python:     {python}")
            print(f"  JavaScript: {javascript}")

    print(f"Compared {len(cases)} cases: {differences} mismatches.")
    return int(differences != 0)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", type=Path, metavar="FILE",
                        help="also check a UTF-8 file with one ingredient list per line")
    args = parser.parse_args()
    try:
        cases = json.loads((ROOT / "tests/cases.json").read_text(encoding="utf-8"))
        if args.inputs:
            with args.inputs.open(encoding="utf-8-sig") as source:
                for number, line in enumerate(source, 1):
                    cases.append({"name": f"{args.inputs}:{number}", "ingredients": line.rstrip("\n")})
        return compare(cases)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
