"""Report timing and workload, without printing caption text."""
import argparse
import json
import statistics
from collections import Counter
from pathlib import Path


def distribution(values):
    """Milliseconds. Missing observations count against the one-second target."""
    valid = [v for v in values if v is not None and v >= 0]
    hits = sum(v <= 1000 for v in valid)
    p95 = (statistics.quantiles(valid, n=20, method="inclusive")[-1]
           if len(valid) > 1 else None)
    return dict(total=len(values), measured=len(valid), within_1s=hits,
                percent=round(100 * hits / len(values), 2) if values else None,
                median=statistics.median(valid) if valid else None,
                p95=round(p95, 3) if p95 is not None else None,
                maximum=max(valid, default=None))


def aggregate(runs):
    """Pool individual utterances, never medians. Exclude final draft transitions."""
    rows = [row for run in runs for row in run["rows"]]
    result = {key: distribution([row.get(key) for row in rows])
              for key in ("first_visible_ms", "first_engine_ms", "first_ms", "final_ms")}
    drafts = [draft_changes(run["events"], include_preview=True) for run in runs]
    gaps = [ms for item in drafts for ms in item["revision_gaps_ms"]]
    result["visible_revision_ms"] = distribution(gaps)
    result["under_500ms"] = sum(ms < 500 for ms in gaps)
    result["withdrawals"] = sum(item["draft_withdrawals"] for item in drafts)
    result["errors"] = dict(Counter(row["error"] for row in rows if row.get("error")))
    return result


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
    parser.add_argument("--aggregate", action="store_true", help="Pool runs with matching settings")
    args = parser.parse_args()
    runs = []
    profile = None
    for path in args.reports:
        report = json.loads(path.read_text(encoding="utf8"))
        if not report.get("runs"):
            parser.error("Expected a generated latency report, not a render log")
        if args.aggregate:
            current = [report.get(k) for k in ("model", "final_model", "threads", "mt_threads",
                                               "beam", "options", "os")]
            if profile is not None and profile != current:
                parser.error("Cannot pool different settings")
            profile = current
            runs.extend(report["runs"])
            continue
        for n, run in enumerate(report["runs"], 1):
            print(json.dumps(dict(path=str(path), run=n, **metrics(run)), ensure_ascii=False))
    if args.aggregate:
        print(json.dumps(aggregate(runs), ensure_ascii=False, indent=2))
