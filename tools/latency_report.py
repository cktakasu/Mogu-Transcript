"""Report timing and workload, without printing caption text."""
import argparse
import json
import statistics
from collections import Counter
from pathlib import Path


def draft_changes(events, *, include_preview=False):
    """Measure visible revisions, excluding blank, repeated and final frames."""
    latest = {}
    gaps = []
    withdrawals = 0
    for frame in events:
        if frame["stage"] != "caption" or frame["final"]:
            continue
        group = frame["group"]
        text = frame["japanese"].strip()
        if not text and include_preview:
            text = frame.get("reading_preview", "").strip()
        if not text:
            if latest.pop(group, None):
                withdrawals += 1
            continue
        previous = latest.get(group)
        if previous and previous[0] == text:
            continue
        if previous:
            gaps.append(round(frame["at_ms"] - previous[1]))
        latest[group] = (text, frame["at_ms"])
    return dict(draft_groups=len({e["group"] for e in events
                                  if e["stage"] == "caption" and not e["final"]
                                  and (e["japanese"].strip() or (include_preview and e.get("reading_preview", "").strip()))}),
                draft_withdrawals=withdrawals, revision_gaps_ms=gaps)


def metrics(run):
    counts = Counter(event["stage"] for event in run["events"])
    result = {k: counts[k] for k in ("window", "whole", "unaligned", "reuse_clause",
                                      "asr_skipped", "mt_deferred", "mt_start")}
    for stage in ("asr_wait", "asr_run", "mt_wait", "mt_run"):
        key = stage + "_ms"
        values = [job[key] for job in run["jobs"] if key in job]
        result[stage + "_p95_ms"] = (
            round(statistics.quantiles(values, n=20, method="inclusive")[-1])
            if len(values) > 1 else None
        )
    result.update(draft_changes(run["events"]))
    visible = draft_changes(run["events"], include_preview=True)
    result["visible_withdrawals"] = visible["draft_withdrawals"]
    result["visible_revision_gaps_ms"] = visible["revision_gaps_ms"]
    holds = {e["group"]: e["at_ms"] for e in run["events"] if e["stage"] == "business_hold"}
    result["business_holds"] = len(holds)
    result["hold_ms"] = {
        e["group"]: round(e["at_ms"] - holds[e["group"]])
        for e in run["events"] if e.get("closed") and e["group"] in holds
    }
    result["withheld_finals"] = sum(row.get("error") == "withheld" for row in run["rows"])
    result["within_1s"] = {
        k: sum(row.get(k) is not None and 0 <= row[k] <= 1000 for row in run["rows"])
        for k in ("first_visible_ms", "first_engine_ms", "first_ms")
    }
    result["total"] = len(run["rows"])
    result["load"] = [run["before"], run["after"]]
    result["utterances"] = [
        {key: row.get(key) for key in ("number", "first_visible_ms", "first_visible_kind",
                                      "first_phrase_ms", "first_read_ms", "first_engine_ms", "first_ms", "final_ms",
                                      "stable_text_ms_from_end", "decision_ms", "error")}
        for row in run["rows"]
    ]
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reports", type=Path, nargs="+")
    args = parser.parse_args()
    for path in args.reports:
        report = json.loads(path.read_text(encoding="utf8"))
        if not report.get("runs"):
            parser.error("Expected a generated latency report, not a render log")
        for n, run in enumerate(report["runs"], 1):
            print(json.dumps(dict(path=str(path), run=n, **metrics(run)), ensure_ascii=False))
