"""Compare translations from reference text alone without loading Nano."""

import argparse
import csv
import json
import os
import platform
from collections import Counter
from pathlib import Path
from time import perf_counter

from tools import fugu
from tools.play import ROOT
from tools.qwen import Q35_SHA, SHA256, SYSTEM
from tools.translate import peak_bytes, translator


def cases():
    with (ROOT / "business.tsv").open(encoding="utf8") as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    if Counter(r["category"] for r in rows) != dict.fromkeys(
        ["数量", "納期", "価格", "否定", "条件"], 6
    ):
        raise ValueError("Expected six distinct examples per category")
    if len({r["english"] for r in rows}) != 30 or not all(
        r["key"] and r["english"] for r in rows
    ):
        raise ValueError("Missing or duplicate case")
    for name in ("caption", "long"):
        with (ROOT / f"EN_{name}_reference.csv").open(encoding="utf-8-sig") as f:
            reader = csv.reader(f)
            next(reader)
            for _, _, _, english, key in reader:
                rows.append({"category": name, "english": english, "key": key})
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--models",
        choices=["opus", "m2m", "qwen", "qwen35", "fugu", "fugu-prices"],
        nargs="+",
        default=["opus", "m2m", "qwen"],
    )
    parser.add_argument("--threads", type=int, choices=range(1, 9), default=4)
    parser.add_argument("--beam", type=int, choices=range(1, 9), default=1)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    if len(set(args.models)) != len(args.models):
        parser.error("duplicate model")
    if {"qwen", "qwen35"}.intersection(args.models) and args.beam != 1:
        parser.error("Qwen uses greedy decoding only")
    os.environ["HF_HUB_OFFLINE"] = "1"
    rows = cases()
    args.output.parent.mkdir(exist_ok=True, parents=True)
    with args.output.open("x", encoding="utf8") as out:

        def log(**record):
            print(json.dumps(record, ensure_ascii=False), file=out, flush=True)

        log(
            kind="environment",
            os=platform.platform(),
            models=args.models,
            beam=args.beam,
            fugu_revision=fugu.REV
            if {"fugu", "fugu-prices"}.intersection(args.models)
            else None,
            qwen_sha=SHA256 if "qwen" in args.models else None,
            qwen35_sha=Q35_SHA if "qwen35" in args.models else None,
            prompt=SYSTEM if {"qwen", "qwen35"}.intersection(args.models) else None,
            threads=args.threads,
        )
        for model in args.models:
            start = perf_counter()
            translate = translator(model, args.beam, args.threads)
            log(kind="load", model=model, seconds=perf_counter() - start)
            for i, row in enumerate(rows, 1):
                start = perf_counter()
                ja = translate(row["english"])
                log(
                    kind="case",
                    model=model,
                    number=i,
                    **row,
                    ja=ja,
                    seconds=perf_counter() - start,
                )
            del translate
        log(kind="complete", peak_rss=peak_bytes())


if __name__ == "__main__":
    main()
