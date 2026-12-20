"""Create a review table from offline translation or rolling ASR logs."""

import argparse
import json
from pathlib import Path
from statistics import median

from tools.nano import read, references
from tools.nano_report import p95, wer


def summarize(events, refs):
    finals = [e for e in events if e["final"]]
    groups = []
    for f in finals:
        overlapping = [
            (n, a, b) for n, a, b, _ in refs if a < f["request"] and b > f["origin"]
        ]
        same = [e for e in events if e["group"] == f["group"]]
        first = next((e for e in same if not e["final"] and e["ja"]), None)
        groups.append(
            {
                "final": f,
                "numbers": [n for n, _, _ in overlapping],
                "first": first["stop"] - overlapping[0][1]
                if first and overlapping
                else None,
                "asr": f["asr"] - overlapping[-1][2] if overlapping else None,
                "end": f["stop"] - overlapping[-1][2]
                if overlapping and f["ja"]
                else None,
            }
        )
    return groups


def seconds(value):
    return "—" if value is None else f"{value:.3f}"


def report(rows):
    if not rows or rows[-1]["kind"] != "complete":
        raise ValueError("Incomplete benchmark")
    print("# 英日翻訳・逐次認識の測定記録\n")
    print(
        f"単位は秒。最大RSS {rows[-1]['peak_rss'] / 2**20:.0f} MiB。初訳は空でない暫定訳で、意味の正しさは未判定。— は未観測または翻訳対象外。"
    )
    env = rows[0]
    mode = (
        "認識単体"
        if env.get("asr_only") or not any(r["kind"] == "pair" for r in rows)
        else ("並行処理" if env.get("parallel") else "直列処理")
    )
    print(
        f"\n{env['os']}、{mode}、ビーム幅 {env['beam']}、Nano読込 {env['load']:.3f} 秒。"
    )
    if env.get("replay_model") and any(r["kind"] == "event" for r in rows):
        print("逐次翻訳モデル " + env["replay_model"])
    pairs = [r for r in rows if r["kind"] == "pair"]
    for load in (r for r in rows if r["kind"] == "load"):
        model = load["model"]
        print(f"\n## {model}（読込 {load['seconds']:.3f} 秒）")
        for source in ("reference", "nano"):
            items = [r for r in pairs if r["model"] == model and r["source"] == source]
            times = [r["seconds"] for r in items]
            print(
                f"\n### {source}（中央値 {median(times):.3f} 秒、P95 {p95(times):.3f} 秒）\n"
            )
            print("|音源|番号|英語入力|日本語出力|秒|\n|---|---:|---|---|---:|")
            for r in items:
                print(
                    f"|{r['name']}|{r['number']}|{r['text']}|{r['ja']}|{r['seconds']:.3f}|"
                )
    for u in (r for r in rows if r["kind"] == "usage"):
        name, trial = u["name"], u["run"]
        events = [
            r
            for r in rows
            if r["kind"] == "event" and r["name"] == name and r["run"] == trial
        ]
        refs = references(name, len(read(name)))
        groups = summarize(events, refs)
        original = " ".join(ref for _, _, _, ref in refs)
        recognized = " ".join(g["final"]["text"] for g in groups)
        print(f"\n## {name} 第{trial}周\n")
        print(
            f"英語確定WER（数詞統一） {wer(original, recognized):.2%}、"
            f"再認識 {sum(e['fallback'] for e in events)} 件、"
            f"暫定認識省略 {sum(e['skipped'] for e in events)} 件、"
            f"暫定訳省略 {sum(e.get('cancelled', False) for e in events)} 件、"
            f"最大待ち {max(e['start'] - e['request'] for e in events):.3f} 秒、"
            f"平均CPU {u['cpu'] / u['wall']:.0%}（1コア100%）。\n"
        )
        print(
            "|正解番号|開始から初訳|終了から英語確定|終了から訳確定|英語|日本語|\n|---|---:|---:|---:|---|---|"
        )
        matched = set()
        for g in groups:
            f = g["final"]
            matched.update(g["numbers"])
            print(
                f"|{','.join(map(str, g['numbers']))}|{seconds(g['first'])}|{seconds(g['asr'])}|{seconds(g['end'])}|{f['text']}|{f['ja']}|"
            )
        for n, _, _, _ in refs:
            if n not in matched:
                print(f"|{n}|—|—|—|未検出|—|")
        print("\n### 更新履歴（音源先頭からの秒数）\n")
        print(
            "|発話.更新|状態|入力末尾|英語完了|処理完了|英語|日本語|\n|---|---|---:|---:|---:|---|---|"
        )
        for e in events:
            state = "確定" if e["final"] else "暫定"
            if e.get("cancelled"):
                state = "暫定訳省略"
            print(
                f"|{e['group']}.{e['update']}|{state}|{e['request']:.3f}|{e['asr']:.3f}|{seconds(e['stop'])}|{e['text']}|{e['ja']}|"
            )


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
