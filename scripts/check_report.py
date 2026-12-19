#!/usr/bin/env python3
"""Turn the --report files of check_api.py and check_ui.py into one markdown table.

    python3 scripts/check_api.py --report /tmp/api.jsonl
    python3 scripts/check_ui.py  --report /tmp/ui.jsonl
    python3 scripts/check_report.py /tmp/api.jsonl /tmp/ui.jsonl > docs/STAGE7G-checks.md
"""
import json
import sys


def main(paths):
    rows = [json.loads(line) for path in paths for line in open(path) if line.strip()]
    counts = {k: sum(1 for r in rows if r[1] == k) for k in ("PASS", "FAIL", "NOT RUN")}
    print("# Stage 7g: every check\n")
    print(f"{len(rows)} checks: {counts['PASS']} PASS, {counts['FAIL']} FAIL, {counts['NOT RUN']} NOT RUN. "
          "Made by `scripts/check_api.py` and `scripts/check_ui.py`; run them again to refresh this file.\n")
    print("| Check | Result | Why, if not PASS |\n| --- | --- | --- |")
    for what, result, why in rows:
        print("| %s | %s | %s |" % (what.replace("|", "/"), result, why.replace("|", "/").replace("\n", " ")[:300]))


if __name__ == "__main__":
    main(sys.argv[1:])
