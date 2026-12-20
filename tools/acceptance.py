"""Create and score offline Windows observation sheets. No transcript logging."""

import argparse
import csv
import hashlib
import math
from pathlib import Path
from statistics import median

from tools.business import cases

FIELDS = [
    "number",
    "category",
    "first_s",
    "end_s",
    "updates_s",
    "critical",
    "mismatch",
    "overwrite",
    "A",
    "B",
    "C",
]


def reserve_token(path):
    if path is None:
        return {}
    data = path.read_bytes()
    reader = csv.DictReader(data.decode("utf-8-sig").splitlines(), delimiter="\t")
    rows = list(reader)
    expected = cases()
    if (reader.fieldnames != ["category", "english", "key"]
            or [r["category"] for r in rows] != [r["category"] for r in expected[:30]]
            or any(None in r or not (r["english"] or "").strip()
                   or not (r["key"] or "").strip() for r in rows)
            or len({r["english"] for r in rows}) != 30
            or {r["english"] for r in rows} & {r["english"] for r in expected}):
        raise ValueError("Invalid reserve set")
    return {"set_sha256": hashlib.sha256(data).hexdigest()}


def template(path, reserve=None):
    token = reserve_token(reserve)
    with path.open("x", encoding="utf-8-sig", newline="") as out:
        writer = csv.writer(out)
        writer.writerow(FIELDS + list(token))
        for n, row in enumerate(cases()[:30], 1):
            writer.writerow([n, row["category"]] + [""] * (len(FIELDS) - 2) + list(token.values()))


def score(rows, reserve=None):
    token = reserve_token(reserve)
    if any(r.get("set_sha256") != token.get("set_sha256") for r in rows):
        raise ValueError("Wrong reserve set")
    expected = [(str(n), r["category"]) for n, r in enumerate(cases()[:30], 1)]
    if [(r["number"], r["category"]) for r in rows] != expected:
        raise ValueError("Expected all 30 cases in order")

    def seconds(value):
        if value == "NA":
            return math.inf
        number = float(value)
        if not math.isfinite(number) or number < 0:
            raise ValueError("Invalid latency")
        return number

    def total(key):
        if any(row[key] not in ("0", "1") for row in rows):
            raise ValueError("Missing or invalid observation: " + key)
        return sum(int(r[key]) for r in rows)

    result = {
        key: sum(seconds(r[key]) <= 2 for r in rows) for key in ("first_s", "end_s")
    }
    intervals = [seconds(v) for r in rows for v in r["updates_s"].split(";")]
    result["interval"] = median(intervals)
    for key in FIELDS[5:]:
        result[key] = total(key)
    result["pass_sheet"] = (
        min(result["first_s"], result["end_s"]) >= 27
        and result["interval"] <= 1
        and not any(result[k] for k in ("critical", "mismatch", "overwrite"))
        and min(result[k] for k in ("A", "B", "C")) >= 24
    )
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["template", "score"])
    parser.add_argument("path", type=Path)
    parser.add_argument("--reserve", type=Path)
    args = parser.parse_args()
    if args.action == "template":
        template(args.path, args.reserve)
    else:
        with args.path.open(encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            if reader.fieldnames != FIELDS + list(reserve_token(args.reserve)):
                raise ValueError("Wrong form")
            print(score(list(reader), args.reserve))
