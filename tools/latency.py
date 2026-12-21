"""Time the live pipeline with bundled synthetic audio only. No device input."""
import argparse
import json
import os
import platform
import time
from pathlib import Path
from threading import Lock

from tools import fastmt
from tools.live import blocks, prepare_drafts, stream, translation_profile
from tools.nano import FRAME, RATE, LOCAL, WEIGHTS, load_nano, read, references
from tools.translate import translator, verify


def reading_times(rows, start_ms):
    """Keep topic, partial translation, model output and reading time distinct."""
    first_at = first_kind = phrase_at = dwell = first_text = None
    engine_at = None
    for row in rows:
        translation = row["japanese"].strip()
        preview = row.get("reading_preview", "").strip()
        partial = bool(preview and row.get("preview_kind") == "partial_mt")
        if engine_at is None and (translation or partial):
            engine_at = row["at_ms"]
        text = translation or preview
        if text and first_at is None:
            first_at = row["at_ms"]
            first_kind = "translation" if translation else row["preview_kind"]
            first_text = text
        if first_at is not None and dwell is None and text != first_text:
            dwell = round(row["at_ms"] - first_at)
        if phrase_at is None and (translation or partial or (preview and row["preview_kind"] == "phrase")):
            phrase_at = row["at_ms"]
    return dict(first_engine_ms=None if engine_at is None else round(engine_at - start_ms),
                first_visible_ms=None if first_at is None else round(first_at - start_ms),
                first_visible_kind=first_kind, first_read_ms=dwell,
                first_phrase_ms=None if phrase_at is None else round(phrase_at - start_ms))


def summarize(events, refs):
    """Match voice onsets to reference windows. Do not guess across split/merged turns."""
    result = []
    captions = [e for e in events if e["stage"] == "caption"]
    for number, start, end, english in refs:
        rows = [r for r in captions if start * 1000 - 100 <= r["start_ms"] < end * 1000]
        groups = {r["group"] for r in rows}
        item = dict(number=number, english=english, start_ms=round(start * 1000),
                    end_ms=round(end * 1000), first_ms=None, final_ms=None)
        result.append(item)
        if len(groups) != 1:
            item["error"] = "split" if groups else "missing"
            continue
        item["group"] = rows[0]["group"]
        item.update(reading_times(rows, start * 1000))
        first = next((r for r in rows if r["japanese"].strip()), None)
        if first:
            item["first_text"] = first["japanese"]
            item["first_ms"] = round(first["at_ms"] - start * 1000)
        last = rows[-1]
        if last["closed"] and last["japanese"].strip():
            item["final_ms"] = round(last["at_ms"] - end * 1000)
            # Exact text stability is measurable, but says nothing about correctness.
            stable = last
            for row in reversed(rows[:-1]):
                if row["japanese"] != last["japanese"]:
                    break
                stable = row
            item["stable_text_ms_from_end"] = round(stable["at_ms"] - end * 1000)
            item["japanese"] = last["japanese"]
            item["flags"] = last["flags"]
        else:
            if last["closed"] and last["flags"]:
                item.update(error="withheld", flags=last["flags"],
                            decision_ms=round(last["at_ms"] - end * 1000))
            else:
                item["error"] = "unfinished or failed"
    return result


def measure(pcm, refs, decode, translate, **options):
    events = []
    lock = Lock()
    load = getattr(os, "getloadavg", lambda: None)
    before = load()
    start = time.perf_counter()

    def trace(stage, group, update, **fields):
        with lock:
            events.append(dict(stage=stage, group=group, update=update,
                               at_ms=round((time.perf_counter()-start)*1000, 3), **fields))

    def send(kind, **row):
        if kind == "caption":
            trace(kind, **row)

    def source():
        for i, block in enumerate(blocks(pcm), 1):
            time.sleep(max(0, start + i * FRAME / RATE - time.perf_counter()))
            yield block

    stream(source(), decode, translate, send, trace=trace, **options)
    stages = {}
    for e in events:
        stages.setdefault((e["group"], e["update"]), {})[e["stage"]] = e["at_ms"]
    jobs = []
    for (group, update), stamps in stages.items():
        job = dict(group=group, update=update)
        for name in ("asr", "mt"):
            for suffix, a, b in (("wait", "queue", "start"), ("run", "start", "end")):
                left, right = stamps.get(name+"_"+a), stamps.get(name+"_"+b)
                if left is not None and right is not None:
                    job[f"{name}_{suffix}_ms"] = round(right-left, 3)
        jobs.append(job)
    return dict(before=before, after=load(), rows=summarize(events, refs), jobs=jobs, events=events)


def render_summary(report):
    if not report["complete"] or report["unrendered"]:
        raise ValueError("Incomplete render log")
    sample = report["source"]
    if sample not in ("correction", "caption", "long"):
        raise ValueError("Synthetic fixtures only")
    events = []
    for entry in report["frames"]:
        if entry["render_ms"] < entry["receive_ms"]:
            raise ValueError("Invalid render time")
        events.append(dict(stage="caption", at_ms=entry["render_ms"], **entry["frame"]))
    return summarize(events, references(sample, len(read(sample))))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--model", choices=[*fastmt.FILES, "qwen", "fugu", "fugu-prices", "qwen35"])
    parser.add_argument("--early", action="store_true")
    parser.add_argument("--rolling", action="store_true")
    parser.add_argument("--retranslate", action="store_true", help="Use evolving FuguMT drafts")
    parser.add_argument("--fugu-beam", type=int, choices=(1, 4))
    parser.add_argument("--threads", type=int, choices=range(1, 9))
    parser.add_argument("--mt-threads", type=int, choices=range(1, 9))
    parser.add_argument("--final-model", choices=["hymt2", "translategemma"])
    parser.add_argument("--interval-ms", type=int, choices=(400, 600, 800))
    parser.add_argument("--silence-ms", type=int, choices=(400, 600))
    parser.add_argument("--extended-ms", type=int, choices=(800, 1000), default=1000)
    parser.add_argument("--sample", choices=["correction", "caption", "long"], default="correction")
    parser.add_argument("--render-log", type=Path, help="Summarize a WPF fixture log instead of running models")
    args = parser.parse_args()
    translation_profile(parser, args)
    if args.output.exists():
        parser.error("Choose a new output file")
    if args.render_log:
        report = json.loads(args.render_log.read_text(encoding="utf-8-sig"))
        result = dict(model=report["model"], sample=report["source"],
                      threads=report.get("threads"),
                      final_model=report.get("final_model"), fugu_beam=report.get("fugu_beam"),
                      mt_threads=report.get("mt_threads"),
                      options={k: report.get(k) for k in ("interval_ms", "silence_ms", "extended_ms", "early", "rolling", "retranslate")},
                      origin=report["origin"], rows=render_summary(report))
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("x", encoding="utf8") as f:
            json.dump(result, f, ensure_ascii=False, indent=2)
        return
    os.environ["HF_HUB_OFFLINE"] = "1"
    import torch
    torch.set_num_threads(args.threads)
    torch.set_num_interop_threads(1)
    verify(LOCAL / "model.safetensors", WEIGHTS)
    pcm = read(args.sample)
    refs = references(args.sample, len(pcm))
    decode, _ = load_nano()
    beam = args.fugu_beam if args.model.startswith("fugu") else 1
    translate = translator(args.model, beam, args.mt_threads or 4, careful=args.retranslate)
    options = dict(interval_ms=args.interval_ms, silence_ms=args.silence_ms, extended_ms=args.extended_ms)
    options["early"] = args.early or args.rolling
    options["rolling"] = args.rolling
    options["protect"] = True
    if args.retranslate:
        options["retranslate"] = True
        options["onset_ms"] = prepare_drafts(decode, translate, args)
    final_translate = None
    if args.final_model:
        from tools.mt_trial import load
        final_translate = load(args.final_model, args.mt_threads or 4)
    result = dict(threads=args.threads, beam=beam, mt_threads=args.mt_threads or 4, final_model=args.final_model, options=options, os=platform.platform(), model=args.model, sample=args.sample,
                  runs=[measure(pcm, refs, decode, translate, final_translate=final_translate, **options) for _ in range(2)])
    args.output.parent.mkdir(exist_ok=True, parents=True)
    with args.output.open("x", encoding="utf8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
