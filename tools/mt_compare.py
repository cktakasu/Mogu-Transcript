"""Compare matched, offline speed trials. Only synthetic fixture logs are supported."""
import argparse
import json
from pathlib import Path
from statistics import median, quantiles

from tools.captions import review
from tools.fastmt import FILES
from tools.quality import blind

MODELS = ("fugu", "fugu-prices", *FILES)
OPTIONS = dict(interval_ms=600, silence_ms=600, extended_ms=1000, early=True, rolling=True)


def load_text(run):
    def fmt(values):
        return "/".join(f"{x:.2f}" for x in values) if values else "—"

    return fmt(run["before"]) + " → " + fmt(run["after"])


def sentence_stats(data):
    rows = blind(data)
    if data["seconds"].keys() != rows.keys() or data["mode"] != "sentence":
        raise ValueError("Incomplete or mismatched corpus")
    durations = list(data["seconds"].values())
    return dict(median_ms=round(median(durations) * 1000),
                p95_ms=round(quantiles(durations, n=20, method="inclusive")[-1] * 1000),
                missing=sum(not r["ja"].strip() for r in rows.values()),
                warnings=sum(bool(review(r["english"], r["ja"])) for r in rows.values()),
                load=load_text(data))


def audio_stats(run, sample):
    rows = run["rows"]
    expected = {"correction": 3, "long": 6}[sample]
    if [r["number"] for r in rows] != list(range(1, expected + 1)):
        raise ValueError("Unexpected audio fixture")
    times = [r["final_ms"] for r in rows]
    return dict(complete=sum(t is not None for t in times),
                within_2s=sum(t is not None and t <= 2000 for t in times),
                load=load_text(run),
                timings=[(r["first_ms"], r["final_ms"]) for r in rows])


def compare(folder, key, prices_beam=4):
    result = {}
    for label in ("1", "2", "correction", "long"):
        data = json.loads((folder / f"{key}-{label}.json").read_text(encoding="utf8"))
        beam = prices_beam if key == "fugu-prices" else 1
        # Prior latency logs predate beam selection. Their sole Fugu setting was 4.
        legacy_beam = 4 if key.startswith("fugu") else 1
        if data["model"] != key or data.get("beam", legacy_beam) != beam:
            raise ValueError("Wrong model or beam")
        if label.isdigit():
            if data["threads"] != 1:
                raise ValueError("Wrong thread count")
            result[label] = sentence_stats(data)
        else:
            if (data["sample"] != label or data["mt_threads"] != 1 or data.get("final_model")
                    or data["options"] not in (OPTIONS, dict(OPTIONS, protect=True)) or len(data["runs"]) != 2):
                raise ValueError("Mismatched audio settings")
            result[label] = [audio_stats(run, label) for run in data["runs"]]
    runs = result["correction"] + result["long"]
    timings = [pair for run in runs for pair in run["timings"]]
    first, final = zip(*timings)
    # Do not improve the median by silently dropping a failed or missing output.
    result["summary"] = dict(
        count=len(timings), within_2s=sum(run["within_2s"] for run in runs),
        median_first_ms=median(first) if None not in first else None,
        median_final_ms=median(final) if None not in final else None,
        worst_final_ms=max(final) if None not in final else None,
    )
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--models", choices=MODELS, nargs="+", default=MODELS)
    parser.add_argument("--prices-beam", type=int, choices=(1, 4), default=4)
    args = parser.parse_args()
    for key in args.models:
        print(json.dumps({key: compare(args.folder, key, args.prices_beam)}, ensure_ascii=False))
