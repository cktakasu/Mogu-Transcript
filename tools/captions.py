"""Turn benchmark events into versioned caption updates for the Windows preview."""

import argparse
import json
import math
import re
import unicodedata
from dataclasses import asdict, dataclass, replace
from pathlib import Path

from tools.amounts import prices
from tools import meaning


# A cue to recheck the translation, not proof that the condition is correct.
CONDITION = re.compile(
    r"\b(?:unless|only if|provided that|as long as)\b|^if\b|\b(?:can|will|may|must)\b.*\bif\b"
)


def review(english, japanese):
    """Flag selected business-critical inconsistencies, never auto-correct the text."""
    en = prices(english.lower())
    ja = re.sub(r"\s+", "", unicodedata.normalize("NFKC", japanese))
    for word, digits in (
        ("fifteen", "15"),
        ("fifty", "50"),
        ("one hundred and twenty", "120"),
    ):
        en = re.sub(r"\b" + word + r"\b", digits, en)
    ja = meaning.normalize_counts(ja)
    flags = list(meaning.check_scope(en, ja))
    if re.search(r"\bonly if\b", en):
        warning = meaning.necessary_condition(ja)
        if warning:
            flags.append(warning)
    elif CONDITION.search(en) and not re.search(
        r"限り|限られ|場合|条件|なら|れば|えば|けば|せば|てば|めば|べば|げば|たら|次第|以外|除[きくい]|ないと", ja
    ):
        flags.append("条件の欠落を確認")
    for number in dict.fromkeys(re.findall(r"(?<![\w.])\d+(?:\.\d+)?", en)):
        if not re.search(r"(?<![\d.])" + re.escape(number) + r"(?!\d|\.\d)", ja):
            flags.append(f"数値{number}を確認")
    for day, weekday in zip(
        ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"),
        "月火水木金土日",
        strict=True,
    ):
        if re.search(r"\b" + day + r"\b", en) and not re.search(
            weekday + r"曜|\(" + weekday + r"\)", ja
        ):
            flags.append(f"{weekday}曜日を確認")
    if "no earlier than" in en and not re.search(r"早くて|以降|より前.*な", ja):
        flags.append("最も早い日時を確認")
    if re.search(r"\breduce\b.*\bby \d+.*\bto \d+", en) and re.search(
        r"\d+(?:単位|ユニット|台|個)?から", ja
    ):
        flags.append("減少数と変更後の数量を確認")
    for currency, symbol in [
        (r"\beuros?\b|€", r"ユーロ|€|EUR"),
        (r"\bdollars?\b|\$", r"ドル|\$|USD"),
        (r"\byen\b|¥", r"円|¥|JPY"),
    ]:
        if re.search(currency, en) and not re.search(symbol, ja, re.IGNORECASE):
            flags.append("通貨を確認")
    if re.search(r"\bexclud(?:es|ing) shipping\b", en) and not re.search(
        r"(?:送料|配送料|輸送費)(?:は|を|が)?(?:別|除|含まれ(?:てい)?(?:ない|ません)|含ま(?:ない|ず|ぬ|ません))",
        ja,
    ):
        flags.append("送料が別料金か確認")
    if "per person" in en and not re.search(r"1人|一人|おひとり|人数単価", ja):
        flags.append("1人あたりの料金を確認")
    if "including tax" in en and not re.search(r"税込|税を含|税金を含", ja):
        flags.append("税込みか確認")
    # A matching numeral alone cannot distinguish inclusive from strict limits.
    limits = {
        "more than": r"(?:を)?(?:超|越)",
        "at least": r"以上",
        "less than": r"(?:未満|を下回)",
        "at most": r"以下|まで",
        "no more than": r"以下|まで",
        "no less than": r"以上",
    }
    for qualifier, value in re.findall(
        r"\b(no more than|no less than|more than|less than|at least|at most)\s+(\d+(?:\.\d+)?)\b",
        en,
    ):
        bound = (
            r"(?<![\d.])"
            + re.escape(value)
            + r"(?!\d|\.\d)(?:台|箱|個|人|席|本|枚|点|ドル|円|%|ユニット)?"
        )
        if qualifier == "at least" and re.search(r"(?:最低|少なくとも)" + bound, ja):
            continue
        if qualifier in ("no more than", "at most") and re.search(r"最大" + bound, ja):
            continue
        if not re.search(bound + "(?:" + limits[qualifier] + ")", ja):
            flags.append(f"{value}の境界条件を確認")
    if re.search(r"\blaunch\b", en) and "出荷日" in ja:
        flags.append("発売と出荷の取り違えを確認")
    if "quotation" in en and "見積" not in ja:
        flags.append("見積もりを確認")
    if "final order" in en and "順位" in ja:
        flags.append("注文と順位の取り違えを確認")
    for value in re.findall(r"\bnot\s+(\d+)\b", en):
        # A number can be present in both texts and still have reversed polarity.
        if not re.search(
            r"(?<![\d.])"
            + value
            + r"(?![\d.])(?:台|個|単位|ユニット|ドル|ユーロ|円|%)?、?(?:で(?:は|も)?な|じゃな|と違|を否定)",
            ja,
        ):
            flags.append(f"{value}の否定を確認")
    if re.search(r"\bnoon\b", en) and not re.search(r"正午|昼(?:の)?12時", ja):
        flags.append("正午の条件を確認")
    if re.search(r"\bship(?:ping|ped)?\b", en) and not re.search(
        r"出荷|発送|送付|送り|送る|送れ|送料", ja
    ):
        flags.append("出荷の意味を確認")
    if re.search(r"\bship\b", en) and "船" in ja:
        flags.append("出荷と船の取り違えを確認")
    if "per unit" in en and not re.search(
        r"単価|(?:台|個|単位|ユニット)(?:あたり|当たり|につき)", ja
    ):
        flags.append("単価を確認")
    if "before tax" in en and not re.search(
        r"税抜|税金の前|税引[き]?前|税前|税金前", ja
    ):
        flags.append("税区分を確認")
    if "no additional cost" in en and not re.search(
        r"追加(?:料金|費用|コスト)(?:は|が|の)?(?:な|不要|かかりません)|無料", ja
    ):
        flags.append("追加費用の有無を確認")
    return tuple(dict.fromkeys(flags))


# Preserve the Japanese diagnostics for saved transcripts and quality scoring.
STATUS_EN = {
    "重要事項を確認中": "Checking details…",
    "訳を保留・原文を確認": "Translation withheld · Check English",
    "原文確定": "", "翻訳中": "Translating…", "認識中": "Listening…",
    "前の暫定訳・更新中": "Previous draft · Updating…", "暫定": "Draft",
    "翻訳失敗": "Translation failed", "要確認": "Review", "暫定・要確認": "Draft · Review",
}
FLAGS_EN = {
    "前金と残金を確認": "Check deposit and balance",
    "個別の数量を確認": "Check quantity per item",
    "保証対象に工賃を含むか確認": "Check labor coverage",
    "音声認識の数値変更を確認": "Number changed during recognition",
    "音声認識の否定・条件・日時変更を確認": "Negation, condition or date changed",
    "原文にないリンクを確認": "Unexpected link",
    "原文にない数値を確認": "Unexpected amount",
    "原文の数値を確認": "Missing amount",
    "否定の欠落を確認": "Missing negation",
    "原文にない否定を確認": "Unexpected negation",
    "禁止事項を確認": "Check prohibition",
    "義務の有無を確認": "Check obligation",
    "数量訂正の向きを確認": "Check corrected quantity",
    "期限の向きを確認": "Check deadline",
    "出荷日と納品日を確認": "Check shipping and delivery dates",
    "例外条件の向きを確認": "Check exception",
    "事実の否定と拒否を確認": "Check denial",
    "適用対象を確認": "Check scope",
    "深夜の日時を確認": "Check midnight",
    "割合を確認": "Check percentage",
    "数値の桁・符号を確認": "Check scale and sign",
    "月額と給与を確認": "Check monthly rate",
    "発売の意味を確認": "Check launch",
    "運送会社の動作主を確認": "Check who confirms the shipment",
    "希望を尋ねる指示を確認": "Check the request to ask for a preference",
    "条件の欠落を確認": "Check for a missing condition",
    "最も早い日時を確認": "Check the earliest date or time",
    "減少数と変更後の数量を確認": "Check the reduction and final quantity",
    "通貨を確認": "Check currency",
    "送料が別料金か確認": "Check shipping charges",
    "1人あたりの料金を確認": "Check price per person",
    "税込みか確認": "Check whether tax is included",
    "発売と出荷の取り違えを確認": "Check release vs. shipment",
    "見積もりを確認": "Check the quote",
    "依頼と実行の取り違えを確認": "Check request vs. commitment",
    "字幕と放送の取り違えを確認": "Check captions vs. broadcast",
    "注文と順位の取り違えを確認": "Check purchase order vs. ranking",
    "正午の条件を確認": "Check the noon deadline",
    "午前と午後を確認": "Check morning vs. afternoon",
    "出荷の意味を確認": "Check shipment wording",
    "出荷と船の取り違えを確認": "Check shipping vs. vessel",
    "単価を確認": "Check unit price",
    "税区分を確認": "Check tax treatment",
    "追加費用の有無を確認": "Check for extra charges",
    "直前の質問と回答の動作を確認": "Check the answer against the previous question",
    "発言の続きに注意": "Sentence may continue",
    "曜日と条件の限定範囲を確認": "Check the day and condition",
    "必要条件の限定を確認": "Check the required condition",
    "到着可能日と否定の範囲を確認": "Check arrival date and negation",
    "未完了の返答を確認": "Check whether the action is complete",
}


def display_flag(flag):
    for pattern, template in (
        (r"数値([\d.]+)を確認", "Check number {}"),
        (r"([\d.]+)の否定を確認", "Check negation of {}"),
        (r"([\d.]+)の境界条件を確認", "Check threshold {}"),
    ):
        if match := re.fullmatch(pattern, flag):
            return template.format(match[1])
    if match := re.fullmatch(r"([月火水木金土日])曜日を確認", flag):
        days = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
        return "Check " + days["月火水木金土日".index(match[1])]
    return FLAGS_EN.get(flag, "Check translation")


def display_status(status, flags):
    parts = [STATUS_EN.get(status, "Review"), *map(display_flag, flags)]
    return " · ".join(filter(None, parts))


@dataclass(frozen=True)
class Caption:
    group: int
    update: int
    final: bool
    english: str
    japanese: str = ""
    status: str = "翻訳中"
    flags: tuple[str, ...] = ()
    pending: bool = True

    @property
    def closed(self):
        return self.final and not self.pending

    @property
    def translation_final(self):
        return self.closed and bool(self.japanese) and not self.flags

    def frame(self):
        return dict(
            asdict(self), closed=self.closed, translation_final=self.translation_final,
            display_status=display_status(self.status, self.flags),
        )


class Captions:
    """Single-consumer state. Tag each request with the generation at capture."""

    def __init__(self):
        self.generation = 0
        self.rows = {}
        self.anchors = {}
        self.last_question = None
        self.last_final_group = -1
        self.answers = {}

    def switch(self):
        self.generation += 1
        self.rows.clear()
        self.anchors.clear()
        self.last_question = None
        self.last_final_group = -1
        self.answers.clear()
        return self.generation

    def recognize(self, generation, group, update, final, text, *, retranslate=False):
        old = self.rows.get(group)
        # Recognition is ordered; translation completions may overlap groups.
        # Keep only a watermark once the live view releases finished rows.
        if generation != self.generation or group <= self.last_final_group or (
            old and (old.final or old.update >= update)
        ):
            return None
        # Capture context before queuing: the next group can arrive before
        # this translation finishes. Only the adjacent group may use it.
        if self.last_question and self.last_question[0] + 1 == group:
            self.answers[group] = self.last_question[1]
        if final:
            self.last_final_group = group
            action = meaning.question_action(text)
            self.last_question = (group, action) if action else None
        row = Caption(group, update, final, text)
        # Keep an already displayed translation only for an unchanged word prefix.
        anchor = self.anchors.get(group)
        if anchor and anchor.japanese:
            if anchor.english == text and not retranslate:
                # Exact match only. Punctuation alone can change the translation.
                self.rows[group] = row
                return self.translate(generation, group, update, anchor.japanese)
            prefix = re.findall(r"\w+|[^\s\w.,!?]", anchor.english.lower())
            current = re.findall(r"\w+|[^\s\w.,!?]", text.lower())
            if (prefix and current[:len(prefix)] == prefix
                    and not meaning.invalidates_prefix(prefix, current)):
                row = replace(
                    row,
                    japanese=anchor.japanese,
                    flags=anchor.flags,
                    status="前の暫定訳・更新中",
                )
            else:
                self.anchors.pop(group)
        self.rows[group] = row
        return row

    def translate(self, generation, group, update, text):
        old = self.rows.get(group)
        if (
            generation != self.generation
            or not old
            or old.update != update
            or not old.pending
        ):
            return None
        text = (text or "").strip()
        flags = review(old.english, text) if text else ()
        if text and meaning.contradicts(self.answers.get(group), old.english, text):
            flags += ("直前の質問と回答の動作を確認",)
        if text and old.final and meaning.OPEN_TAIL.search(old.english):
            flags += ("発言の続きに注意",)
        status = "原文確定" if old.final else "暫定"
        if not text:
            status = "翻訳失敗"
        elif flags:
            status = "要確認" if old.final else "暫定・要確認"
        row = replace(old, japanese=text, status=status, flags=flags, pending=False)
        self.rows[group] = row
        if old.final:
            self.answers.pop(group, None)
            self.anchors.pop(group, None)
        else:
            self.anchors[group] = row
        return row


def timeline(events):
    # Log order is worker collection order. Reconstruct completion order.
    queue = []
    for e in events:
        start, stop = e["asr"], e["stop"]
        if not math.isfinite(start) or start < 0:
            raise ValueError("Invalid recognition time")
        queue.append((start, 0, e))
        if e.get("cancelled"):
            if e["final"]:
                raise ValueError("Cancelled final")
            continue
        if stop is None or not math.isfinite(stop) or stop < start:
            raise ValueError("Invalid translation time")
        queue.append((stop, 1, e))
    board = Captions()
    for timestamp, phase, e in sorted(queue, key=lambda item: item[:2]):
        key = (board.generation, e["group"], e["update"])
        if phase:
            row = board.translate(*key, e["ja"])
        else:
            row = board.recognize(*key, e["final"], e["text"])
        if row:
            yield {"at": round(timestamp, 6), **row.frame()}


def scenes(records, run=1):
    if not records or records[-1]["kind"] != "complete" or records[0].get("asr_only"):
        raise ValueError("A complete translation run is required")
    output = []
    for name, label in [
        ("correction", "Demo · Orders"),
        ("caption", "Demo · Delivery"),
        ("long", "Demo · Terms"),
    ]:
        items = [
            e
            for e in records
            if e["kind"] == "event" and e["name"] == name and e["run"] == run
        ]
        if not items or not any(e.get("ja") for e in items):
            raise ValueError(f"Missing translations for {name}, run {run}")
        frames = list(timeline(items))
        last = {r["group"]: r for r in frames}
        if any(
            not r["closed"]
            for r in last.values()
        ):
            raise ValueError("Incomplete caption group")
        output.append({"label": label, "frames": frames})
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--run", type=int, default=1)
    args = parser.parse_args()
    records = [
        json.loads(line) for line in args.log.read_text(encoding="utf-8").splitlines()
    ]
    data = scenes(records, args.run)
    with args.output.open("x", encoding="utf-8") as out:
        json.dump(data, out, ensure_ascii=False, indent=2)
        out.write("\n")


if __name__ == "__main__":
    main()
