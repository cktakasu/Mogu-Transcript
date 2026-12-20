import unittest
from importlib.util import find_spec
from unittest.mock import Mock, patch

from tools.translate import merge, replay
from tools.translation_report import report, summarize


class MergeTests(unittest.TestCase):
    def test_preserve_prefix_and_replace_unstable_tail(self):
        self.assertEqual(
            merge(
                "We can ship 50 units on Friday if the carrier can.",
                "Units on Friday, if the carrier confirms the booking.",
            ),
            "We can ship 50 units on Friday if the carrier confirms the booking.",
        )

    def test_ambiguous_or_missing_overlap(self):
        self.assertIsNone(merge("we need a quote we need a quote", "we need a quote"))
        self.assertIsNone(merge("the order is delayed", "ship it now"))
        self.assertIsNone(merge("please send the final report", ""))

    def test_partial_first_word(self):
        self.assertEqual(
            merge(
                "We can ship fifty units on Friday if",
                "fty units on Friday if approved",
            ),
            "We can ship fifty units on Friday if approved",
        )

    def test_missing_metrics(self):
        with self.assertRaises(ValueError):
            report([])
        final = {
            "group": 1,
            "final": True,
            "request": 4.6,
            "origin": 0.8,
            "asr": 5,
            "stop": 5.5,
            "ja": "終了",
        }
        group = summarize([final], [(1, 1, 2, "one"), (2, 2.2, 4, "two")])[0]
        self.assertEqual(group["numbers"], [1, 2])
        self.assertEqual(group["end"], 1.5)
        self.assertIsNone(group["first"])


@unittest.skipUnless(find_spec("numpy"), "requires numpy")
class ReplayTests(unittest.TestCase):
    def simulate(self, pcm, decode, translate):
        now = 0

        def advance(seconds):
            nonlocal now
            now += seconds

        def recognize(chunk):
            self.assertLessEqual(
                chunk.ctypes.data + chunk.nbytes,
                pcm.ctypes.data + round(now * 22050) * pcm.itemsize,
            )
            return decode(chunk)

        with (
            patch("tools.translate.clock", lambda: now),
            patch("tools.translate.time.sleep", advance),
        ):
            return list(replay(pcm, recognize, translate))

    def test_cache_is_per_utterance(self):
        import numpy as np

        pcm = np.repeat([0.2, 0.0, 0.3, 0.0], [44100, 22050, 44100, 22050])
        translate = Mock(return_value="テスト")
        rows = self.simulate(pcm, lambda x: "test", translate)
        self.assertEqual(translate.call_count, 2)
        self.assertEqual([e["group"] for e in rows if e["final"]], [1, 2])
        self.assertTrue(all(e["ja"] == "テスト" for e in rows))

    def test_no_overlap_redecodes_whole_utterance(self):
        import numpy as np

        pcm = np.ones(22050 * 8)

        def decode(chunk):
            return "full" if len(chunk) > 6 * 22050 else "short"

        rows = self.simulate(pcm, decode, str)
        self.assertTrue(rows[-1]["fallback"])
        self.assertEqual(rows[-1]["text"], "full")
        self.assertTrue(rows[-1]["final"])


class PipelineTests(unittest.TestCase):
    def test_cancel_stale_pending_translation_keep_all_finals(self):
        from threading import Event

        from tools.translate import pipeline

        started, wake = Event(), Event()

        def translate(text):
            if text == "start":
                started.set()
                self.assertTrue(wake.wait(5))
            return text.upper()

        def source():
            yield {"text": "start", "group": 1, "final": False}
            self.assertTrue(started.wait(5))
            yield {"text": "stale", "group": 1, "final": False}
            yield {"text": "one", "group": 1, "final": True}
            yield {"text": "two", "group": 2, "final": True}
            wake.set()

        result = list(pipeline(source(), translate, 0, True))
        self.assertEqual([e["ja"] for e in result], ["START", "", "ONE", "TWO"])
        self.assertTrue(result[1]["cancelled"])
        self.assertIsNone(result[1]["stop"])
        self.assertTrue(all(not e["cancelled"] for e in result if e["final"]))

    def test_parallel_error_is_observable(self):
        from tools.translate import pipeline

        def fail(_):
            raise RuntimeError("translation failed")

        with self.assertRaisesRegex(RuntimeError, "translation failed"):
            list(pipeline([{"text": "one", "group": 1, "final": True}], fail, 0, True))
