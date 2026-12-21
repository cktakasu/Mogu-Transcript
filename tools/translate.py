"""Offline translation comparison and rolling Nano replay on synthetic fixtures."""

import argparse
import hashlib
import json
import os
import platform
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from time import perf_counter as clock

from tools import fastmt, fugu
from tools.amounts import prices
from tools.nano import (
    LOCAL,
    RATE,
    REV,
    WEIGHTS,
    load_nano,
    newest_due,
    read,
    references,
    requests,
)

BASE = LOCAL.parent
OPUS = "Helsinki-NLP/opus-mt-en-jap"
OPUS_REV = "a863894cdd2b80f3bc1c5966734aee9ffec207d1"
SAFE_REV = "26a3b39588a5ed011468de670c1b7c02a535cdee"
M2M = "jncraton/m2m100_418M-ct2-int8"
M2M_REV = "7c1b2620a4e58dacecbd8bf89cfd6da7eb9eb7b0"


def verify(path, expected):
    with path.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != expected:
            raise ValueError(f"Unexpected weights: {path.name}")


def prepare():
    from huggingface_hub import hf_hub_download, snapshot_download

    snapshot_download(
        OPUS,
        revision=OPUS_REV,
        local_dir=BASE / "opus",
        allow_patterns=["*.json", "*.spm"],
    )
    hf_hub_download(
        OPUS, "model.safetensors", revision=SAFE_REV, local_dir=BASE / "opus"
    )
    snapshot_download(M2M, revision=M2M_REV, local_dir=BASE / "m2m")
    verify(
        BASE / "opus" / "model.safetensors",
        "a57ac7eea82c48daa6a98c04a46ed22e503351db75947294df9aa4ad2686c4b5",
    )
    import ctranslate2 as ct

    dest = BASE / "opus-ct2"
    if not dest.exists():
        ct.converters.TransformersConverter(str(BASE / "opus")).convert(
            str(dest), quantization="int8"
        )


def translator(key, beam, threads=4, *, careful=False):
    if key == "translategemma" or key in fastmt.FILES:
        from tools.mt_trial import load

        if beam != 1:
            raise ValueError("GGUF translation requires greedy decoding")
        return load(key, threads)
    if key in ("qwen", "qwen35"):
        from tools.qwen import load

        return load(threads, key)
    normalize = key == "fugu-prices"
    if normalize:
        key = "fugu"
    if key == "fugu":
        fugu.check()
    if key not in ("opus", "m2m", "fugu"):
        raise ValueError("Unknown model")
    import ctranslate2 as ct
    import sentencepiece as sp

    path = BASE / key
    multi = key == "m2m"
    model = ct.Translator(
        str(BASE / "opus-ct2" if key == "opus" else path),
        device="cpu",
        compute_type="int8",
        intra_threads=threads,
    )
    # SentencePiece's native file API can reject Japanese Windows paths.
    def processor(name):
        return sp.SentencePieceProcessor(model_proto=(path / name).read_bytes())

    src = processor("sentencepiece.bpe.model" if multi else "source.spm")
    tgt = src if multi else processor("target.spm")

    def translate(text):
        if not text:
            return ""
        if normalize:
            text = prices(text)
        width = beam
        if careful and key == "fugu":
            from tools.business_guard import RISK
            if RISK.search(text):
                width = max(4, width)
        tokens = src.encode(text, out_type=str) + ["</s>"]
        if multi:
            tokens.insert(0, "__en__")
        result = model.translate_batch(
            [tokens],
            target_prefix=[["__ja__"]] if multi else None,
            beam_size=width,
            max_decoding_length=192,
        )[0].hypotheses[0]
        return tgt.decode(result[1:] if multi else result)

    return translate


def merge(previous, current):
    """Retain the prefix before a unique shared phrase. Reject ambiguous joins."""
    old, new = previous.split(), current.split()

    def clean(tokens):
        return [w.lower().strip(".,?!:;") for w in tokens]

    a, b = clean(old), clean(new)
    for j in range(min(4, len(b) - 3)):
        phrase = b[j : j + 4]
        hits = [
            i for i in range(max(0, len(a) - 28), len(a) - 3) if a[i : i + 4] == phrase
        ]
        if (
            len(hits) == 1
            and sum(b[i : i + 4] == phrase for i in range(len(b) - 3)) == 1
        ):
            i = hits[0]
            if i >= j and len(a) - i <= len(b) - j + 2:
                # Keep original casing and punctuation inside the shared phrase.
                # The new window often capitalizes a mid-sentence word.
                return " ".join(old[: i + 3] + new[j + 3 :])
    return None


def recognize(pcm, decode, events, zero):
    index = 0
    last_group = None
    while index < len(events):
        time.sleep(max(0, events[index][2] / RATE - (clock() - zero)))
        k = newest_due(events, index, clock() - zero)
        group, a, b, final = events[k]
        if group != last_group:
            origin = events[index][1]
            previous = ""
            last_group = group
            update = 0
        start = clock() - zero
        left = max(a, b - 6 * RATE)
        raw = decode(pcm[left:b])
        text = raw if left == origin else merge(previous, raw)
        fallback = text is None
        if fallback:
            text = decode(pcm[origin:b])
        asr = clock() - zero
        update += 1
        yield {
            "group": group,
            "update": update,
            "final": final,
            "request": b / RATE,
            "audio_start": left / RATE,
            "origin": origin / RATE,
            "start": start,
            "asr": asr,
            "skipped": k - index,
            "raw": raw,
            "text": text,
            "fallback": fallback,
        }
        previous = text
        index = k + 1


def pipeline(events, translate, zero, parallel):
    """One translator publishes in order. Only pending partials can be cancelled."""
    last_key = None
    last_ja = ""

    def finish(event):
        nonlocal last_key, last_ja
        start = clock() - zero
        key = (event["group"], event["text"])
        cached = last_key == key
        if not cached:
            last_ja = translate(event["text"])
            last_key = key
        return {
            **event,
            "translation_start": start,
            "stop": clock() - zero,
            "ja": last_ja,
            "cached": cached,
            "cancelled": False,
        }

    if not parallel:
        for event in events:
            yield finish(event)
        return

    pending = deque()

    def collect():
        event, future = pending.popleft()
        if future.cancelled():
            return {
                **event,
                "translation_start": None,
                "stop": None,
                "ja": "",
                "cached": False,
                "cancelled": True,
            }
        return future.result()

    with ThreadPoolExecutor(max_workers=1) as worker:
        for event in events:
            if pending:
                prior, future = pending[-1]
                if prior["group"] == event["group"] and not prior["final"]:
                    future.cancel()
            pending.append((event, worker.submit(finish, event)))
            while pending and pending[0][1].done():
                yield collect()
        while pending:
            yield collect()


def replay(pcm, decode, translate, parallel=False):
    events = list(requests(pcm, step_frames=40, silence_limit=10))
    zero = clock()
    yield from pipeline(recognize(pcm, decode, events, zero), translate, zero, parallel)


def run(args, out):
    os.environ["HF_HUB_OFFLINE"] = "1"
    from importlib.metadata import version

    import numpy as np
    import psutil
    import torch

    torch.set_num_threads(4)
    torch.set_num_interop_threads(1)
    torch.manual_seed(0)
    np.random.seed(0)

    def log(kind, **data):
        print(
            json.dumps({"kind": kind, **data}, ensure_ascii=False), file=out, flush=True
        )

    verify(LOCAL / "model.safetensors", WEIGHTS)
    if not args.asr_only and args.model in ("both", "m2m"):
        verify(
            BASE / "m2m" / "model.bin",
            "d6703dd9f920ff896e45c3d97b490761bed5944937b90bbe6a7245f5652542d4",
        )
    from tools import qwen, mt_trial

    decode, load = load_nano()
    log(
        "environment",
        os=platform.platform(),
        python=platform.python_version(),
        versions={
            key: version(key)
            for key in (
                ["torch", "transformers"]
                if args.asr_only
                else ["torch", "transformers", "llama-cpp-python"]
                if args.model in ("qwen", "qwen35", "translategemma")
                else ["torch", "transformers", "ctranslate2", "sentencepiece"]
            )
        },
        cpu=platform.processor(),
        ram=psutil.virtual_memory().total,
        nano_revision=REV,
        threads=4,
        load=load,
        beam=args.beam,
        parallel=args.parallel,
        asr_only=args.asr_only,
        model=args.model,
        qwen_sha=qwen.artifact(args.model)[3]
        if args.model in ("qwen", "qwen35") and not args.asr_only
        else None,
        trial_sha=mt_trial.ARTIFACTS[args.model][1]
        if args.model in mt_trial.ARTIFACTS and not args.asr_only
        else None,
        fugu_revision=fugu.REV if args.model in ("fugu", "fugu-prices") else None,
        replay_model=None
        if args.asr_only
        else ("m2m" if args.model == "both" else args.model),
        opus=SAFE_REV,
        m2m=M2M_REV,
    )
    clips = {name: read(name) for name in ("correction", "caption", "long")}
    if not args.asr_only:
        pairs = []
        for name in ("caption", "long"):
            pcm = clips[name]
            for n, a, b, ref in references(name, len(pcm)):
                pairs.append(
                    (name, n, ref, decode(pcm[round(a * RATE) : round(b * RATE)]))
                )
        for key in ("opus", "m2m") if args.model == "both" else (args.model,):
            t = clock()
            translate = translator(key, args.beam)
            log("load", model=key, seconds=clock() - t)
            for source in ("reference", "nano"):
                for name, n, ref, hyp in pairs:
                    text = ref if source == "reference" else hyp
                    t = clock()
                    ja = translate(text)
                    log(
                        "pair",
                        model=key,
                        source=source,
                        name=name,
                        number=n,
                        text=text,
                        ja=ja,
                        seconds=clock() - t,
                    )
    else:

        def translate(text):
            return ""

        decode(clips["correction"])
    for trial in range(1, args.runs + 1):
        for name in ["long"] if args.asr_only else clips:
            t, cpu = clock(), time.process_time()
            for event in replay(clips[name], decode, translate, args.parallel):
                log("event", name=name, run=trial, **event)
            log(
                "usage",
                name=name,
                run=trial,
                wall=clock() - t,
                cpu=time.process_time() - cpu,
            )
    log("complete", peak_rss=peak_bytes())


def peak_bytes():
    if os.name == "nt":
        import psutil

        return psutil.Process().memory_info().peak_wset
    import resource

    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * (
        1 if platform.system() == "Darwin" else 1024
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--model",
        choices=("opus", "m2m", "both", "qwen", "qwen35", "fugu", "fugu-prices", "translategemma"),
        default="both",
    )
    parser.add_argument("--download", action="store_true")
    parser.add_argument("--parallel", action="store_true")
    parser.add_argument("--asr-only", action="store_true")
    parser.add_argument("--runs", type=int, default=1)
    parser.add_argument("--beam", type=int, default=1)
    parser.add_argument(
        "--output", type=Path, default=Path("outputs/translation.jsonl")
    )
    args = parser.parse_args()
    if args.download:
        if args.model == "translategemma":
            parser.error("Use the pre-staged GGUF described in docs/phase2.md")
        if args.model in ("qwen", "qwen35"):
            from tools.qwen import prepare as prepare_qwen

            prepare_qwen(args.model)
        elif args.model in ("fugu", "fugu-prices"):
            fugu.prepare()
        else:
            prepare()
        return
    if args.model in ("qwen", "qwen35", "translategemma") and args.beam != 1:
        parser.error("This model uses greedy decoding only")
    if args.parallel and args.asr_only:
        parser.error("parallel requires translation")
    if args.runs < int(args.asr_only) or args.beam < 1:
        parser.error("invalid runs or beam")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as out:
        run(args, out)


if __name__ == "__main__":
    main()
