"""CPU benchmark on synthetic WAV files. Run as python -m tools.nano."""

import argparse
import csv
import hashlib
import io
import json
import os
import platform
import subprocess
import time
import wave
from importlib.metadata import version
from pathlib import Path
from time import perf_counter as clock

from tools.play import ROOT, sample

MODEL = "CohereLabs/cohere-transcribe-2.0-nano"
REV = "d99838e261282b5198596c33d7a106ca66230ff0"
WEIGHTS = "4b59b6cec716eb988ac7e2e519293d42c5ddd6c615f58914849508f6d2bedc14"
LOCAL = ROOT.parent / "models" / "nano"
RATE = 22050
FRAME = 441  # 20 ms


def requests(pcm, *, step_frames=25, silence_limit=None):
    """Use only completed frames. Indices are source samples, end exclusive."""
    active = False
    group = 0
    for i in range(0, len(pcm), FRAME):
        block = pcm[i : i + FRAME]
        end = i + len(block)
        if max(abs(block)) >= 0.01:
            last = end
            if not active:
                active = True
                group += 1
                start = max(0, i - RATE // 5)
                due = i + RATE * 8 // 10
        if not active:
            continue
        if end - last >= RATE * 6 // 10 or end == len(pcm):
            # Re-decode the utterance to recover words outside the rolling window.
            yield group, start, end, True
            active = False
        elif end >= due:
            if silence_limit is None or end - last < silence_limit * FRAME:
                yield group, max(start, end - RATE * 6), end, False
            due += step_frames * FRAME


def read(name):
    import numpy as np

    with wave.open(io.BytesIO(sample(name))) as src:
        if src.getparams()[:3] != (1, 2, RATE):
            raise ValueError("Expected mono PCM16 at 22050 Hz")
        return (
            np.frombuffer(src.readframes(src.getnframes()), dtype="<i2").astype("f")
            / 32768
        )


def references(name, length):
    key = "caption" if name == "correction" else name
    with (ROOT / f"EN_{key}_reference.csv").open(encoding="utf-8-sig", newline="") as f:
        rows = csv.reader(f)
        next(rows)
        return [
            (int(n), float(a), float(b), text)
            for n, a, b, text, _ in rows
            if float(b) <= length / RATE
        ]


def newest_due(events, index, elapsed):
    while index + 1 < len(events) and not events[index][3]:
        if events[index + 1][2] / RATE > elapsed:
            break
        index += 1
    return index


def live(pcm, decode):
    events = list(requests(pcm))
    zero = clock()
    index = 0
    while index < len(events):
        time.sleep(max(0, events[index][2] / RATE - (clock() - zero)))
        current = newest_due(events, index, clock() - zero)
        group, a, b, final = events[current]
        start = clock() - zero
        text = decode(pcm[a:b])
        stop = clock() - zero
        yield {
            "group": group,
            "final": final,
            "audio_start": a / RATE,
            "request": b / RATE,
            "start": start,
            "stop": stop,
            "wait": start - b / RATE,
            "seconds": stop - start,
            "text": text,
            "skipped": current - index,
        }
        index = current + 1


def load_nano():
    import torch
    from scipy.signal import resample_poly
    from transformers import AutoModelForSpeechSeq2Seq, AutoProcessor

    t = clock()
    proc = AutoProcessor.from_pretrained(LOCAL, local_files_only=True)
    model = AutoModelForSpeechSeq2Seq.from_pretrained(
        LOCAL, local_files_only=True, dtype=torch.float32
    ).eval()
    load = clock() - t

    @torch.inference_mode()
    def decode(pcm):
        audio = resample_poly(pcm, 320, 441)
        inputs = proc.apply_transcription_request(
            audio, language="en", transcript_mode="verbatim"
        )
        tokens = model.generate(**inputs)
        return proc.decode(
            tokens,
            skip_special_tokens=True,
            audio_chunk_index=inputs["audio_chunk_index"],
        )[0].strip()

    return decode, load


def benchmark(args, out):
    os.environ["HF_HUB_OFFLINE"] = "1"
    import numpy as np
    import psutil
    import torch

    torch.set_num_threads(args.threads)
    torch.set_num_interop_threads(1)
    torch.manual_seed(0)
    np.random.seed(0)
    cpu = platform.processor()
    if platform.system() == "Darwin":
        cpu = subprocess.check_output(
            ["sysctl", "-n", "machdep.cpu.brand_string"], text=True
        ).strip()
    packages = {
        s.split("==")[0]: version(s.split("==")[0])
        for s in (ROOT.parent / "requirements-nano.txt").read_text().splitlines()
    }
    decode, load = load_nano()

    def log(kind, **data):
        print(
            json.dumps(dict(kind=kind, **data), ensure_ascii=False),
            file=out,
            flush=True,
        )

    log(
        "environment",
        os=platform.platform(),
        cpu=cpu,
        arch=platform.machine(),
        ram=psutil.virtual_memory().total,
        python=platform.python_version(),
        versions=packages,
        model=MODEL,
        revision=REV,
        device="cpu",
        dtype="torch.float32",
        threads=torch.get_num_threads(),
        interop=torch.get_num_interop_threads(),
        load=load,
    )

    clips = {k: read(k) for k in ("correction", "caption", "long")}
    for run in range(args.runs + 1):
        for name, pcm in clips.items():
            t = clock()
            text = decode(pcm)
            log(
                "batch",
                name=name,
                run=run,
                seconds=clock() - t,
                duration=len(pcm) / RATE,
                text=text,
            )
    if not args.batch_only:
        for name, pcm in clips.items():
            if name == "correction":
                continue
            for n, a, b, ref in references(name, len(pcm)):
                text = decode(pcm[round(a * RATE) : round(b * RATE)])
                log("segment", name=name, number=n, reference=ref, text=text)
        for run in range(1, args.runs + 1):
            for name, pcm in clips.items():
                t, cpu_t = clock(), time.process_time()
                for event in live(pcm, decode):
                    log("live", name=name, run=run, **event)
                log(
                    "usage",
                    name=name,
                    run=run,
                    cpu_seconds=time.process_time() - cpu_t,
                    wall_seconds=clock() - t,
                )
    if os.name == "nt":
        peak = psutil.Process().memory_info().peak_wset
    else:
        import resource

        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        if platform.system() != "Darwin":
            peak *= 1024
    log("complete", peak_rss=peak)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--download", action="store_true")
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--batch-only", action="store_true")
    parser.add_argument("--output", type=Path, default=Path("outputs/nano.jsonl"))
    args = parser.parse_args()
    if min(args.runs, args.threads) < 1:
        parser.error("runs and threads must be positive")
    if args.download:
        from huggingface_hub import snapshot_download

        snapshot_download(
            MODEL,
            revision=REV,
            local_dir=LOCAL,
            ignore_patterns=["assets/*", "tests/*"],
        )
    with (LOCAL / "model.safetensors").open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != WEIGHTS:
            raise ValueError("Unexpected model hash")
    if not args.download:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("x", encoding="utf-8") as out:
            benchmark(args, out)


if __name__ == "__main__":
    main()
