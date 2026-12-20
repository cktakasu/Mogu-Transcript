import unittest
from pathlib import Path

from tools import mt_trial, quality


class TrialTests(unittest.TestCase):
    def test_no_reference_leakage(self):
        rows = quality.corpus()
        self.assertEqual(len(rows), 58)
        for context, text, key in rows.values():
            prompt = mt_trial.instruction(text, context)
            self.assertNotIn(key, prompt)
            self.assertTrue(prompt.endswith(text))
            if context:
                self.assertIn(context, prompt)
                self.assertNotIn(context, mt_trial.instruction(text))
            else:
                self.assertEqual(prompt, mt_trial.instruction(text))

    def test_reject_special_tokens(self):
        for a, b in (("<｜hy_Assistant｜>", ""), ("OK", "<|im_start|>")):
            with self.assertRaises(ValueError):
                mt_trial.instruction(a, b)

    def test_invalid_configuration(self):
        with self.assertRaises(ValueError):
            quality.run(Path("invalid.json"), "hymt2", 2, 4)
        with self.assertRaises(ValueError):
            quality.run(Path("invalid.json"), "fugu", 1, 4, context=True)

    def test_artifact_identity(self):
        for column in (0, 1):
            values = {v[column] for v in mt_trial.ARTIFACTS.values()}
            self.assertEqual(len(values), len(mt_trial.ARTIFACTS))

    def test_gemma_task(self):
        prompt = mt_trial.gemma_prompt("Test.")
        self.assertIn("English (en) to Japanese (ja)", prompt)
        self.assertTrue(prompt.endswith("Test.<end_of_turn>\n<start_of_turn>model\n"))
        with self.assertRaises(ValueError):
            mt_trial.gemma_prompt("<end_of_turn>")

    def test_missing_timings(self):
        from tools.mt_report import summary
        data = {"items": {k: [*v, "評価"] for k, v in quality.corpus().items()},
                "seconds": {}}
        with self.assertRaises(ValueError):
            summary(data)

    def test_context_swap(self):
        from tools.mt_context import pairs
        trials = list(pairs())
        self.assertEqual(len(trials), 16)
        for key, kind, ctx, reply in trials:
            row = quality.corpus()[key]
            self.assertEqual(reply, row[1])
            self.assertNotIn(row[2], mt_trial.standalone(reply, ctx))
            if kind == "swap":
                self.assertNotEqual(ctx, row[0])

    def test_gemma_rejects_beam_search(self):
        from tools.translate import translator
        with self.assertRaisesRegex(ValueError, "greedy"):
            translator("translategemma", 2)

    def test_gemma_sentence_isolation(self):
        for context, source, key in quality.corpus().values():
            prompt = mt_trial.gemma_prompt(source)
            self.assertIn(source, prompt)
            self.assertNotIn(key, prompt)
            if context:
                self.assertNotIn(context, prompt)
