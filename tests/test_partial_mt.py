import unittest
from threading import Event

import numpy as np

from tools.business_guard import concerns
from tools.latency import summarize
from tools.latency_report import metrics
from tools.live import FRAME, segments, stream
from tools.partial_mt import select


class PartialTests(unittest.TestCase):
    def test_first_snapshot_and_short_tail(self):
        for count, lengths in [(50, [30, 50, 50]), (15, [15])]:
            jobs = list(segments([np.ones(FRAME)] * count, lambda _: None,
                                 onset_ms=600, interval_ms=400))
            self.assertEqual([len(j[3]) // FRAME for j in jobs], lengths)
            self.assertTrue(jobs[-1][2])

    def test_critical_complements_and_hallucinations(self):
        for text in ("We can ship.", "We cannot ship.", "We can ship only if",
                     "The final order.", "Do not pay.", "Unless the order is approved"):
            self.assertIsNone(select(text, text))
        span = select("The price is not 120 dollars.", "")
        self.assertEqual(span.source, "The price is")
        self.assertEqual(span.render("価格は"), "価格は…")
        for ja in ("価格は120円です。", "価格は承認済みです", "割引は", "無料です", ""):
            self.assertFalse(span.render(ja))
        self.assertTrue(list(concerns("The final order.", "最終命令。")))

    def test_repeated_condition_only(self):
        prefix = "If the order is approved"
        self.assertIsNone(select(prefix, "If the order"))
        self.assertIsNone(select("If the order is not approved", prefix))
        span = select(prefix + " by Friday", prefix)
        self.assertEqual(span.render("ご注文が承認された場合"), "ご注文が承認された場合…")
        self.assertFalse(span.render("ご注文が承認されました。"))

    def test_model_fragment_never_closes_as_full_translation(self):
        ready = Event()
        frames = []
        inputs = []

        def blocks():
            yield from [np.ones(FRAME)] * 20
            self.assertTrue(ready.wait(3))

        def translate(text):
            inputs.append(text)
            return "価格は" if text == "The price is" else "価格は120円です。"

        def send(kind, **row):
            if kind == "caption":
                frames.append(row)
                if row.get("preview_kind") == "partial_mt":
                    ready.set()

        stream(blocks(), lambda _: "The price is 120 dollars.", translate, send,
               interval_ms=400, protect=True, retranslate=True)
        self.assertEqual(inputs, ["The price is", "The price is 120 dollars."])
        self.assertTrue(frames[-1]["closed"])
        self.assertTrue(frames[-1]["flags"])
        self.assertNotIn("reading_preview", frames[-1])
        self.assertFalse(any(r["japanese"] for r in frames))

    def test_model_time_excludes_topic_and_fixed_phrase(self):
        events = [dict(stage="caption", group=1, at_ms=t, start_ms=0, closed=False,
                       japanese="", reading_preview="価格は…", preview_kind=k, flags=[])
                  for t, k in [(400, "topic"), (600, "phrase"), (900, "partial_mt")]]
        events.append(dict(stage="caption", group=1, at_ms=1900, start_ms=0,
                           closed=True, japanese="価格は10円です。", flags=[]))
        rows = summarize(events, [(1, 0, 1, "The price is 10 yen."), (2, 2, 3, "Missing")])
        self.assertEqual(rows[0]["first_engine_ms"], 900)
        self.assertEqual(rows[0]["first_ms"], 1900)
        result = metrics(dict(before=None, after=None, rows=rows, jobs=[], events=[]))
        self.assertEqual(result["total"], 2)
        self.assertEqual(result["within_1s"]["first_engine_ms"], 1)
        self.assertEqual(result["within_1s"]["first_ms"], 0)

    def test_preview_context_does_not_disappear(self):
        from tools.partial_mt import with_context
        from tools.reading_preview import fragments
        en = ("If the inspection takes longer than expected, contact the customer "
              "and ask whether they would prefer a refund.")
        clause = "検査にかかる時間が予想以上に長い場合…"
        kind, text = with_context(clause, fragments(en)[-1])
        self.assertEqual(kind, "partial_mt")
        self.assertEqual(text, clause + "　顧客への連絡・希望の確認について…")

    def test_qualifier_revokes_conditional_and_wrong_sense_rejected(self):
        en = "We can ship if the carrier confirms the booking"
        self.assertIsNotNone(select(en, en))
        self.assertIsNone(select(en.replace(" if", " only if"), en))
        self.assertTrue(list(concerns("This is the second live caption.", "これが2度目の生放送である。")))
        self.assertFalse(select("Good morning. We can ship.", "Good morning.").render("こんばんは"))

    def test_compatible_revisions_paced_but_negation_revokes(self):
        ready = Event()
        frames = []
        texts = iter(["This is a test.", "This is a test of audio.", "This is not a test.", "This is not a test."])

        def blocks():
            for _ in range(3):
                yield from [np.ones(FRAME)] * 20
                self.assertTrue(ready.wait(3))
                ready.clear()

        def send(kind, **row):
            if kind == "caption" and not row["pending"]:
                frames.append(row)
                ready.set()

        stream(blocks(), lambda _: next(texts),
               lambda en: "これはテストです。" if en == "This is a test." else "これは音声テストです。",
               send, interval_ms=400, protect=True, retranslate=True)
        self.assertEqual([r["japanese"] for r in frames], ["これはテストです。"] * 2 + ["", ""])
        self.assertTrue(frames[-1]["flags"])

    def test_request_cannot_become_a_commitment(self):
        self.assertTrue(list(concerns("Send the drawings.", "図面を送信します。")))
        self.assertFalse(list(concerns("Send the drawings.", "図面を送ってください。")))
        self.assertFalse(list(concerns("We will send the drawings.", "図面を送信します。")))

    def test_pacing_has_a_limit_and_never_delays_a_correction(self):
        from tools.captions import Caption
        from tools.live import pace_extension
        a = Caption(1, 1, False, "This is a test.", "これはテストです。", pending=False)
        changed = "This is a test of audio."
        self.assertEqual(pace_extension(a, changed, a.english, .9), a.english)
        self.assertEqual(pace_extension(a, changed, changed, .9), changed)
        self.assertEqual(pace_extension(a, changed, a.english, 1.2), changed)
        for revised in ("This is not a test.", "This is a test only if", "This is a test excluding audio"):
            self.assertEqual(pace_extension(a, revised, "", .1), revised)

    def test_carrier_condition_is_not_a_shipping_promise(self):
        en = "We can ship if the carrier confirms the booking."
        span = select(en, en)
        self.assertEqual(span.render("運送会社が予約を確認した場合。"), "運送会社が予約を確認した場合…")
        self.assertFalse(span.render("運送会社が予約を確認しました。"))

    def test_delayed_price_cannot_overwrite_a_changed_subject(self):
        started, revised = Event(), Event()
        frames = []
        texts = iter(["The price is 10.", "Do not cancel the contract.",
                      "Do not cancel the contract."])

        def blocks():
            yield from [np.ones(FRAME)] * 20
            self.assertTrue(started.wait(3))
            yield from [np.ones(FRAME)] * 20
            self.assertTrue(revised.wait(3))

        def translate(text):
            if text == "The price is":
                started.set()
                self.assertTrue(revised.wait(3))
                return "価格は"
            return "契約をキャンセルしないでください。"

        def send(kind, **row):
            if kind == "caption":
                frames.append(row)
                if row["update"] == 2:
                    revised.set()

        stream(blocks(), lambda _: next(texts), translate, send, interval_ms=400,
               retranslate=True, protect=True)
        self.assertFalse(any("価格" in r.get("reading_preview", "") for r in frames if r["update"] >= 2))
        self.assertTrue(frames[-1]["translation_final"])
