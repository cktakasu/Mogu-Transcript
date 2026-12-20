"""Paced pause test on the bundled synthetic speech only. No device input."""

import argparse
import hashlib
import json
import os
import platform
import time
from pathlib import Path

from tools.live import blocks, stream
from tools.nano import FRAME, LOCAL, RATE, WEIGHTS, load_nano, read
from tools.translate import translator, verify


def fixture():
    """Extend the gap between caption 6 and 7 from 325 ms to 825 ms."""
    import numpy as np

    pcm = read("caption")

    def clip(a, b):
        return pcm[round(a * RATE):round(b * RATE)]

    return np.concatenate([
        clip(19, 21.22),
        np.zeros(round(0.5 * RATE), dtype=pcm.dtype),
        clip(21.22, 25.55),
        clip(35.88, 38),
    ])


def measure(pcm, decode, translate):
    loadavg = getattr(os, "getloadavg", lambda: None)
    before = loadavg()
    rows = []
    start = time.monotonic()

    def source():
        for i, block in enumerate(blocks(pcm)):
            time.sleep(max(0, i * FRAME / RATE - (time.monotonic() - start)))
            yield block

    def send(kind, **row):
        if kind == "caption":
            rows.append(dict(at=round(time.monotonic() - start, 3), **row))

    stream(source(), decode, translate, send)
    return {"before": before, "after": loadavg(), "rows": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Choose a new output file")
    os.environ["HF_HUB_OFFLINE"] = "1"
    import torch

    torch.set_num_threads(4)
    torch.set_num_interop_threads(1)
    verify(LOCAL / "model.safetensors", WEIGHTS)
    decode, _ = load_nano()
    translate = translator("fugu-prices", 4, 4)
    pcm = fixture()
    result = {
        "os": platform.platform(),
        "pcm_sha256": hashlib.sha256(pcm.tobytes()).hexdigest(),
        "runs": [measure(pcm, decode, translate) for _ in range(2)],
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf8") as out:
        json.dump(result, out, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
