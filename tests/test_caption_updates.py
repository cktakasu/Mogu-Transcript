import unittest

from tools.captions import Captions


class UpdateTests(unittest.TestCase):
    def test_promote_identical_source_without_flicker(self):
        c = Captions()
        c.recognize(0, 1, 1, False, "Monday.")
        c.translate(0, 1, 1, "月曜です。")
        row = c.recognize(0, 1, 2, True, "Monday.")
        self.assertEqual(row.status, "原文確定")
        self.assertEqual(row.japanese, "月曜です。")
        self.assertTrue(row.translation_final)
        self.assertIsNone(c.translate(0, 1, 2, "火曜日です。"))

    def test_final_source_does_not_commit_previous_translation(self):
        c = Captions()
        c.recognize(0, 1, 1, False, "We can ship")
        c.translate(0, 1, 1, "出荷できます")
        row = c.recognize(0, 1, 2, True, "We can ship on Friday.")
        self.assertFalse(row.translation_final)
        self.assertFalse(row.closed)
        self.assertIsNone(c.translate(0, 1, 1, "古い訳"))
        result = c.translate(0, 1, 2, "金曜に出荷できます")
        self.assertTrue(result.translation_final)
        self.assertTrue(result.closed)

    def test_released_final_cannot_reopen(self):
        c = Captions()
        c.recognize(0, 1, 1, True, "Yes")
        c.translate(0, 1, 1, "はい")
        c.rows.pop(1)
        self.assertIsNone(c.recognize(0, 1, 2, False, "No"))
        c.switch()
        self.assertIsNotNone(c.recognize(1, 1, 1, False, "No"))

    def test_incomplete_condition_at_silence(self):
        c = Captions()
        c.recognize(0, 1, 1, True, "We can ship unless")
        r = c.translate(0, 1, 1, "出荷できない場合を除きます")
        self.assertIn("発言の続きに注意", r.flags)
        self.assertFalse(r.translation_final)
        self.assertTrue(r.closed)


class LiveUpdateTests(unittest.TestCase):
    def test_backlog_keeps_last_recording(self):
        import numpy as np
        from tools.live import FRAME, stream

        from threading import Event
        decoding, captured = Event(), Event()

        def source():
            try:
                yield from [np.ones(FRAME)] * 40
                if not decoding.wait(5):
                    raise TimeoutError("No decode")
                yield from [np.ones(FRAME)] * 880
            finally:
                captured.set()

        def decode(_):
            decoding.set()
            if not captured.wait(5):
                raise TimeoutError("No backlog")
            return "Yes."

        frames = []
        stream(source(), decode, lambda _: "はい。",
               lambda kind, **row: frames.append(row) if kind == "caption" else None)
        self.assertEqual([r["update"] for r in frames if r["closed"]], [24])

    def test_inflight_reuse_and_revision(self):
        import numpy as np
        from threading import Event
        from tools.live import FRAME, stream

        for final_text in ("Yes.", "No."):
            with self.subTest(final_text=final_text):
                started, release = Event(), Event()
                calls, rows = [], []

                def source():
                    yield from [np.ones(FRAME)] * 40
                    if not started.wait(5):
                        raise TimeoutError("No partial translation started")
                    yield from [np.zeros(FRAME)] * 30

                def translate(text):
                    calls.append(text)
                    started.set()
                    if not release.wait(5):
                        raise TimeoutError("Final not published")
                    return {"Yes.": "はい。", "No.": "いいえ。"}[text]

                def send(kind, **row):
                    if kind == "caption":
                        rows.append(row)
                        if row["final"]:
                            release.set()

                texts = iter(["Yes.", final_text])
                stream(source(), lambda _: next(texts), translate, send)
                self.assertEqual(calls, ["Yes."] if final_text == "Yes." else ["Yes.", "No."])
                self.assertEqual([r["japanese"] for r in rows if r["japanese"]],
                                 ["はい。"] if final_text == "Yes." else ["いいえ。"])
                self.assertTrue(rows[-1]["translation_final"])


class CompletionTests(unittest.TestCase):
    def test_promotion_preserves_warning(self):
        c = Captions()
        text = "Monday."
        c.recognize(0, 1, 1, False, text)
        partial = c.translate(0, 1, 1, "木曜です。")
        final = c.recognize(0, 1, 2, True, text)
        self.assertTrue(final.closed)
        self.assertFalse(final.translation_final)
        self.assertEqual(final.flags, partial.flags)
        self.assertEqual(final.status, "要確認")

    def test_failed_partial_is_not_reused(self):
        c = Captions()
        c.recognize(0, 1, 1, False, "Yes")
        c.translate(0, 1, 1, "")
        self.assertTrue(c.recognize(0, 1, 2, True, "Yes").pending)
        failed = c.translate(0, 1, 2, "")
        self.assertTrue(failed.closed)
        self.assertFalse(failed.translation_final)

    def test_punctuation_change_requires_translation(self):
        c = Captions()
        c.recognize(0, 1, 1, False, "Ready.")
        c.translate(0, 1, 1, "準備完了です。")
        self.assertTrue(c.recognize(0, 1, 2, True, "Ready?").pending)
