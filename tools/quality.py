"""Offline bilingual review of synthetic test data. Never use meeting transcripts."""

import argparse
import csv
import hashlib
import json
import os
import platform
from time import perf_counter
from pathlib import Path

from tools.business import ROOT, cases
from tools.captions import review
from tools.translate import translator, peak_bytes
from tools import mt_trial

IDENTITY = ["id", "context", "english", "key", "ja", "trial"]
RATINGS = ["meaning", "context_ok", "natural", "critical", "reason"]


def corpus():
    rows = {}
    for i, case in enumerate(cases(), 1):
        rows[f"B{i:02}"] = ("", case["english"], case["key"])
    with (ROOT / "translation-context.tsv").open(encoding="utf-8-sig") as f:
        for case in csv.DictReader(f, delimiter="\t"):
            key = "C" + case["id"]
            if key in rows or not case["完成英文"].startswith(case["途中英文"]):
                raise ValueError(key)
            rows[key] = (case["前文"], case["完成英文"], case["確認点"])
    return rows


def digest(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def run(path, model, beam, threads, context=False, record_failures=False):
    os.environ["HF_HUB_OFFLINE"] = "1"
    if path.exists():
        raise FileExistsError(path)
    if context and model not in ("hymt2", "hymt2-q8", "hymt2-7b"):
        raise ValueError("Context mode requires Hy-MT2")
    if (model in mt_trial.ARTIFACTS or model.startswith("qwen")) and beam != 1:
        raise ValueError("Greedy decoding requires beam 1")
    loadavg = getattr(os, "getloadavg", lambda: None)
    data = {"model": model, "beam": beam, "threads": threads, "os": platform.platform(),
            "mode": "context" if context else "sentence", "before": loadavg(),
            "items": {}, "seconds": {}}
    start = perf_counter()
    if model in mt_trial.ARTIFACTS:
        data["sha256"] = mt_trial.ARTIFACTS[model][1]
        translate = mt_trial.load(model, threads)
    else:
        translate = translator(model, beam, threads)
    data["load_s"] = perf_counter() - start
    for k, v in corpus().items():
        start = perf_counter()
        try:
            ja = translate(v[1], v[0]) if context else translate(v[1])
        except ValueError as exc:
            if not record_failures or str(exc) != "Incomplete translation":
                raise
            data.setdefault("incomplete", []).append(k)
            ja = ""
        data["seconds"][k] = perf_counter() - start
        data["items"][k] = [*v, ja]
    data.update(after=loadavg(), peak_bytes=peak_bytes())
    with path.open("x", encoding="utf8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def blind(data):
    expected = corpus()
    items = data["items"]
    if items.keys() != expected.keys():
        raise ValueError("Missing or unknown cases")
    token = digest(data)
    rows = {}
    for key, source in expected.items():
        values = items[key]
        if len(values) != 4 or tuple(values[:3]) != source or not isinstance(values[3], str):
            raise ValueError("Source changed: " + key)
        rows[key] = dict(zip(IDENTITY, [key, *values, token], strict=True))
    return rows


def sheet(rows, path):
    with path.open("x", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, IDENTITY + RATINGS)
        writer.writeheader()
        writer.writerows(rows.values())


def read_scores(rows, path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames != IDENTITY + RATINGS:
            raise ValueError("Wrong columns")
        ratings = {}
        for r in reader:
            key = r["id"]
            if (key in ratings or key not in rows or None in r or None in r.values()
                    or any(r[k] != rows[key][k] for k in IDENTITY)):
                raise ValueError(f"Wrong row: {key}")
            if (r["natural"] not in list("12345")
                    or any(r[k] not in ("0", "1") for k in ("meaning", "context_ok", "critical"))):
                raise ValueError("Incomplete rating: " + key)
            wrong = r["meaning"] == "0" or r["context_ok"] == "0"
            if not r["ja"].strip() and r["critical"] != "1":
                raise ValueError("Missing translation: " + key)
            if r["critical"] == "1" and not wrong:
                raise ValueError("Contradictory rating: " + key)
            if (wrong or int(r["natural"]) <= 2) and not r["reason"].strip():
                raise ValueError("Explain error: " + key)
            ratings[key] = tuple(int(r[k]) for k in RATINGS[:-1])
    if ratings.keys() != rows.keys():
        raise ValueError("Incomplete review")
    return ratings


def report(rows, paths):
    if paths[0].samefile(paths[1]):
        raise ValueError("Two independent reviews required")
    a, b = [read_scores(rows, path) for path in paths]
    result = {"disagreements": [k for k in rows if a[k] != b[k]]}
    cues = {"開始合図", "終了合図"}
    for group, keys in {
        "business": list(rows)[:30],
        "audio_reference": [k for k in list(rows)[30:46] if rows[k]["key"] not in cues],
        "markers": [k for k in rows if rows[k]["key"] in cues],
        "context": list(rows)[46:],
    }.items():
        result[group] = {
            "n": len(keys),
            "meaning_both": sum(a[k][0] and b[k][0] for k in keys),
            "context_both": sum(a[k][1] and b[k][1] for k in keys),
            "natural_4_plus_both": sum(min(a[k][2], b[k][2]) >= 4 for k in keys),
            "natural_2_or_less": [k for k in keys if min(a[k][2], b[k][2]) <= 2],
            "critical_either": [k for k in keys if a[k][3] or b[k][3]],
        }
    result["critical_without_warning"] = [
        k for k, r in rows.items() if (a[k][3] or b[k][3]) and not review(r["english"], r["ja"])
    ]
    return result


def exposure(events, ready_ms, stop_ms):
    """Human-coded visible states from speech onset (ms). Include held text."""
    if not all(type(x) is int for x in (ready_ms, stop_ms)) or not 0 <= ready_ms < stop_ms:
        raise ValueError("Invalid decision window")
    previous, state, stable = 0, "blank", None
    wrong = blank = total_wrong = 0
    for i, (at, new) in enumerate(events):
        if (type(at) is not int or not 0 <= at < stop_ms
                or i and at <= events[i - 1][0]
                or new not in ("wrong", "blank", "partial", "correct")):
            raise ValueError("Invalid event")
    for at, new in events + [[stop_ms, "end"]]:
        duration = max(0, at - max(previous, ready_ms))
        if state == "wrong":
            total_wrong += at - previous
            wrong += duration
        if state == "blank":
            blank += duration
        if new != "end":
            if new != "correct":
                stable = None
            elif state != "correct":
                stable = max(ready_ms, at)
        previous, state = at, new
    return dict(wrong_ms=total_wrong, wrong_after_ready_ms=wrong, blank_after_ready_ms=blank,
                stable_delay_ms=None if stable is None else stable - ready_ms)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    for action in ("run", "sheet", "score", "timing"):
        p = sub.add_parser(action)
        p.add_argument("file", type=Path)
        if action == "run":
            p.add_argument("--model", required=True, choices=[*mt_trial.ARTIFACTS, "fugu-prices", "qwen35", "opus", "m2m", "qwen", "fugu"])
            p.add_argument("--beam", type=int, choices=range(1, 9), default=1)
            p.add_argument("--record-failures", action="store_true")
            p.add_argument("--context", action="store_true")
            p.add_argument("--threads", type=int, choices=range(1, 9), default=4)
        elif action in ("sheet", "score"):
            p.add_argument("reviews", type=Path, nargs=1 if action == "sheet" else 2)
    args = parser.parse_args()
    if args.action == "run":
        if args.model.startswith("qwen") and args.beam != 1:
            parser.error("Qwen requires beam 1")
        return run(args.file, args.model, args.beam, args.threads, args.context, args.record_failures)
    data = json.loads(args.file.read_text(encoding="utf-8-sig"))
    if args.action == "timing":
        print(json.dumps(exposure(**data)))
    elif args.action == "sheet":
        sheet(blind(data), args.reviews[0])
    else:
        print(json.dumps(report(blind(data), args.reviews), indent=2))


if __name__ == "__main__":
    main()
