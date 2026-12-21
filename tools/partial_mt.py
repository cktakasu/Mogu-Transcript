"""Select and validate bounded FuguMT inputs inside a protected utterance."""
import re
from dataclasses import dataclass

from tools import business_guard
from tools.captions import review


@dataclass(frozen=True)
class Span:
    source: str
    allowed: str

    def render(self, output):
        text = output.strip().rstrip("。.")
        if not re.fullmatch(self.allowed, text):
            return ""
        if review(self.source, output) or any(business_guard.concerns(self.source, output)):
            return ""
        return text + "…"


# Match the entire output, never remove an unsafe suffix from a generated claim.
SUBJECTS = {
    "price": "価格", "prices": "価格", "unit price": "単価",
    "price per unit": "(?:単価|単位あたりの価格)", "goods": "(?:商品|品物)",
    "payment": "支払い?", "contract": "契約", "discount": "割引",
    "deadline": "締め?切り?", "shipping date": "(?:発送日|出荷日)",
    "meeting": "会議", "schedule": "(?:日程|スケジュール)",
    "inspection": "検査", "invoice": "請求書", "fee": "料金",
    "purchase order": "(?:発注書?|注文書?)", "final purchase order": "最終(?:発注|注文)",
}
SUBJECT = re.compile(r"^the (" + "|".join(SUBJECTS) + r") (?:is|are|was|were|will be|will)\b", re.I)
CONDITIONS = (
    (r"if the (inspection|meeting|payment) takes longer than expected\b",
     r"(?:にかかる時間が|が)予想(?:以上に|よりも?)長(?:い|くかかる|引く)場合"),
    (r"if the (payment|contract|invoice|order) is approved\b", r"が承認された場合"),
)


def select(source, previous):
    """Return a source span, never a Japanese template. No isolated modal or number."""
    en = " ".join(source.split())
    if not en or re.search(r"\b(?:actually|instead|rather than|correction|make that)\b", en, re.I):
        return None
    if re.match(r"^otherwise(?:[, .]|$)", en, re.I):
        return Span("Otherwise,", r"(?:さもなければ|そうでなければ)")
    if re.match(r"^sorry(?:[.,! ]|$)", en, re.I):
        return Span("Sorry.", r"(?:ごめんなさい|すみません|申し訳ありません)")
    # A modal sentence can retain its conditional clause without asserting
    # the promise. Reject scope changes and use the same carrier sense as rolling.py.
    condition = r"\bif the carrier confirms the booking\b"
    if (re.search(r"\b(?:ship|shipping|shipment|delivery)\b", en, re.I)
            and re.search(condition, en, re.I) and re.search(condition, previous, re.I)
            and not re.search(r"\b(?:only|unless|except|not|cannot|even|never)\b|n['’]t\b", en, re.I)):
        return Span("If the transport company confirms the booking",
                    r"(?:配送|運送)会社が予約を確認した場合")
    # Require repeat recognition for conditional and independent clauses.
    for pattern, suffix in CONDITIONS:
        m = re.match(pattern, en, re.I)
        if m and re.match(pattern, previous, re.I) and previous.lower().startswith(m[0].lower()):
            noun = m[1].lower()
            return Span(m[0], SUBJECTS.get(noun, "ご?注文") + suffix)
    m = SUBJECT.match(en)
    if m:
        return Span(m[0], SUBJECTS[m[1].lower()] + "は")
    # A completed, low-risk sentence before a separate guarded sentence.
    m = re.match(r"^([A-Za-z ,'-]{4,90}[.!]) +[A-Z]", en)
    if m and previous.startswith(m[1]) and not business_guard.RISK.search(m[1]):
        for source_pattern, allowed in (
            (r"Thank you(?: very much)?", r"(?:どうも)?ありがとう(?:ございました|ございます)?"),
            ("Good morning", "おはようございます"),
            ("Good evening", "こんばんは"),
            ("Welcome back", "おかえりなさい"),
        ):
            if re.fullmatch(source_pattern, m[1][:-1], re.I):
                return Span(m[1], allowed)
    return None


def with_context(fragment, preview):
    """Keep later topic hints after the translated clause, never its duplicate."""
    if preview and preview[0] == "phrase" and "　" in preview[1]:
        fragment += "　" + preview[1].split("　", 1)[1]
    if preview and preview[1] == "訂正すると…":
        fragment += "　" + preview[1]
    return "partial_mt", fragment
