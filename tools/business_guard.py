"""Conservative checks at the live caption boundary. Never repair a suspect amount."""
import re
import unicodedata

from tools.amounts import numeric_evidence
from tools.captions import review
from tools.meaning import normalize_counts
from tools.rolling import missing_details

# A provisional promise may be reversed by a later clause. Once triggered, the
# group stays on hold until the independent full-utterance recognition completes.
RISK = re.compile(
    r"\d|[$€£¥%]|\b(?:zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|"
    r"twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty|"
    r"thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred|thousand|million|billion|"
    r"monday|tuesday|wednesday|thursday|friday|saturday|sunday|today|tomorrow|"
    r"excluding|fewer|less|more than|at least|at most|deadline|noon|midnight|not|never|no|neither|cannot|unless|except|only|if|until|"
    r"provided|otherwise|instead|sorry|correction|i mean|i meant|make that|"
    r"send|reserve|release|dispatch|sign|approve\w*|reject\w*|denied|confirm\w*|pay\w*|prices?|fees?|refunds?|orders?|ship\w*|"
    r"deliver\w*|cancel\w*|must|can|will|shall|agree\w*|as long as)\b|n['’]t\b", re.I)
NEGATIVE = re.compile(r"ない|なく|なけれ|ません|禁止|不要|未承認|未完|まだ|せず|ならず|できず|ではな|含まれず")
NUMBER = re.compile(r"\d+(?:\.\d+)?")
URL = re.compile(r"(?i)https?://|[a-z0-9-]+\.(?:com|net|org|jp)(?![a-z0-9-])")


def numbers(text):
    return set(NUMBER.findall(re.sub(r"(?<=\d),(?=\d{3}(?:\D|$))", "", text)))


WEEKDAYS = dict(zip("monday tuesday wednesday thursday friday saturday sunday".split(),
                    "月火水木金土日", strict=True))


def check_terms(en, ja):
    """Look for contradictions even when every number and weekday survived."""
    if re.search(r"\bby noon\b", en) and re.search(r"(?:正午|昼の?12時)(?:以降|を過ぎ|から|より後)", ja):
        yield "正午の条件を確認"
    for day, period in re.findall(r"\b(\w+day) (morning|afternoon)\b", en):
        if day in WEEKDAYS:
            opposite = "午後" if period == "morning" else "(?:午前|朝)"
            if re.search(WEEKDAYS[day] + r"曜(?:日)?の?" + opposite, ja):
                yield "午前と午後を確認"
    pair = re.search(r"\bship on (\w+day) and deliver on (\w+day)\b", en)
    if pair and all(day in WEEKDAYS for day in pair.groups()):
        ship, deliver = (WEEKDAYS[day] + r"曜(?:日)?" for day in pair.groups())
        if ship != deliver and (re.search(deliver + r"に?(?:出荷|発送)", ja)
                                or re.search(ship + r"に?(?:納品|配達)", ja)):
            yield "出荷日と納品日を確認"
    if re.search(r"\bif (?:you|we|they) approve\b", en) and re.search(
            r"承認し(?:なければ|ない(?:場合|なら|と))", ja):
        yield "例外条件の向きを確認"
    if re.search(r"\b(?:excluding|before) tax\b", en) and re.search(
            r"税込|税金?を含(?:む|み|んで)", ja):
        yield "税区分を確認"
    if re.search(r"\bincluding tax\b", en) and re.search(r"税抜|税別|税込み?ではな|税金?を含まな", ja):
        yield "税区分を確認"


def concerns(source, result):
    """Additional rejection reasons, used alongside the standard caption review."""
    en = numeric_evidence(source.lower().replace("’", "'"))
    ja = normalize_counts(re.sub(r"\s+", "", unicodedata.normalize("NFKC", result)))
    yield from missing_details(source, result)
    yield from check_terms(en, ja)
    if en != source.lower():
        yield from review(en, result)
    if re.search(r"\b(?:thousand|million|billion|hundred|minus|negative|point)\b", en) and numbers(en):
        yield "数値の桁・符号を確認"
    if re.search(r"\b(?:not|never|cannot|unless|neither)\b|n't\b", en) is None and re.search(
            r"(?:承認|許可|出荷|発送|支払|合意|キャンセル)(?:でき|し|され|をし)(?:ない|ません)", ja):
        yield "原文にない否定を確認"
    if re.search(r"\b(?:do not|don't|must not|never) (?:cancel|ship|approve|pay|send)\b", en):
        if not re.search(r"(?:し|ら|わ)ない|禁止|しては(?:いけ|なら)|しません", ja):
            yield "禁止事項を確認"
    if re.search(r"\bnot (?:have to|required to|necessary to)\b", en) and not re.search(
            r"必要(?:は|が)?(?:ない|ありません)|不要|なくて(?:も)?(?:よい|いい)", ja):
        yield "義務の有無を確認"
    if re.search(r"\b(?:by|before|until) (?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b", en):
        if re.search(r"[月火水木金土日]曜(?:日)?(?:以降|から)", ja):
            yield "期限の向きを確認"
    reduction = re.search(r"\breduce\b.*\bby (\d+)\b.*\bto (\d+)\b", en)
    if reduction:
        delta, total = reduction.groups()
        if not (re.search(rf"(?<!\d){delta}(?!\d).{{0,8}}(?:減|削減)", ja)
                and re.search(rf"(?<!\d){total}(?!\d)(?:個|台|ユニット|単位)?(?:に|と)", ja)):
            yield "減少数と変更後の数量を確認"
    if URL.search(ja) and not URL.search(en):
        yield "原文にないリンクを確認"
    if re.search(r"\b(?:not|never|neither|cannot)\b|n't\b", en) and not NEGATIVE.search(ja):
        yield "否定の欠落を確認"
    if re.search(r"\bunless\b", en) and not re.search(r"ない限り|なければ|を除き|しない場合", ja):
        yield "例外条件の向きを確認"
    if re.search(r"\bno earlier than\b", en) and "までに" in ja:
        yield "最も早い日時を確認"
    if re.search(r"\b(?:denied|denies)\s+\w+ing\b", en) and "否定" not in ja:
        yield "事実の否定と拒否を確認"
    if re.search(r"\b(?:i mean|i meant|make that|sorry)\b", en) and len(numbers(en)) > 1:
        if not re.search(r"ではな|ではありま|訂正|正しくは|間違い", ja):
            yield "数量訂正の向きを確認"
    if re.match(r"make that \d", en) and re.search(r"作[るろりっ]|製造", ja):
        yield "数量訂正の向きを確認"
    if re.search(r"\b(?:shipping|dispatch) date\b", en) and not re.search(r"発送日|出荷日", ja):
        yield "出荷日と納品日を確認"
    if "midnight" in en and not re.search(r"午前0時|深夜(?:0時|12時)|真夜中|午前零時", ja):
        yield "深夜の日時を確認"
    if re.search(r"\beither\b", en) and not re.search(r"どちらか|いずれか|一方", ja):
        yield "適用対象を確認"
    if re.search(r"\bdeposit\b.*\bbalance\b", en) and not (
            re.search(r"前金|前払|手付|頭金|内金|申込金", ja) and re.search(r"残[金額代]|差額", ja)):
        yield "前金と残金を確認"
    if re.search(r"\beach\b", en) and len(numbers(en)) > 1 and not re.search(
            r"それぞれ|ずつ|あたり|当たり|につき|ごとに|各", ja):
        yield "個別の数量を確認"
    if re.search(r"\bwarranty\b.*\bnot labor\b", en) and not re.search(
            r"工賃|人件費|作業費|労務費|作業代", ja):
        yield "保証対象に工賃を含むか確認"
    if re.search(r"\b(?:purchase|final) orders?\b", en) and re.search(r"命令|順序|順位", ja):
        yield "注文と順位の取り違えを確認"
    if re.search(r"\blive captions?\b", en) and "生放送" in ja and "字幕" not in ja:
        yield "字幕と放送の取り違えを確認"
    # Do not turn a request to a meeting participant into a commitment.
    if (re.match(r"^(?:please )?(?:send|approve|reserve|cancel|pay|release|sign|ship|dispatch|use)\b", en)
            and re.search(r"(?:します|いたします|送ります|払います|しました)(?:[。.!！]?$|が、)", ja)):
        yield "依頼と実行の取り違えを確認"
    if "monthly rate" in en and "月給" in ja:
        yield "月額と給与を確認"
    if "launch" in en and re.search(r"打ち上げ|打上げ", ja):
        yield "発売の意味を確認"
    if re.search(r"\b(?:only after|only when)\b", en) and not re.search(r"のみ|限り|なければ", ja):
        yield "必要条件の限定を確認"
    for symbol, pattern in [("$", r"ドル|\$|USD"), ("£", r"ポンド|£|GBP"),
                            ("€", r"ユーロ|€|EUR"), ("¥", r"円|¥|JPY")]:
        if symbol in source and not re.search(pattern, ja):
            yield "通貨を確認"
    if re.search(r"\bpercent\b|%", en) and not re.search(r"%|パーセント", ja):
        yield "割合を確認"
    if re.search(r"\b(?:per unit|unit price)\b", en) and not re.search(
            r"単価|(?:台|個|ユニット|単位)(?:当たり|あたり|につき)|/(?:台|個|ユニット|単位)", ja):
        yield "単価を確認"
    # Compare explicit numbers in both directions, allowing Japanese counters
    # that encode 'per' as one. Spoken amounts are also checked by review().
    if numbers(en) or numbers(ja):
        cleaned = re.sub(r"(?<!\d)1(?=(?:人|台|個|ユニット|単位|メートル)(?:あたり|当たり|につき))", "", ja)
        if "single delivery" in en:
            cleaned = re.sub(r"(?<!\d)1回の配送", "", cleaned)
        if re.search(r"\bsecond\b", en):
            cleaned = re.sub(r"(?<!\d)2(?:度目|回目)", "", cleaned)
        if numbers(cleaned) - numbers(en):
            yield "原文にない数値を確認"
        if numbers(en) - numbers(ja):
            yield "原文の数値を確認"


class RecognitionEvidence:
    """Track repeated numeric evidence per utterance without retaining its audio."""

    def __init__(self):
        self.previous = set()
        self.stable = set()
        self.previous_terms = set()
        self.stable_terms = set()

    @staticmethod
    def terms(text):
        text = re.sub(r"n['’]t\b", " not", text.lower())
        return set(re.findall(
            r"\b(?:not|never|no|cannot|unless|only if|before|after|until|"
            r"monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b", text))

    def observe(self, text):
        current = numbers(numeric_evidence(text.lower()))
        self.stable.update(self.previous & current)
        self.previous = current
        terms = self.terms(text)
        self.stable_terms.update(self.previous_terms & terms)
        self.previous_terms = terms

    def conflict(self, final):
        if self.stable - numbers(numeric_evidence(final.lower())):
            return "音声認識の数値変更を確認"
        if self.stable_terms - self.terms(final):
            return "音声認識の否定・条件・日時変更を確認"
        return None


if __name__ == "__main__":
    # English source comparison only. No audio recognition or microphone here.
    import argparse
    import json
    from pathlib import Path
    from tools.live import stream
    from tools.nano import FRAME
    from tools.quality import corpus
    from tools.translate import translator
    import numpy as np

    parser = argparse.ArgumentParser(description="Check the synthetic English corpus through the live output gate")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Choose a new output")
    translate = translator("fugu-prices", 1, 1, careful=True)
    results = {}
    for key, (_, source, _) in corpus().items():
        closed = []

        def collect(kind, **row):
            if kind == "caption" and row["closed"]:
                closed.append(row)

        stream([np.ones(FRAME)], lambda _: source, translate, collect, retranslate=True, protect=True)
        if len(closed) != 1 or closed[0]["english"] != source:
            raise ValueError("Unexpected source or incomplete output")
        results[key] = closed[0]
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf8") as handle:
        json.dump(results, handle, ensure_ascii=False, indent=2)
