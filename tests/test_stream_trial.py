import unittest
from threading import Event

import numpy as np

from tools.live import FRAME, draft_source, segments, stream


class StreamTrialTests(unittest.TestCase):
    def test_interval_and_silence(self):
        for interval in (400, 600, 800):
            for silence in (400, 600):
                blocks = [np.ones(FRAME)] * 40 + [np.zeros(FRAME)] * 30
                tasks = list(segments(blocks, lambda _: None, interval_ms=interval, silence_ms=silence))
                self.assertEqual(len(tasks[0][3]), FRAME * interval // 20)
                self.assertEqual(len(tasks[-1][3]), FRAME * (40 + silence // 20))
                self.assertTrue(tasks[-1][2])

    def test_draft_holds_unstable_amounts(self):
        a, b = "We can ship 15 years.", "We can ship 15 units."
        self.assertEqual(draft_source(a), "")
        self.assertEqual(draft_source(b, a), "")
        self.assertEqual(draft_source(b, b), b)
        for unsafe in ("Sorry.", "We can ship only if", "I meant 50 units, not 50."):
            self.assertEqual(draft_source(unsafe, unsafe), "")

    def test_draft_clause_preserves_full_source(self):
        draft = "The goods arrived, and the"
        self.assertEqual(draft_source(draft), "The goods arrived")
        self.assertFalse(draft_source("We can ship, but not yet"))
        self.assertEqual(draft_source("The goods arrived. Send 20 units."), "The goods arrived")
        rows = self.run_turn(draft, "The goods arrived, and the bill is paid.")
        self.assertEqual(rows[1]["english"], draft)
        self.assertEqual(rows[1]["japanese"], "draft The goods arrived")
        self.assertTrue(rows[-1]["closed"])

    def run_turn(self, first, last):
        shown = Event()
        rows = []

        def source():
            yield from [np.ones(FRAME)] * 30
            if not shown.wait(5):
                raise TimeoutError("Draft did not appear")
            yield from [np.zeros(FRAME)] * 30

        def emit(kind, **row):
            if kind == "caption":
                rows.append(row)
                if row["japanese"]:
                    shown.set()

        texts = iter([first, last])
        stream(source(), lambda _: next(texts), lambda text: "draft " + text, emit,
               early=True, interval_ms=600, final_translate=lambda text: "final " + text)
        return rows

    def test_dual_model_does_not_certify_draft(self):
        rows = self.run_turn("Yes.", "Yes.")
        self.assertEqual([r["japanese"] for r in rows if r["closed"]], ["final Yes."])
        self.assertEqual(rows[-2]["japanese"], "draft Yes.")
        self.assertTrue(rows[-2]["pending"])
        self.assertFalse(rows[-2]["translation_final"])

    def test_translation_is_published_while_next_decode_is_busy(self):
        translating, decoding, published = Event(), Event(), Event()

        def source():
            yield from [np.ones(FRAME)] * 30
            self.assertTrue(translating.wait(5))
            yield from [np.zeros(FRAME)] * 30

        def decode(audio):
            if len(audio) > 30 * FRAME:
                decoding.set()
                self.assertTrue(published.wait(5))
            return "Confirmed."

        def translate(text):
            translating.set()
            self.assertTrue(decoding.wait(5))
            return "確認済みです。"

        def send(kind, **row):
            if kind == "caption" and not row["final"] and row["japanese"]:
                published.set()

        stream(source(), decode, translate, send, early=True, interval_ms=600)
        self.assertTrue(published.is_set())

    def test_conditional_pause_extension_is_configurable(self):
        from tools.live import PauseHints

        for extension in (800, 1000):
            hints = PauseHints()
            audio = [np.ones(FRAME)] * 30 + [np.zeros(FRAME)] * 60
            for group, update, final, samples in segments(
                    audio, lambda _: None, hints, interval_ms=600, silence_ms=400,
                    extended_ms=extension):
                hints.observe(group, update, "We can ship only if")
            self.assertTrue(final)
            self.assertEqual(len(samples), (30 + extension // 20) * FRAME)

    def test_new_condition_withdraws_draft(self):
        rows = self.run_turn("We can ship.", "We can ship only if you agree.")
        self.assertEqual(rows[-2]["japanese"], "")
        self.assertEqual(rows[-1]["japanese"], "final We can ship only if you agree.")
