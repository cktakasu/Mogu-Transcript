"""Small, model-independent checks. Never generate or rewrite a translation."""

import re

# Only normalize complete counts with an explicit counter, for inspection.
DIGITS = "〇一二三四五六七八九"
COUNT = re.compile(
    r"(?<![\d〇零一二三四五六七八九十百千万億兆])"
    r"([一二三四五六七八九]?十[一二三四五六七八九]?|[一二三四五六七八九])"
    r"(?=個|台|箱|枚|席|ユニット|単位)"
)


def normalize_counts(text):
    def convert(match):
        value = match[1]
        if "十" not in value:
            return str(DIGITS.index(value))
        tens, ones = value.split("十")
        return str(10 * DIGITS.index(tens or "一") + DIGITS.index(ones or "〇"))

    return COUNT.sub(convert, text)


# Only suppress incomplete provisional turns. A final still needs translation.
OPEN_TAIL = re.compile(
    r"\b(?:i mean|i meant|make that|not|unless|only if|if|until|"
    r"(?:more|less|fewer) than|at least|at most|no earlier than)[\s.,!?]*$",
    re.I,
)


def invalidates_prefix(prefix, current):
    suffix = current[len(prefix):]
    if set(suffix).intersection({
        "if", "unless", "provided", "only", "except", "not", "sorry",
        "actually", "until", "instead", "correction", "rather", "excluding",
    }):
        return True
    # Include two previous words for a cue split across recognition updates.
    tail = " ".join(current[max(0, len(prefix) - 2):])
    return bool(suffix and re.search(
        r"\b(?:as long as|i mean|i meant|make that|or fewer|or more|or less|"
        r"no earlier|no later|at least|at most|more than|less than)\b", tail
    ))


def necessary_condition(ja):
    if re.search(r"[月火水木金土日]曜(?:日)?(?:のみ|だけ)", ja):
        return "曜日と条件の限定範囲を確認"
    if not re.search(r"限[りるら]|(?:場合|とき|時)(?:に)?(?:のみ|だけ)|必要|必須|条件|なければ.{0,30}できな", ja):
        return "必要条件の限定を確認"
    return None


def check_scope(en, ja):
    if re.search(r"\b(?:not|won['’]t|can['’]t|doesn['’]t)\s+\w+\s+until\b", en):
        if re.search(r"[月火水木金土日]曜(?:日)?(?:に(?:は)?|は)[^。、]{0,12}"
                     r"(?:届か|到着し|受け取れ|納品され)(?:ない|ません|ず)", ja):
            yield "到着可能日と否定の範囲を確認"
    if re.fullmatch(r"not yet[.! ]*", en.strip()):
        if re.search(r"まだ(?:で(?:は|も)|じゃ)(?:ない|ありません)|[?]$|ですか。?$|ましたか。?$", ja):
            yield "未完了の返答を確認"


# Retain just the unambiguous action, never the previous question or audio.
ACTIONS = {
    "ship": r"出荷|発送",
    "inspect": r"検査|検品",
    "approve": r"承認",
    "receive": r"受領|受け取",
}


def question_action(english):
    text = english.lower().strip()
    match = re.match(
        r"^(?:when can you|did you|have you)\s+"
        r"(ship(?:ped)?|inspect(?:ed)?|approved?|received?)\b", text
    )
    if not match or re.search(r"\b(?:and|or|but)\b|[?!.]\s+\w", text[match.end():]):
        return None
    return next(action for action in ACTIONS if match[1].startswith(action))


def contradicts(action, english, japanese):
    if not action or not re.fullmatch(
        r"(?:not yet|we can do it(?: on \w+)?)[.! ]*", english.strip(), re.I
    ):
        return False
    # A natural ellipsis such as まだです is valid.
    return any(name != action and re.search(pattern, japanese)
               for name, pattern in ACTIONS.items())
