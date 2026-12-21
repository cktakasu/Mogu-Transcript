import unittest

from tools import fastmt
from tools.translate import translator


class FastTranslationTests(unittest.TestCase):
    def test_prompt_matches_cat_conversation(self):
        for key in ("cat08", "cat14", "cat33"):
            prompt, stop = fastmt.prompt(key, "We can ship 15 units.")
            self.assertEqual(prompt, "<|user|>Translate the following English text into Japanese."
                                     "\n\nWe can ship 15 units.</s><|assistant|>")
            self.assertIn("</s>", stop)

    def test_pfml3_target_and_stop(self):
        prompt, stop = fastmt.prompt("plamo2", "Not today.")
        self.assertIn("input<|plamo:msg|>Not today.<|plamo:tag|>output", prompt)
        self.assertTrue(prompt.endswith("lang<|plamo:val|>ja<|plamo:msg|>"))
        self.assertEqual(stop, ["<|plamo:tag|>", "<|plamo:bos|>"])

    def test_reject_special_tokens_and_non_greedy(self):
        for key in fastmt.FILES:
            for token in ("<|assistant|>", "<|plamo:msg|>", "</s>", "<s>"):
                with self.assertRaises(ValueError):
                    fastmt.prompt(key, token)
            with self.assertRaises(ValueError):
                translator(key, 4)

    @unittest.skipUnless((fastmt.LOCAL.parent / "fastmt" / "cat-tokenizer.json").exists(),
                         "Optional CAT tokenizer not installed")
    def test_official_cat_encoding(self):
        prompt, _ = fastmt.prompt("cat08", "We will ship 50 units on Friday.")
        for key in ("cat08", "cat14"):
            self.assertEqual(fastmt.encoder(key, None)(prompt),
                             [9, 17443, 347, 276, 766, 304, 2313, 1716, 469, 271, 4611,
                              272, 25, 25, 470, 364, 10598, 271, 292, 274, 5457, 319,
                              3055, 272, 2, 8])


class SpeedReportTests(unittest.TestCase):
    def test_missing_output_does_not_count_as_fast(self):
        from tools.mt_compare import audio_stats

        run = dict(before=None, after=None, rows=[
            dict(number=i, first_ms=100, final_ms=t)
            for i, t in enumerate([None, 2000, 2001], 1)])
        result = audio_stats(run, "correction")
        self.assertEqual(result["complete"], 2)
        self.assertEqual(result["within_2s"], 1)
        with self.assertRaises(ValueError):
            audio_stats(run, "long")

    def test_require_identical_corpus_and_all_timings(self):
        from tools.mt_compare import sentence_stats
        from tools.quality import corpus

        data = dict(mode="sentence", before=None, after=None,
                    items={key: [*row, ""] for key, row in corpus().items()},
                    seconds={key: .01 for key in corpus()})
        self.assertEqual(sentence_stats(data)["missing"], len(corpus()))
        data["seconds"].pop("B01")
        with self.assertRaises(ValueError):
            sentence_stats(data)
