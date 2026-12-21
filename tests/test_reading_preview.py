import unittest
from threading import Event

import numpy as np

from tools.live import FRAME, stream
from tools.latency import reading_times, summarize
from tools.reading_preview import ReadingPreview, fragments


class PreviewTests(unittest.TestCase):
    def test_no_claims_from_critical_words(self):
        for en in ("We can ship 50 units on Friday.", "We cannot ship 15 units.",
                   "We can ship only if the carrier confirms the booking.",
                   "Do not cancel the order.", "The price is $350.",
                   "Please pay by Friday at noon.", "Sorry, I meant 50 units, not 15."):
            with self.subTest(en=en):
                self.assertTrue(fragments(en))
                for _, text in fragments(en):
                    self.assertNotRegex(text, r"[0-9$]|金曜|正午|できます|した場合|してください")
        for en in ("We can.", "The ship is in port.", "Sorry.", "If the", ""):
            self.assertFalse(fragments(en))

    def test_no_repeated_booking_in_long_caption(self):
        source = ("We can ship only if the carrier confirms the booking "
                  "but the customer will not receive the goods until Monday.")
        self.assertEqual(fragments(source)[-1], ("topic", "出荷・予約・商品の受け取りについて…"))

    def test_pace_additions_but_drop_invalidated_fragments_immediately(self):
        preview = ReadingPreview()
        self.assertEqual(preview.update("The price", 0), ("topic", "価格について…"))
        self.assertEqual(preview.update("The price is 120", .4), ("topic", "価格について…"))
        self.assertEqual(preview.update("The price is 120 dollars", .85), ("phrase", "価格は…"))
        self.assertEqual(preview.update("The order", .9), ("topic", "注文について…"))
        self.assertIsNone(preview.update("", 1))
        self.assertEqual(preview.update("If the inspection takes longer than expected,", 1.1),
                         ("phrase", "検査が予想より長引く場合…"))

    def test_preview_never_becomes_a_translation(self):
        rows = []
        ready = Event()

        def blocks():
            yield from [np.ones(FRAME)] * 20
            self.assertTrue(ready.wait(5))
            yield from [np.zeros(FRAME)] * 30

        def send(kind, **row):
            if kind == "caption":
                rows.append(row)
                if row.get("reading_preview"):
                    ready.set()

        stream(blocks(), lambda _: "The price is $100.", lambda _: "100円です。",
               send, interval_ms=400, retranslate=True, protect=True)
        self.assertEqual(rows[0]["reading_preview"], "価格は…")
        self.assertTrue(rows[-1]["closed"])
        self.assertTrue(rows[-1]["flags"])
        self.assertNotIn("reading_preview", rows[-1])
        self.assertTrue(all(not row["japanese"] and not row["translation_final"] for row in rows))

    def test_reading_times_separate_topic_phrase_and_model(self):
        events = []
        for t, kind, text in [(600, "topic", "価格について…"), (1010, "topic", "価格について…"),
                              (1500, "phrase", "価格は…"), (3300, None, "価格は120ドルです。")]:
            events.append(dict(stage="caption", at_ms=t, group=1, start_ms=100,
                               japanese="" if kind else text, preview_kind=kind,
                               reading_preview=text if kind else "", closed=not kind, flags=[]))
        row = summarize(events, [(1, .1, 2.5, "The price is $120.")])[0]
        self.assertEqual((row["first_visible_ms"], row["first_read_ms"], row["first_phrase_ms"],
                          row["first_ms"], row["final_ms"]), (500, 900, 1400, 3200, 800))
        self.assertIsNone(reading_times(events[:1], 100)["first_phrase_ms"])
