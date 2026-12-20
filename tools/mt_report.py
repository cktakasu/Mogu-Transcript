"""Review repeatability and timing of the local Phase 2 translation trials."""

import argparse
import json
import math
from pathlib import Path
from statistics import median

from tools.quality import blind, corpus


def load_text(values):
    if values is None:
        return "未測定"
    return "/".join(f"{x:.2f}" for x in values)


def summary(data):
    rows = blind(data)
    timings = data["seconds"]
    if timings.keys() != rows.keys() or any(
        not math.isfinite(t) or t < 0 for t in timings.values()
    ):
        raise ValueError("Invalid timings")
    times = sorted(timings[k] for k in list(rows)[:30])
    all_times = sorted(timings.values())
    label = data["model"] + "/" + data["mode"]
    return (
        f"|{label}|{median(times):.3f}|{times[math.ceil(.95 * len(times))-1]:.3f}|"
        f"{median(all_times):.3f}|{all_times[-1]:.3f}|"
        f"{data['peak_bytes']/2**20:.0f}|"
        f"{load_text(data['before'])} → {load_text(data['after'])}|"
    )


def report(paths):
    if len({p.resolve() for p in paths}) != len(paths):
        raise ValueError("Duplicate trial")
    lines = [
        "# 英日翻訳の補助測定", "",
        "秒単位。読込を除き初回推論を含む。30問は業務例、全件には開始・終了合図も含む。", "",
        "|構成|30問中央値|30問P95|全件中央値|全件最大|最大RSS MiB|負荷平均 1/5/15分|",
        "|---|---:|---:|---:|---:|---:|---|",
    ]
    groups = {}
    for path in paths:
        data = json.loads(path.read_text(encoding="utf8"))
        lines.append(summary(data))
        key = tuple(data.get(k) for k in ("model", "mode", "beam", "threads", "os", "sha256"))
        groups.setdefault(key, []).append(data["items"])
    lines += ["", "## 同一構成で訳が変わったID", ""]
    for (model, mode, beam, threads, system, _), trials in groups.items():
        if len(trials) < 2:
            raise ValueError("Repeat each configuration at least twice")
        changed = [k for k in trials[0] if len({t[k][3] for t in trials}) > 1]
        lines.append(f"- {model}/{mode}（beam {beam}, CPU {threads}, {system}, {len(trials)}回） "
                     + (", ".join(changed) or "なし"))
    lines += ["", "## 各構成の初回出力", ""]
    for k, (ctx, text, target) in corpus().items():
        lines += [f"### {k}　{target}", "", f"{ctx} {text}".strip(), ""]
        for key, trials in groups.items():
            lines.append(f"- {key[0]}/{key[1]}　{trials[0][k][3]}")
        lines.append("")
    return "\n".join(lines)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", type=Path, nargs="+")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = report(args.files)
    with args.output.open("x", encoding="utf8") as output:
        output.write(result)
