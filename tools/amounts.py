"""Conservative normalization of English integer prices in translation input."""

import re

_SMALL = [
    "zero",
    "one",
    "two",
    "three",
    "four",
    "five",
    "six",
    "seven",
    "eight",
    "nine",
    "ten",
    "eleven",
    "twelve",
    "thirteen",
    "fourteen",
    "fifteen",
    "sixteen",
    "seventeen",
    "eighteen",
    "nineteen",
]
_TENS = ["twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]
_VALUES = {word: n for n, word in enumerate(_SMALL)}
_VALUES.update({word: 10 * n for n, word in enumerate(_TENS, 2)})
_WORD = "|".join(_VALUES)
_PRICE = re.compile(
    rf"\b((?:(?:{_WORD}|hundred|and)[ -]+)*(?:{_WORD}|hundred))"
    r"(?= +(?:dollars?|euros?|pounds?|yen)\b)",
    re.IGNORECASE,
)


def _value(words):
    total = 0
    if len(words) >= 2 and words[1] == "hundred" and 1 <= _VALUES.get(words[0], 0) <= 9:
        total = _VALUES[words[0]] * 100
        words = words[2:]
        if not words:
            return total
        if words[0] == "and":
            words = words[1:]
    if len(words) == 1 and words[0] in _VALUES:
        return total + _VALUES[words[0]]
    if (
        len(words) == 2
        and _VALUES.get(words[0], 0) >= 20
        and 1 <= _VALUES.get(words[1], 0) <= 9
    ):
        return total + _VALUES[words[0]] + _VALUES[words[1]]
    return None


def prices(text):
    def replace(m):
        if re.search(
            r"(?:\d|\b(?:million|billion|thousand|point|minus|negative|half|a|an))[- ]+$",
            text[: m.start()],
            re.IGNORECASE,
        ):
            return m[0]
        amount = _value(m[1].lower().replace("-", " ").split())
        return str(amount) if amount is not None else m[0]

    return _PRICE.sub(replace, text)


# A bare prefix such as "the price at one" may grow into "one hundred
# and twenty dollars". Only defer partials with an explicit price cue.
_BARE_PRICE = re.compile(
    rf"\b(?:price|fee|cost|rate)\s+(?:is|at|of|to)\s+"
    rf"(?:\d+(?:[.,]\d+)*|(?:{_WORD}|hundred|thousand)"
    rf"(?:[ -]+(?:{_WORD}|hundred|thousand|and))*)[,.!?\s]*$",
    re.I,
)


def unfinished_price(text):
    return bool(_BARE_PRICE.search(text))

# For checking only. Do not rewrite the translation input or the transcript.
_COUNT_WORDS = re.compile(
    rf"\b(?:{_WORD})(?:[ -]hundred(?:[ -]and)?|[ -](?:{_WORD}))*\b", re.I
)


def numeric_evidence(text):
    def replace(match):
        value = _value(match[0].lower().replace("-", " ").split())
        return str(value) if value is not None else match[0]

    return _COUNT_WORDS.sub(replace, text)
