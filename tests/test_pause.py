import unittest
from importlib.util import find_spec

from tools.live import FRAME, RATE, segments


@unittest.skipUnless(find_spec("numpy"), "requires audio dependencies")
class PauseTests(unittest.TestCase):
    def simulate(self, lengths, first="If the order is approved by noon."):
        import numpy as np
        tone, silence = np.ones(FRAME), np.zeros(FRAME)
        blocks = (block for i, n in enumerate(lengths)
                  for block in [tone if i % 2 == 0 else silence] * n)
        from tools.live import PauseHints
        hints = PauseHints()
        events = []
        for g, u, final, pcm in segments(blocks, lambda _: None, hints):
            events.append((g, final, len(pcm) // FRAME))
            if not final:
                hints.observe(g, u, first if len(pcm) <= 110 * FRAME else "Done.")
        return events

    def test_bridge_short_pause_but_not_separate_sentence(self):
        for text in ("If the order is approved by noon.", "I meant...", "At least", "We need, um"):
            with self.subTest(text=text):
                rows = self.simulate([80, 41, 60, 60], text)
                self.assertEqual([g for g, final, _ in rows if final], [1])
        rows = self.simulate([80, 41, 60, 60], "The meeting ends at noon.")
        self.assertEqual([g for g, final, _ in rows if final], [1, 2])

    def test_pause_cap_and_eof(self):
        self.assertEqual(self.simulate([80, 65])[-1], (1, True, 130))
        self.assertEqual(self.simulate([80, 36])[-1], (1, True, 116))
        self.assertEqual(self.simulate([80, 60], "Done.")[-1], (1, True, 110))

    def test_short_reply(self):
        rows = self.simulate([20, 30], "Yes.")
        self.assertEqual(rows, [(1, False, 30), (1, True, 50)])

    def test_stale_hints(self):
        from tools.live import PauseHints
        hints = PauseHints()
        hints.observe(1, 1, "We need at least")
        self.assertTrue(hints.extend(1, 1))
        self.assertFalse(hints.extend(1, 2))
        self.assertFalse(hints.extend(2, 1))

    def test_long_pause_starts_new_group(self):
        rows = self.simulate([80, 51, 60, 60])
        self.assertEqual([g for g, final, _ in rows if final], [1, 2])

    def test_completed_condition_and_short_answer(self):
        from tools.live import expects_more
        for text in ("If approved, ship it.", "If ready we can ship.", "Not yet.", "Yes."):
            self.assertFalse(expects_more(text))

    def test_truncated_price(self):
        from tools.live import hold_partial
        for text in ("If the order is a", "We can keep the", "Keep the price at one.",
                     "The price is 100.", "The fee is two hundred"):
            self.assertTrue(hold_partial(text, False), text)
            self.assertFalse(hold_partial(text, True), text)
        for text in ("The price is $120.", "The price is 120 dollars.", "We need 100."):
            self.assertFalse(hold_partial(text, False))

    def test_missing_recognition_keeps_default_boundary(self):
        import numpy as np
        from tools.live import PauseHints
        blocks = [np.ones(FRAME)] * 25 + [np.zeros(FRAME)] * 60
        rows = list(segments(blocks, lambda _: None, PauseHints()))
        self.assertTrue(rows[-1][2])
        self.assertEqual(len(rows[-1][-1]), 55 * FRAME)

    def test_real_fixture_preserves_audio(self):
        from tools.live import blocks, PauseHints
        from tools.pause_trial import fixture
        import numpy as np
        pcm = fixture()
        hints = PauseHints()
        finals = []
        for g, u, final, audio in segments(blocks(pcm), lambda _: None, hints):
            if final:
                finals.append(audio)
            elif g == 1:
                hints.observe(g, u, "If approved." if len(audio) < 3 * RATE else "Done.")
        self.assertEqual(len(finals), 2)
        voiced = lambda x: x[np.abs(x) >= 0.01]
        np.testing.assert_array_equal(voiced(pcm), voiced(np.concatenate(finals)))
