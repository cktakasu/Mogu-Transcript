import unittest
from importlib.util import find_spec
from unittest.mock import patch

from tools.nano import FRAME, RATE, live, newest_due, read, references, requests
from tools.nano_report import p95, wer


class MetricsTests(unittest.TestCase):
    def test_currency_and_numbers(self):
        self.assertEqual(wer("One hundred and twenty dollars!", "$120"), 0)
        self.assertGreater(wer("fifty", "50", False), 0)
        self.assertEqual(wer("fifteen", "50"), 1)
        self.assertEqual(wer("not fifteen", "15"), 0.5)
        self.assertGreater(wer("120 dollars", "120"), 0)

    def test_edit_distance(self):
        self.assertEqual(wer("a b c", "c a b c"), 1 / 3)
        self.assertEqual(wer("a b c", ""), 1)
        self.assertEqual(p95(range(1, 21)), 19)

    def test_backlog(self):
        events = [(1, 0, n * RATE, n == 3) for n in range(1, 5)]
        self.assertEqual(newest_due(events, 0, 2.8), 1)
        self.assertEqual(newest_due(events, 0, 4.5), 2)

    def test_cut_reference(self):
        self.assertEqual(len(references("correction", 12 * RATE)), 3)


@unittest.skipUnless(find_spec("numpy"), "requires requirements-nano.txt")
class StreamTests(unittest.TestCase):
    def setUp(self):
        import numpy as np

        self.np = np

    def test_timing_and_window(self):
        wave = self.np.repeat([0.0, 0.1, 0.0], [RATE, RATE * 8, RATE])
        events = list(requests(wave))
        self.assertEqual(events[0], (1, RATE * 8 // 10, RATE * 18 // 10, False))
        self.assertEqual(events[-1], (1, RATE * 8 // 10, RATE * 96 // 10, True))
        for index, cur in enumerate(events[1:-1]):
            prev = events[index]
            self.assertEqual(cur[2] - prev[2], RATE // 2)
            self.assertLessEqual(cur[2] - cur[1], 6 * RATE)
        self.assertEqual(events[-2][2] - events[-2][1], 6 * RATE)

    def test_silence_and_eof(self):
        self.assertFalse(list(requests(self.np.zeros(RATE))))
        wave = self.np.repeat([-0.1, 0.0, 0.2], [FRAME, 30 * FRAME, 10])
        self.assertEqual([e[0] for e in requests(wave) if e[3]], [1, 2])

    def test_no_lookahead_and_slow_decoder(self):
        pcm = self.np.repeat([0.3, 0.0, 0.2, 0.0], [2 * RATE, RATE, 2 * RATE, RATE])
        now = 0

        def pause(seconds):
            nonlocal now
            now += seconds

        def decode(chunk):
            self.assertTrue(self.np.shares_memory(pcm[: round(now * RATE)], chunk))
            self.assertLessEqual(
                chunk.ctypes.data + chunk.nbytes,
                pcm.ctypes.data + round(now * RATE) * pcm.itemsize,
            )
            pause(2.5)
            return "test"

        with (
            patch("tools.nano.clock", lambda: now),
            patch("tools.nano.time.sleep", pause),
        ):
            events = list(live(pcm, decode))
        self.assertEqual([e["group"] for e in events if e["final"]], [1, 2])
        self.assertGreater(sum(e["skipped"] for e in events), 0)
        self.assertTrue(all(e["start"] >= e["request"] for e in events))

    def test_fixture_groups(self):
        for name, count in (("caption", 9), ("long", 6), ("correction", 3)):
            self.assertEqual(sum(e[3] for e in requests(read(name))), count)


class ReportTests(unittest.TestCase):
    def test_incomplete(self):
        from tools.nano_report import report

        with self.assertRaisesRegex(ValueError, "Incomplete"):
            report([])

    def test_missing_and_merged_intervals(self):
        import io
        from contextlib import redirect_stdout

        from tools.nano_report import report

        run = {"name": "caption", "run": 1}
        rows = [
            {
                "kind": "environment",
                "os": "test",
                "cpu": "test",
                "device": "cpu",
                "dtype": "float32",
                "threads": 4,
                "load": 1,
            },
            {"kind": "batch", **run, "duration": 38.5, "seconds": 1, "text": ""},
            {
                "kind": "segment",
                "name": "caption",
                "number": 1,
                "reference": "a",
                "text": "",
            },
            {
                "kind": "live",
                **run,
                "group": 1,
                "final": True,
                "audio_start": 19.12,
                "request": 25.24,
                "wait": 0,
                "stop": 26,
                "text": "test",
                "skipped": 2,
            },
            {"kind": "usage", **run, "wall_seconds": 26, "cpu_seconds": 10},
            {"kind": "complete", "peak_rss": 1},
        ]
        output = io.StringIO()
        with redirect_stdout(output):
            report(rows)
        self.assertIn("|6,7|暫定なし|1.365|", output.getvalue())
        self.assertEqual(output.getvalue().count("未検出"), 8)
