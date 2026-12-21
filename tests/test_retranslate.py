import unittest
from threading import Event

import numpy as np

from tools.latency_report import draft_changes
from tools.live import FRAME, evolving_source, stream


class RetranslationTests(unittest.TestCase):
    def test_keep_safe_prefix_until_number_and_unit_agree(self):
        wrong = "We can ship 15 years."
        good = "We can ship 15 units."
        self.assertEqual(evolving_source(wrong, ""), "We can ship")
        self.assertEqual(evolving_source(good, wrong), "We can ship")
        self.assertEqual(evolving_source(good, good), good)
        self.assertEqual(evolving_source(good, good + " Not 50."), good)
        self.assertEqual(evolving_source("We can ship 50 units.", good), "We can ship")

    def test_new_context_replaces_provisional_assertion(self):
        source = "We can ship on Friday"
        for tail in ("only if", "but only", "unless", "except", "not", "sorry", "I meant"):
            self.assertEqual(evolving_source(source + " " + tail, source), "")
        qualified = source + " only if payment arrives."
        self.assertEqual(evolving_source(qualified, source), qualified)
        self.assertEqual(evolving_source("I meant 50 units, not 50.", ""), "")
        corrected = "I meant 50 units, not 15."
        self.assertEqual(evolving_source(corrected, ""), corrected)

    def test_same_row_retranslated_and_closed_once(self):
        updates = ["We can ship.", "We can ship 15 years.", "We can ship 15 units.",
                   "We can ship 15 units on Friday.", "We can ship 15 units only if",
                   "We can ship 15 units only if payment arrives.",
                   "We can ship 50 units only if payment arrives."]
        replies = iter(updates)
        seen = Event()
        frames = []

        def blocks():
            for _ in updates[:-1]:
                yield from [np.ones(FRAME)] * 20
                self.assertTrue(seen.wait(5))
                seen.clear()

        def emit(kind, **row):
            if kind == "caption" and not row["pending"]:
                frames.append(row)
                seen.set()

        stream(blocks(), lambda _: next(replies), lambda t: "訳 " + t, emit,
               interval_ms=400, retranslate=True)
        self.assertEqual([r["english"] for r in frames], updates)
        self.assertEqual({r["group"] for r in frames}, {1})
        self.assertEqual([r["closed"] for r in frames], [False] * 6 + [True])
        self.assertEqual(frames[1]["japanese"], "訳 We can ship")
        self.assertIn("15 units on Friday", frames[3]["japanese"])
        self.assertEqual(frames[4]["japanese"], "")
        self.assertIn("only if payment", frames[5]["japanese"])
        self.assertIn("50 units", frames[-1]["japanese"])

    def test_count_changes_but_skip_repeats_finals_and_blanks(self):
        events = [dict(stage="caption", group=1, final=False, at_ms=i*200, japanese=text)
                  for i, text in enumerate(["訳", "訳", "改訂", "", "訂正"])]
        events.append(dict(events[-1], final=True, japanese="確定", at_ms=1000))
        stats = draft_changes(events)
        self.assertEqual(stats["revision_gaps_ms"], [400])
        self.assertEqual(stats["draft_withdrawals"], 1)

    def test_number_becomes_usable_when_unit_arrives(self):
        self.assertEqual(evolving_source("We can ship fifth.", "We can."), "We can ship")
        self.assertEqual(evolving_source("Sorry, I meant...", "Sorry."), "Sorry.")
        self.assertEqual(evolving_source("Sorry, I meant 50.", "Sorry, I meant..."), "Sorry.")
        complete = "Sorry, I meant 50 units."
        self.assertEqual(evolving_source(complete, "Sorry, I meant 50."), complete)
        self.assertFalse(evolving_source(complete[:-1] + ", not.", complete))

    def test_late_positive_draft_cannot_replace_new_negation(self):
        started, withdrawn = Event(), Event()
        replies = iter(["We can ship.", "We can not", "We cannot ship."])
        frames = []

        def source():
            yield from [np.ones(FRAME)] * 20
            self.assertTrue(started.wait(5))
            yield from [np.ones(FRAME)] * 20
            self.assertTrue(withdrawn.wait(5))

        def translate(text):
            if text == "We can ship.":
                started.set()
                self.assertTrue(withdrawn.wait(5))
                return "出荷できます。"
            return "出荷できません。"

        def emit(kind, **row):
            if kind == "caption":
                frames.append(row)
                if row["update"] == 2 and not row["pending"]:
                    withdrawn.set()

        stream(source(), lambda _: next(replies), translate, emit,
               interval_ms=400, retranslate=True)
        self.assertTrue(withdrawn.is_set())
        self.assertNotIn("出荷できます。", [row["japanese"] for row in frames])
        self.assertEqual(frames[-1]["japanese"], "出荷できません。")
        self.assertTrue(frames[-1]["closed"])

    def test_profile_defaults_and_explicit_overrides(self):
        from argparse import Namespace
        from tools.live import translation_profile

        def settings(**overrides):
            args = Namespace(model=None, interval_ms=None, silence_ms=None, threads=None,
                             mt_threads=None, fugu_beam=None, rolling=False,
                             final_model=None, retranslate=False)
            vars(args).update(overrides)
            translation_profile(None, args)
            return args

        base = settings()
        self.assertEqual((base.model, base.interval_ms, base.threads), ("qwen", 800, 4))
        quick = settings(retranslate=True)
        self.assertTrue(quick.rolling)
        self.assertEqual((quick.model, quick.interval_ms, quick.silence_ms, quick.threads,
                          quick.mt_threads, quick.fugu_beam), ("fugu-prices", 400, 600, 2, 1, 1))
        self.assertEqual(settings(retranslate=True, interval_ms=600).interval_ms, 600)
