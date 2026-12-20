"""Render complete offline text trials for bilingual human review."""

import argparse
import json
import math
from pathlib import Path
from statistics import median

from tools.business import cases
from tools.nano_report import p95


def table(records):
    if (
        not records
        or records[0]["kind"] != "environment"
        or records[-1]["kind"] != "complete"
    ):
        raise ValueError("Incomplete trial")
    env = records[0]
    expected = cases()
    models = env["models"]
    if not models or len(set(models)) != len(models):
        raise ValueError("Duplicate or missing model")
    if len(records) != 2 + len(models) * (len(expected) + 1):
        raise ValueError("Wrong record count")
    lines = [
        "# オフライン英日翻訳の比較",
        "",
        f"{env['os']}、CPU {env['threads']}スレッド。最初の30問と既存16件を分けて集計。",
        f"探索幅 {env.get('beam', 1)}（Qwenは貪欲復号）。",
        "入力は正解英文。秒数は翻訳処理のみ。意味の判定は要点と実際の訳を照合してください。",
        "",
    ]
    if "peak_rss" in records[-1]:
        lines.append(
            f"プロセス最大常駐メモリ {records[-1]['peak_rss'] / 2**20:.1f} MiB（全モデル累計実行中の最大値）。"
        )
    cursor = 1
    for model in models:
        load = records[cursor]
        if load["kind"] != "load" or load["model"] != model:
            raise ValueError("Missing load")
        cursor += 1
        rows = records[cursor : cursor + len(expected)]
        cursor += len(rows)
        for i, (r, case) in enumerate(zip(rows, expected), 1):
            if (
                r["kind"] != "case"
                or r["model"] != model
                or r["number"] != i
                or any(r[k] != v for k, v in case.items())
                or not math.isfinite(r["seconds"])
                or r["seconds"] < 0
            ):
                raise ValueError("Unexpected case")
        lines.append(f"## {model}（読込 {load['seconds']:.3f} 秒）\n")
        for label, group in [("独立30問", rows[:30]), ("既存16件", rows[30:])]:
            times = [r["seconds"] for r in group]
            lines.extend(
                [
                    f"### {label}　中央値 {median(times):.3f} 秒、P95 {p95(times):.3f} 秒",
                    "",
                    "|番号|分類|英文|判定の要点|出力|秒|",
                    "|---|---|---|---|---|---|",
                ]
            )
            for r in group:
                ja = r["ja"].replace("|", "｜").replace("\n", " ") or "【空訳】"
                lines.append(
                    f"|{r['number']}|{r['category']}|{r['english']}|{r['key']}|{ja}|{r['seconds']:.3f}|"
                )
            lines.append("")
    return "\n".join(lines)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log", type=Path)
    args = parser.parse_args()
    print(
        table(
            [
                json.loads(line)
                for line in args.log.read_text(encoding="utf8").splitlines()
            ]
        )
    )
