"""Optional bounded ASR drafts and conservative reuse within one utterance."""
import re

from tools.captions import review
from tools.nano import RATE
from tools.translate import merge


class RollingDecoder:
    def __init__(self, decode):
        self.decode = decode
        self.group = None
        self.text = ""
        self.length = 0

    def __call__(self, group, pcm, final, mark):
        # The final is always independently decoded from the complete utterance.
        window = 6 * RATE
        overlap = self.length - (len(pcm) - window)
        if (not final and group == self.group and self.text and
                len(pcm) > window and overlap >= 3 * RATE):
            mark("window")
            tail = self.decode(pcm[-window:])
            text = merge(self.text, tail)
            if not text:
                # Never show an unaligned tail. Refresh the anchor at the next update.
                self.text = ""
                mark("unaligned")
                return None
        else:
            mark("whole")
            text = self.decode(pcm)
        self.group, self.length, self.text = group, len(pcm), text
        return text


# Keep a condition with its consequence. Split only at an explicit independent
# contrast, never "but only if", "but not", corrections, or a pronoun alone.
CONTRAST = re.compile(
    r",\s+but\s+(?=(?:the|our|your|their)\s+[a-z-]+\s+"
    r"(?:will|can|cannot|must|has|is|does|should)\b)", re.I)
CARRIER = re.compile(r"\b(?:the |our |your )?carrier\s+(?:confirms?|approves?|cancels?)\b", re.I)
ASK = re.compile(r"\bask (?:whether|if) they (?:would )?prefer\b", re.I)


def stable_contrast(text, previous, target):
    """Only prioritize a repeated prefix once the second subject and verb are known."""
    boundary = CONTRAST.search(text)
    return bool(boundary and text[:boundary.start()] == target
                and previous.startswith(target + ",")
                and not re.match(r"^(?:if|unless|provided)\b", target, re.I))


def missing_details(source, result):
    flags = []
    if CARRIER.search(source) and not re.search(r"運送|運輸|配送会社|配送業者|輸送業者|キャリア|運搬業者", result):
        flags.append("運送会社の動作主を確認")
    if ASK.search(source) and not re.search(r"尋ね|聞い|伺|確認|問い|質問", result):
        flags.append("希望を尋ねる指示を確認")
    return tuple(flags)


class ClauseTranslator:
    """One instance per model, used only by the single translation worker."""
    def __init__(self, translate):
        self.translate = translate
        self.group = None
        self.cache = {}

    def __call__(self, group, text, mark):
        if group != self.group:
            self.group = group
            self.cache.clear()
        parts = CONTRAST.split(text, maxsplit=1)
        if len(parts) == 2 and (len(parts[0].split()) < 4 or
                                re.match(r"^(?:if|unless|provided)\b", text, re.I)):
            parts = [text]
        results = []
        for index, part in enumerate(parts):
            # Only reuse an exact independent first clause, including numbers.
            key = part.removesuffix(".") if index == 0 else None
            if len(parts) == 2 and key in self.cache:
                mark("reuse_clause")
                value = self.cache[key]
            else:
                source = part
                if CARRIER.search(source) and re.search(r"\b(ship|shipping|goods|delivery|booking|shipment)\b", source, re.I):
                    source = re.sub(r"\bcarrier\b(?=\s+(?:confirms?|approves?|cancels?)\b)",
                                    "shipping company", source, flags=re.I)
                question = ASK.search(source)
                if question and re.search(r"\bor\b", source[question.end():], re.I):
                    source = ASK.sub("ask them whether they would prefer", source, count=1)
                if len(parts) == 2 and index == 0:
                    source += "."
                value = self.translate(source).strip()
                if not value:
                    return ""
                if (key and (len(parts) == 2 or part.endswith("."))
                        and not missing_details(part, value) and not review(part, value)):
                    if len(self.cache) >= 8:
                        self.cache.pop(next(iter(self.cache)))
                    self.cache[key] = value
            results.append(value)
        if len(results) == 2:
            mark("contrast")
            return results[0].rstrip("。") + "。ただし、" + results[1]
        return results[0]
