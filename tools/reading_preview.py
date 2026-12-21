"""Non-assertive reading aids while a business translation is withheld."""
import re

# Only fixed Japanese fragments are permitted. Never interpolate ASR text,
# quantities, dates, names, commitments or the outcome of a condition.
_TOPICS = [
    (r"\b(?:shipping|shipments?|dispatch|(?:can|cannot|will|must|to|please|we) ship)\b", "出荷"),
    (r"\b(?:delivery|deliveries|deliver|delivered)\b", "納品"),
    (r"\b(?:price|prices|pricing)\b", "価格"),
    (r"\b(?:fees?|charges?)\b", "料金"),
    (r"\b(?:discounts?)\b", "割引"),
    (r"\b(?:payments?|pay)\b", "支払い"),
    (r"\b(?:refunds?)\b", "返金"),
    (r"\b(?:orders?|ordered)\b", "注文"),
    (r"\b(?:costs?|expenses?)\b", "費用"),
    (r"\b(?:schedule|timeline)\b", "日程"),
    (r"\b(?:approvals?|approve[ds]?)\b", "承認"),
    (r"\b(?:contracts?|agreements?)\b", "契約"),
    (r"\b(?:inspections?|inspect)\b", "検査"),
    (r"\b(?:warehouses?)\b", "倉庫"),
    (r"\b(?:bookings?|reservations?)\b", "予約"),
    (r"\b(?:deadlines?|due date)\b", "期限"),
    (r"\b(?:meetings?|conferences?)\b", "会議"),
    (r"\b(?:invoices?)\b", "請求書"),
    (r"\b(?:quotations?|estimates?)\b", "見積もり"),
    (r"\b(?:warranty|warranties)\b", "保証"),
    (r"\b(?:cancellation|cancel)\b", "キャンセル"),
]
TOPICS = [(re.compile(pattern, re.I), label) for pattern, label in _TOPICS]


def fragments(source):
    """Translate short grammatical prefixes without predicting their complements."""
    en = " ".join(source.lower().split())
    if re.match(r"^(?:sorry[, ]+i meant|correction)\b", en):
        return [("phrase", "訂正すると…")]
    if re.match(r"^(?:sorry[, ]+)?i mean(?:t)?\b", en):
        return [("phrase", "つまり…")]
    found = sorted((match.start(), label) for regex, label in TOPICS
                   if (match := regex.search(en)))
    if not found:
        return []
    start, subject = found[0]
    parts = [("topic", subject + "について…")]
    if en[:start] in ("the ", "our ", "your ", "") and re.match(
            r"[a-z]+ (?:is|was|will be|should be)\b", en[start:]):
        parts.append(("phrase", subject + "は…"))
    if subject == "価格" and re.match(r"^(?:the |our )?(?:unit price|price per unit)\b", en):
        parts.append(("phrase", "単価は…"))
    if subject == "注文" and re.match(r"^(?:the |our |your )?final order\b", en):
        parts.append(("phrase", "最終注文は…"))
    if subject == "出荷" and re.search(r"\bship\s+\d+\s+units?\b", en):
        parts.append(("topic", "出荷数量について…"))
    if (subject == "出荷" and re.search(r"\bif the carrier confirms the booking\b", en)
            and not re.search(r"\b(?:only|not|except|unless|even|cannot)\b|n['’]t\b", en)):
        parts.append(("phrase", "配送会社が予約を確認した場合…"))
    if en[:start] in ("if ", "if the ", "if our ", "if your "):
        if re.match(r"[a-z]+ takes longer than expected(?:[, .]|$)", en[start:]):
            parts.append(("phrase", subject + "が予想より長引く場合…"))
    if len(found) > 1 and parts[-1][0] == "topic":
        parts.append(("topic", subject + "・" + found[1][1] + "について…"))
    # Append context rather than scrolling the previous fragment out of view.
    # These are topics only, never instructions to act.
    kind, first = parts[-1]
    more = []
    for pattern, label in (
        (r"\b(?:contact|call|email) the customer\b", "顧客への連絡"),
        (r"\bask (?:them )?(?:if|whether) they (?:would )?prefer\b", "希望の確認"),
        (r"\b(?:the |our )?carrier confirms? the booking\b", "配送会社の予約確認"),
        (r"\b(?:receive|receives) the goods\b", "商品の受け取り"),
    ):
        if re.search(pattern, en) and not (label == "配送会社の予約確認" and "予約" in first):
            more.append(label)
            prefix = first.removesuffix("について…") + "・" if kind == "topic" else first + "　"
            parts.append((kind, prefix + "・".join(more) + "について…"))
            if len(more) == 2:
                break
    return parts


class ReadingPreview:
    """Pace elaborations only. Withdraw unsupported text without a timer."""
    def __init__(self):
        self.current = None
        self.since = 0

    def update(self, source, now):
        supported = fragments(source)
        if self.current in supported and now - self.since < 0.8:
            return self.current
        choice = supported[-1] if supported else None
        if choice != self.current:
            self.current, self.since = choice, now
        return choice
