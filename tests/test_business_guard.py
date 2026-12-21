import unittest
from threading import Event

import numpy as np

from tools.amounts import numeric_evidence
from tools.live import FRAME, stream
from tools.latency import summarize


def replay(english, japanese):
    frames = []
    stream([np.ones(FRAME)], lambda _: english, lambda _: japanese,
           lambda kind, **row: frames.append(row) if kind == "caption" else None,
           retranslate=True, protect=True)
    return frames


class GuardTests(unittest.TestCase):
    def test_business_terms_with_matching_numbers_and_days(self):
        for en, bad, good in [
            ("We can ship 50 units on Friday if the booking is confirmed by noon.",
             "正午以降に予約が確定した場合、金曜日に50台出荷できます。",
             "正午までに予約が確定した場合、金曜日に50台出荷できます。"),
            ("We can ship on Friday and deliver on Monday.",
             "月曜日に出荷し、金曜日に納品できます。", "金曜日に出荷し、月曜日に納品できます。"),
            ("The price is 120 dollars per unit excluding tax.",
             "税込で1台当たり120ドルです。", "税抜で1台当たり120ドルです。"),
            ("The price is 120 dollars per unit including tax.",
             "税込ではなく税抜で1台当たり120ドルです。", "税込で1台当たり120ドルです。"),
            ("We will deliver 50 units on Monday morning.",
             "月曜日の午後に50台納品します。", "月曜日の午前に50台納品します。"),
            ("We can ship on Friday if you approve.",
             "承認しなければ金曜に発送できます。", "承認すれば金曜に発送できます。"),
        ]:
            with self.subTest(en=en):
                frames = replay(en, bad)
                self.assertTrue(all(not frame["japanese"] for frame in frames))
                self.assertIn("withheld", frames[-1]["display_status"])
                self.assertEqual(replay(en, good)[-1]["japanese"], good)

    def test_do_not_publish_suspect_translations(self):
        for en, ja in [
            ("Send more than 200 units.", "200台以上送ってください。"),
            ("Send more than twenty units.", "20台以上送ってください。"),
            ("We have not approved it.", "承認しました。"),
            ("We approved it.", "承認しません。"),
            ("Do not cancel the shipment.", "出荷をキャンセルしてください。"),
            ("Thank you.", "100ドルです。"),
            ("Make that 84 cartons, not 48.", "48ではなく84カートンを作ろう。"),
            ("The fee is $90.", "料金は90円です。"),
            ("The fee is 90 dollars.", "料金は90ドルと100ドルです。"),
            ("I meant fifty units, not fifteen.", "50台ではなく15台です。"),
            ("Expect delivery no earlier than Monday.", "月曜日までに配送します。"),
            ("We can ship only if the carrier confirms.", "発送できます。"),
            ("Friday is the shipping date, not the delivery date.", "金曜日は配送日であり、配送日ではありません。"),
            ("Reduce the order by 12 units to 68.", "68台減らして12台にします。"),
            ("See the new page.", "New.comを参照してください。"),
        ]:
            with self.subTest(en=en):
                frames = replay(en, ja)
                self.assertTrue(all(not r["japanese"] for r in frames))
                last = frames[-1]
                self.assertTrue(last["closed"])
                self.assertFalse(last["translation_final"])
                self.assertEqual(last["english"], en)
                self.assertIn("withheld", last["display_status"])
                self.assertTrue(last["flags"])

    def test_acceptable_examples(self):
        for en, ja in [
            ("We can ship 15 units on Friday.", "金曜日に15台出荷できます。"),
            ("Send more than 200 units.", "200台を超える数量を送ってください。"),
            ("I meant fifty units, not fifteen.", "15台ではなく50台です。"),
            ("Reduce the order by 12 units to 68.", "12台減らして68台にします。"),
            ("Thank you.", "ありがとうございます。"),
        ]:
            with self.subTest(en=en):
                last = replay(en, ja)[-1]
                self.assertEqual(last["japanese"], ja, last["flags"])
                self.assertTrue(last["translation_final"])

    def test_stable_number_disappearing_at_close_requires_review(self):
        self.assertEqual(numeric_evidence("one hundred and twenty dollars"), "120 dollars")
        seen = Event()
        rows = []
        inputs = iter(["15 units.", "fifteen units.", "Ready.", "50 units."])

        def blocks():
            for _ in range(3):
                yield from [np.ones(FRAME)] * 20
                self.assertTrue(seen.wait(5))
                seen.clear()

        def send(kind, **row):
            if kind == "caption":
                rows.append(row)
                if not row["pending"]:
                    seen.set()

        stream(blocks(), lambda _: next(inputs), lambda _: "50台です。", send,
               interval_ms=400, retranslate=True, protect=True)
        self.assertTrue(all(not r["japanese"] for r in rows))
        self.assertIn("音声認識の数値変更を確認", rows[-1]["flags"])

    def test_withheld_is_never_a_latency_success(self):
        frames = replay("The fee is $20.", "20円です。")
        events = [dict(stage="caption", at_ms=1100, **r) for r in frames]
        row = summarize(events, [(1, 0, 1, "The fee is $20.")])[0]
        self.assertEqual(row["error"], "withheld")
        self.assertIsNone(row["final_ms"])
        self.assertEqual(row["decision_ms"], 100)

    def test_asr_negation_conflict(self):
        from tools.business_guard import RecognitionEvidence
        evidence = RecognitionEvidence()
        evidence.observe("We did not approve")
        evidence.observe("We did not approve it on Tuesday.")
        self.assertTrue(evidence.conflict("We approved it on Tuesday."))
        self.assertIsNone(evidence.conflict("We did not approve it on Tuesday."))

    def test_single_delivery_is_not_an_extra_quantity(self):
        last = replay("A single delivery of 50 units.", "50台を1回の配送でお届けします。")[-1]
        self.assertTrue(last["translation_final"], last)

    def test_ordinary_draft_stays_live_and_risky_revision_is_withdrawn(self):
        seen = Event()
        rows = []
        inputs = iter(["Thank you.", "Thank you, but only if", "Thank you, but only if approved."])

        def blocks():
            for _ in range(2):
                yield from [np.ones(FRAME)] * 20
                self.assertTrue(seen.wait(5))
                seen.clear()

        def send(kind, **row):
            if kind == "caption" and not row["pending"]:
                rows.append(row)
                seen.set()

        stream(blocks(), lambda _: next(inputs), lambda _: "ありがとうございます。", send,
               interval_ms=400, retranslate=True, protect=True)
        self.assertEqual(rows[0]["japanese"], "ありがとうございます。")
        self.assertEqual(rows[1]["display_status"], "Checking details…")
        self.assertFalse(rows[1]["japanese"])
        self.assertFalse(rows[2]["japanese"])
        self.assertTrue(rows[2]["closed"])

    def test_scope_and_financial_terms(self):
        for en, ja in [
            ("Neither service nor support is included.", "サービスもサポートも含まれていません。"),
            ("We can ship unless the carrier cancels.", "運送会社がキャンセルしない限り出荷できます。"),
            ("The deposit is 30 dollars and the balance is 70 dollars.", "前金は30ドルで、残金は70ドルです。"),
        ]:
            with self.subTest(en=en):
                self.assertTrue(replay(en, ja)[-1]["translation_final"])
        for en, ja in [
            ("The deposit is 30 dollars and the balance is 70 dollars.", "預金は30ドルで、残高は70ドルです。"),
            ("There are 3 pallets with 12 boxes each.", "12箱のパレットが3つあります。"),
            ("If either certificate expires, stop.", "両方の証明書が切れた場合は停止します。"),
        ]:
            with self.subTest(en=en):
                self.assertFalse(replay(en, ja)[-1]["japanese"])
