import unittest
from hashlib import sha256
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory

from tools.business import cases
from tools.business_report import table
from tools.captions import review
from tools.live import audio_blocks, blocks, segments, stream
from tools.nano import FRAME, read, requests
from tools.translate import translator, verify


class TextTests(unittest.TestCase):
    def test_independent(self):
        rows = cases()
        self.assertEqual(len(rows), 46)
        self.assertFalse(
            {r["english"] for r in rows[:30]} & {r["english"] for r in rows[30:]}
        )
        self.assertEqual(len({r["key"] for r in rows[:30]}), 30)

    def test_reject_incomplete(self):
        with self.assertRaises(ValueError):
            table([])
        env = {"kind": "environment", "models": ["qwen"], "os": "test", "threads": 1}
        with self.assertRaises(ValueError):
            table([env, {"kind": "complete"}])
        records = [env, {"kind": "load", "model": "qwen", "seconds": 1}]
        for i, row in enumerate(cases(), 1):
            records.append(
                dict(kind="case", model="qwen", number=i, ja="", seconds=1, **row)
            )
        with self.assertRaises(ValueError):
            table(records)
        records.append({"kind": "complete"})
        self.assertEqual(table(records).count("【空訳】"), 46)
        records[2] = records[3]
        with self.assertRaises(ValueError):
            table(records)

    def test_quantity_limits(self):
        english = "We can waive the fee if you order more than 200 units."
        self.assertIn(
            "200の境界条件を確認",
            review(english, "200個以上ご注文の場合、費用を免除いたします。"),
        )
        self.assertFalse(review(english, "200個を超える場合に免除可能です。"))
        self.assertFalse(review("No more than 200 units", "200個以下"))
        self.assertTrue(review("Less than 200 units", "200個以下"))
        self.assertFalse(review("At least 200 units", "２００台以上"))
        self.assertTrue(review("We moved the launch", "出荷日を変更しました"))

    def test_bad_weights(self):
        with TemporaryDirectory() as path:
            file = Path(path) / "model"
            file.write_bytes(b"not the model")
            with self.assertRaises(ValueError):
                verify(file, sha256(b"expected").hexdigest())
        with self.assertRaises(ValueError):
            translator("remote", 1)


@unittest.skipUnless(
    find_spec("numpy") and find_spec("scipy"), "requires audio dependencies"
)
class AudioTests(unittest.TestCase):
    def test_stereo(self):
        import numpy as np

        for rate in [44100, 48000]:
            raw = np.tile(np.array([0, 16384], dtype="<i2"), (rate // 10, 1)).tobytes()
            chunks = list(audio_blocks(raw, 2, rate))
            self.assertEqual([len(b) for b in chunks], [FRAME] * 5)
            self.assertAlmostEqual(float(chunks[2].mean()), 0.25, places=3)
            with self.assertRaises(ValueError):
                list(audio_blocks(raw[:-1], 2, rate))

    def test_fixture_boundaries(self):
        for name in ("correction", "caption", "long"):
            pcm = read(name)
            result = list(segments(blocks(pcm), lambda _: None))
            expected = list(requests(pcm, step_frames=40, silence_limit=10))
            self.assertEqual(
                [(g, final) for g, _, final, _ in result],
                [(g, f) for g, _, _, f in expected],
            )

    def test_continuous_limit(self):
        import numpy as np

        tone = np.ones(FRAME, dtype="f")
        result = list(segments([tone] * 1501, lambda _: None))
        self.assertEqual(
            [(g, len(x)) for g, _, f, x in result if f], [(1, 1500 * FRAME), (2, FRAME)]
        )

    def test_caption_time_tracks_first_voice_even_after_translation(self):
        import numpy as np

        quiet, speech = np.zeros(FRAME), np.ones(FRAME)
        rows = []
        stream(
            [quiet] * 15 + [speech] * 2 + [quiet] * 35 + [speech],
            lambda pcm: "Testing",
            lambda text: "試験",
            lambda kind, **row: rows.append(row) if kind == "caption" else None,
        )
        self.assertEqual([(r["group"], r["start_ms"]) for r in rows if r["closed"]],
                         [(1, 300), (2, 1040)])
        for r in rows:
            self.assertEqual(r["start_ms"], {1: 300, 2: 1040}[r["group"]])

    def test_stream_error_is_visible(self):
        import numpy as np

        rows = []

        def fail(text):
            raise ValueError("failure")

        stream(
            [np.ones(FRAME)],
            lambda pcm: "Testing",
            fail,
            lambda k, **r: rows.append(r) if k == "caption" else None,
        )
        self.assertEqual([r["status"] for r in rows], ["翻訳中", "翻訳失敗"])
        self.assertTrue(rows[-1]["final"])


class ObservationTests(unittest.TestCase):
    def test_boundaries(self):
        from tools.acceptance import score

        rows = [
            {
                "number": str(i),
                "category": r["category"],
                "first_s": "2",
                "end_s": "2",
                "updates_s": "0.8;1.2",
                "critical": "0",
                "mismatch": "0",
                "overwrite": "0",
                "A": str(int(i > 6)),
                "B": "1",
                "C": "1",
            }
            for i, r in enumerate(cases()[:30], 1)
        ]
        for r in rows[:3]:
            r["first_s"] = "NA"
        self.assertTrue(score(rows)["pass_sheet"])
        rows[3]["first_s"] = "2.001"
        self.assertFalse(score(rows)["pass_sheet"])
        rows[3]["first_s"] = "1"
        rows[3]["critical"] = "1"
        self.assertFalse(score(rows)["pass_sheet"])
        rows[3]["critical"] = ""
        with self.assertRaises(ValueError):
            score(rows)
        with self.assertRaises(ValueError):
            score(rows[1:])
