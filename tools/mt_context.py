"""Diagnostic only: contrast question swaps, unrelated context and no context."""

import argparse
import json
import os
from pathlib import Path
from time import perf_counter

from tools import mt_trial
from tools.quality import corpus


def pairs():
    sources = {k: (v[0], v[1]) for k, v in corpus().items() if v[0]}
    for key, (question, reply) in sources.items():
        other = key[:-1] + ("B" if key.endswith("A") else "A")
        assert sources[other][1] == reply
        for kind, ctx in (
            ("none", ""), ("previous", question), ("swap", sources[other][0]),
            ("unrelated", "The lobby has a coffee machine."),
        ):
            yield key, kind, ctx, reply


def main(path):
    if path.exists():
        raise FileExistsError(path)
    loadavg = getattr(os, "getloadavg", lambda: None)
    data = {"before": loadavg(), "rows": []}
    translate = mt_trial.load("hymt2", 4, explicit=True)
    for key, kind, ctx, reply in pairs():
        start = perf_counter()
        ja = translate(reply, ctx)
        data["rows"].append([key, kind, ctx, reply, ja, perf_counter() - start])
    data["after"] = loadavg()
    with path.open("x", encoding="utf8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    main(parser.parse_args().output)
