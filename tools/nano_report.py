"""Summarize a completed Nano run as Markdown."""

import argparse
import json
import math
import re
from pathlib import Path
from statistics import median

from tools.nano import RATE, references


def words(text, normalize=True):
    text = text.lower()
    if normalize:
        text = re.sub(r"\$(\d+)\b", r"\1 dollars", text)
        for spelling, number in [
            ("one hundred and twenty", "120"),
            ("fifteen", "15"),
            ("fifty", "50"),
        ]:
            text = re.sub(r"\b" + spelling + r"\b", number, text)
    return re.findall(r"[a-z]+|\d+|\$", text)


def wer(ref, hyp, normalize=True):
    a, b = words(ref, normalize), words(hyp, normalize)
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        prev, row = row, [i]
        for j, y in enumerate(b, 1):
            row.append(min(prev[j] + 1, row[-1] + 1, prev[j - 1] + (x != y)))
    return row[-1] / len(a)


def p95(values):
    return sorted(values)[math.ceil(len(values) * 0.95) - 1]


def report(rows):
    if not rows or rows[-1]["kind"] != "complete":
        raise ValueError("Incomplete benchmark")
    env = rows[0]
    print("# Nano 英語認識の測定結果\n")
    print(
        env["os"], env["cpu"], env["device"], env["dtype"], env["threads"], "スレッド"
    )
    print(
        f"\n読込 {env['load']:.3f} 秒、プロセス最大RSS {rows[-1]['peak_rss'] / 2**20:.0f} MiB\n"
    )
    print("## 一括認識（0は各音源の初回）\n")
    print("|音源|回|音声秒|処理秒|実時間比|WER 原表記|WER 数詞統一|")
    print("|---|---:|---:|---:|---:|---:|---:|")
    refs = {}
    for r in rows:
        if r["kind"] != "batch":
            continue
        name, duration = r["name"], r["duration"]
        refs[name] = " ".join(x[3] for x in references(name, round(duration * RATE)))
        t, ref, text = r["seconds"], refs[name], r["text"]
        print(
            f"|{name}|{r['run']}|{duration:.3f}|{t:.3f}|{t / duration:.3f}|"
            f"{wer(ref, text, False):.2%}|{wer(ref, text):.2%}|"
        )
    segments = [r for r in rows if r["kind"] == "segment"]
    if not segments:
        return
    print("\n## 正解区間を個別に入力した結果\n")
    print("|音源|番号|正解|認識|WER 数詞統一|\n|---|---:|---|---|---:|")
    for r in segments:
        print(
            f"|{r['name']}|{r['number']}|{r['reference']}|{r['text']}|"
            f"{wer(r['reference'], r['text']):.2%}|"
        )
    print("\n## 実時間入力（時間単位は秒）\n")
    print(
        "|音源|回|暫定件数|確定件数|省略|暫定中央値|暫定P95|待ちP95|最大待ち|確定WER 数詞統一|平均CPU|"
    )
    print("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    groups = []
    timings = []
    changes = []
    for u in rows:
        if u["kind"] != "usage":
            continue
        name, run = u["name"], u["run"]
        events = [
            r
            for r in rows
            if r["kind"] == "live" and r["name"] == name and r["run"] == run
        ]
        times = [e["seconds"] for e in events if not e["final"]]
        wait = [e["wait"] for e in events]
        finals = [e for e in events if e["final"]]
        hyp = " ".join(e["text"] for e in finals)
        stats = f"{median(times):.3f}|{p95(times):.3f}" if times else "未観測|未観測"
        print(
            f"|{name}|{run}|{len(times)}|{len(finals)}|{sum(e['skipped'] for e in events)}|"
            f"{stats}|{p95(wait):.3f}|{max(wait):.3f}|{wer(refs[name], hyp):.2%}|"
            f"{u['cpu_seconds'] / u['wall_seconds']:.0%}|"
        )
        duration = next(
            r["duration"] for r in rows if r["kind"] == "batch" and r["name"] == name
        )
        intervals = references(name, round(duration * RATE))
        matched = set()
        for f in finals:
            group = f["group"]
            prefix = f"|{name}|{run}|{group}|"
            refs_in_group = [
                (n, a, b)
                for n, a, b, _ in intervals
                if a < f["request"] and b > f["audio_start"]
            ]
            matched.update(n for n, _, _ in refs_in_group)
            partials = [
                e
                for e in events
                if e["group"] == group and not e["final"] and e["text"]
            ]
            first = f"{partials[0]['stop']:.3f}" if partials else "暫定なし"
            groups.append(prefix + f"{first}|{f['stop']:.3f}|{f['text']}|")
            if refs_in_group:
                labels = ",".join(str(n) for n, _, _ in refs_in_group)
                delay = (
                    f"{partials[0]['stop'] - refs_in_group[0][1]:.3f}"
                    if partials
                    else "暫定なし"
                )
                lag = f["stop"] - refs_in_group[-1][2]
                timings.append(prefix + f"{labels}|{delay}|{lag:.3f}|")
            else:
                timings.append(prefix + "対応なし|—|—|")
            previous = None
            for e in partials:
                if e["text"] != previous:
                    changes.append(
                        prefix
                        + f"{e['audio_start']:.2f}–{e['request']:.2f}|{e['stop']:.3f}|{e['text']}|"
                    )
                previous = e["text"]
        for n, _, _, _ in intervals:
            if n not in matched:
                timings.append(f"|{name}|{run}|未検出|{n}|—|—|")
    print("\n## 正解区間との時間差（秒）\n")
    print(
        "|音源|回|発話|正解番号|開始から初回暫定まで|終了から確定まで|\n|---|---:|---:|---|---:|---:|"
    )
    print(*timings, sep="\n")
    print("\n## 音源先頭からの経過秒と確定文\n")
    print("|音源|回|発話|非空の初回暫定|確定|確定文|\n|---|---:|---:|---:|---:|---|")
    print(*groups, sep="\n")
    print("\n## 暫定文の変化（音源先頭からの秒数）\n")
    print("|音源|回|発話|入力区間|認識完了|暫定文|\n|---|---:|---:|---|---:|---|")
    print(*changes, sep="\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    args = parser.parse_args()
    report(
        [
            json.loads(line)
            for line in args.path.read_text(encoding="utf-8").splitlines()
        ]
    )
