import unittest

import numpy as np

from tools.nano import RATE
from tools.rolling import ClauseTranslator, RollingDecoder, missing_details


class RollingTests(unittest.TestCase):
    def test_short_tail_and_independent_final(self):
        calls = []
        replies = iter(["The order ships from Osaka on Monday",
                        "ships from Osaka on Monday morning.",
                        "The order ships from Tokyo on Monday morning."])

        def decode(pcm):
            calls.append(len(pcm))
            return next(replies)

        decoder = RollingDecoder(decode)
        marks = []
        pcm = np.zeros(9 * RATE)
        decoder(1, pcm[:6*RATE], False, marks.append)
        middle = decoder(1, pcm[:7*RATE], False, marks.append)
        self.assertEqual(middle, "The order ships from Osaka on Monday morning.")
        self.assertIn("Tokyo", decoder(1, pcm, True, marks.append))
        self.assertEqual(calls, [6 * RATE, 6 * RATE, 9 * RATE])

    def test_unknown_overlap_forces_refresh(self):
        replies = iter(["One two three four.", "A different phrase", "Fresh.", "New."])
        decoder = RollingDecoder(lambda _: next(replies))
        pcm = np.zeros(9 * RATE)
        marks = []
        for n in range(6, 10):
            actual = decoder(2 if n == 9 else 1, pcm[:n*RATE], False, marks.append)
            if n == 7:
                self.assertIsNone(actual)
        self.assertEqual(marks, ["whole", "window", "unaligned", "whole", "whole"])

    def test_only_reuse_matching_clauses_within_group(self):
        calls, marks = [], []
        engine = ClauseTranslator(lambda t: calls.append(t) or ("50台出荷できます。" if "50" in t else "15台出荷できます。"))
        src = "We can ship 50 units, but the warehouse will close."
        for group, text in [(1, src), (1, src), (1, src.replace("50", "15")), (2, src)]:
            engine(group, text, marks.append)
        self.assertEqual(len(calls), 7)
        self.assertEqual(marks.count("reuse_clause"), 1)
        for x in ("We can ship, but only if the carrier agrees.",
                  "If they agree, we can ship, but the date will change."):
            engine(3, x, marks.append)
            self.assertEqual(calls[-1], x)

    def test_context_and_missing_roles(self):
        calls, marks = [], []
        engine = ClauseTranslator(lambda t: calls.append(t) or "予約を確認しました。")
        en = "We ship if the carrier confirms the booking, but the warehouse will close."
        for _ in range(2):
            result = engine(1, en, marks.append)
            self.assertTrue(missing_details(en, result))
        self.assertNotIn("reuse_clause", marks)
        self.assertIn("shipping company", calls[0])
        self.assertFalse(missing_details(en, "運送会社が予約を確認すれば出荷します。"))
        ask = "Please ask whether they prefer air or sea."
        self.assertTrue(missing_details(ask, "空輸または船便で送ります。"))
        self.assertFalse(missing_details(ask, "空輸と船便のどちらを希望するか尋ねてください。"))
        engine(1, "Please ask if you prefer air or sea.", marks.append)
        self.assertEqual(calls[-1], "Please ask if you prefer air or sea.")

    def test_repeated_phrase_has_no_unique_join(self):
        replies = iter(["The order is ready the order is ready", "The order is ready"])
        decoder = RollingDecoder(lambda _: next(replies))
        pcm = np.zeros(7 * RATE)
        decoder(1, pcm[:6 * RATE], False, lambda _: None)
        self.assertIsNone(decoder(1, pcm, False, lambda _: None))

    def test_warning_on_missing_role_and_original_unchanged(self):
        from tools.live import stream
        from tools.nano import FRAME

        en = "We ship if the carrier confirms the booking."
        rows = []
        stream([np.ones(FRAME)], lambda _: en, lambda _: "予約が確認されれば出荷します。",
               lambda kind, **r: rows.append(r) if kind == "caption" else None, rolling=True)
        self.assertEqual(rows[-1]["english"], en)
        self.assertIn("運送会社の動作主を確認", rows[-1]["flags"])
        self.assertFalse(rows[-1]["translation_final"])
        self.assertTrue(rows[-1]["closed"])

    def test_detected_shipping_company_is_not_missing(self):
        source = "We ship if the carrier confirms the booking."
        self.assertFalse(missing_details(source, "配送会社が予約を確認すれば出荷します。"))

    def test_do_not_cache_flagged_translation(self):
        marks = []
        engine = ClauseTranslator(lambda text: "商品を出荷します。")
        for _ in range(2):
            engine(1, "We can ship 50 units, but the warehouse will close.", marks.append)
        self.assertNotIn("reuse_clause", marks)

    def test_ambiguity_clears_old_translation(self):
        from threading import Event
        from tools.live import stream
        from tools.nano import FRAME

        seen = Event()
        rows = []
        def source():
            for _ in range(11):
                yield from [np.ones(FRAME)] * 30
                self.assertTrue(seen.wait(5))
                seen.clear()

        def emit(kind, **row):
            if kind == "caption":
                rows.append(row)
                if not row["pending"]:
                    seen.set()

        def decode(pcm):
            if len(pcm) == 6 * RATE and len(rows) >= 11:
                return "Unrelated words here."
            return "The order is ready."

        stream(source(), decode, lambda text: "注文の準備ができました。", emit,
               rolling=True, interval_ms=600)
        self.assertTrue(any(r["update"] == 11 and not r["japanese"] and not r["pending"]
                            for r in rows))
        self.assertTrue(rows[-1]["closed"])

    def test_prioritize_only_repeated_independent_contrast(self):
        from tools.rolling import stable_contrast
        prefix = "We can ship 50 units on Friday"
        text = prefix + ", but the customer will not receive them until Monday."
        earlier = prefix + ", but the customer."
        self.assertTrue(stable_contrast(text, earlier, prefix))
        self.assertFalse(stable_contrast(text, earlier.replace("50", "15"), prefix))
        self.assertFalse(stable_contrast(earlier, earlier, prefix))
        self.assertFalse(stable_contrast(prefix + ", but only if confirmed.", earlier, prefix))
        self.assertFalse(stable_contrast("If approved, " + text, "If approved, " + earlier,
                                         "If approved, " + prefix))

    def test_stream_reuses_completed_draft_prefix(self):
        from threading import Event
        from tools.live import stream
        from tools.nano import FRAME

        seen = Event()
        prefix = "We can ship goods on Friday"
        full = prefix + ", but the customer will not receive the goods until Monday."
        replies = iter([prefix + ", but the customer.",
                        full + " Because the", full])
        marks = []
        calls = []

        def source():
            for _ in range(2):
                yield from [np.ones(FRAME)] * 30
                self.assertTrue(seen.wait(5))
                seen.clear()

        def emit(kind, **row):
            if kind == "caption" and not row["pending"]:
                seen.set()

        def translate(text):
            calls.append(text)
            return "金曜日に出荷できます。" if text.startswith("We") else "月曜日まで届きません。"

        stream(source(), lambda _: next(replies), translate, emit, rolling=True,
               trace=lambda stage, *args: marks.append(stage), interval_ms=600)
        self.assertIn("reuse_clause", marks, calls)
