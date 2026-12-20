import json
import re
import unittest
from pathlib import Path
from xml.etree import ElementTree

from tools.captions import Captions, display_status, review, scenes, timeline

WINDOWS = Path(__file__).resolve().parents[1] / "windows"


class CaptionTests(unittest.TestCase):
    def test_revisions_and_correction(self):
        c = Captions()
        c.recognize(0, 1, 1, False, "We can ship 5")
        c.translate(0, 1, 1, "5台出荷できます")
        row = c.recognize(0, 1, 2, True, "We can ship 50")
        self.assertFalse(row.japanese)
        self.assertIsNone(c.translate(0, 1, 1, "古い訳"))
        c.translate(0, 1, 2, "50台出荷できます")
        self.assertIsNone(c.translate(0, 1, 2, "重複"))
        self.assertIsNone(c.recognize(0, 1, 3, True, "wrong"))
        c.recognize(0, 2, 1, True, "Sorry, I meant 15")
        self.assertEqual(c.rows[1].japanese, "50台出荷できます")
        self.assertEqual(len(c.rows), 2)

    def test_prefix_only(self):
        c = Captions()
        c.recognize(0, 1, 1, False, "We can ship.")
        c.translate(0, 1, 1, "出荷可能")
        for i, text in enumerate(["We can ship 5", "We can ship 50 on Friday"], 2):
            row = c.recognize(0, 1, i, False, text)
            self.assertEqual(row.status, "前の暫定訳・更新中")
            self.assertEqual(row.japanese, "出荷可能")
        self.assertIsNone(c.translate(0, 1, 2, "5台"))
        self.assertFalse(c.recognize(0, 1, 4, False, "We cannot ship").japanese)
        self.assertFalse(c.recognize(0, 1, 5, True, "We can ship").japanese)

    def test_source_switch_and_failure(self):
        c = Captions()
        c.recognize(0, 1, 1, True, "old")
        epoch = c.switch()
        self.assertFalse(c.rows)
        c.recognize(epoch, 1, 1, True, "new")
        self.assertIsNone(c.translate(0, 1, 1, "旧音源"))
        self.assertIsNone(c.recognize(0, 2, 1, False, "old"))
        r = c.translate(epoch, 1, 1, None)
        self.assertEqual((r.english, r.status), ("new", "翻訳失敗"))

    def test_time_order_and_cancel(self):
        def event(i, start, stop):
            return {
                "group": 1,
                "update": i,
                "asr": start,
                "stop": stop,
                "final": i == 3,
                "cancelled": stop is None,
                "text": str(i),
                "ja": str(i),
            }

        events = [event(3, 3, 4), event(2, 2, None), event(1, 1, 5)]
        rows = list(timeline(events))
        self.assertEqual([r["at"] for r in rows], [1, 2, 3, 4])
        self.assertEqual(rows[-1]["japanese"], "3")
        with self.assertRaises(ValueError):
            list(timeline([event(3, 1, None)]))
        with self.assertRaises(ValueError):
            list(timeline([event(1, 2, 1)]))
        with self.assertRaises(ValueError):
            scenes([])

    def test_critical_terms(self):
        examples = [
            (
                "I meant fifty units, not fifteen.",
                "50台ではなく15台",
                "１５台ではなく５０台",
            ),
            ("by noon on Thursday", "木曜午後まで", "木曜正午まで"),
            (
                "The shipping date, not the delivery date.",
                "配達日ではなく配達日",
                "配達日ではなく出荷日",
            ),
            ("$120 per unit before tax", "税込120ドル", "税抜で1台あたり120ドル"),
            ("no additional cost", "追加料金あり", "追加費用なし"),
            ("Ship 25 units", "125台を出荷", "25台を出荷"),
            ("new quotation", "新しい引用", "再見積もり"),
        ]
        for en, bad, good in examples:
            with self.subTest(en=en):
                self.assertTrue(review(en, bad))
                self.assertFalse(review(en, good))

    def test_english_ui_and_japanese_settings(self):
        data = json.loads((WINDOWS / "demo.json").read_text(encoding="utf-8"))
        for scene in data:
            self.assertTrue(scene["label"].startswith("Demo"))
            for row in scene["frames"]:
                self.assertEqual(row["display_status"], display_status(row["status"], row["flags"]))
                self.assertNotRegex(row["display_status"], r"[ぁ-龠]")
        self.assertIn("Check negation of 15", data[0]["frames"][-1]["display_status"])
        self.assertEqual(display_status("要確認", ["金曜日を確認"]), "Review · Check Friday")
        ui = ElementTree.parse(WINDOWS / "Preview.xaml")
        self.assertEqual(ui.find(".//*[@Name='Play']").get("Content"), "Play")
        self.assertIn("自動保存", ui.find(".//*[@Name='AutoSave']").get("Content"))

    def test_demo(self):
        data = json.loads((WINDOWS / "demo.json").read_text(encoding="utf-8"))
        self.assertEqual(len(data), 3)
        for scene, count in zip(data, (3, 9, 6)):
            times = [e["at"] for e in scene["frames"]]
            self.assertEqual(times, sorted(times))
            rows = {e["group"]: e for e in scene["frames"]}
            self.assertEqual(len(rows), count)
            for row in rows.values():
                self.assertTrue(row["final"] and row["japanese"])
                self.assertEqual(
                    tuple(row["flags"]), review(row["english"], row["japanese"])
                )
        self.assertIn("15の否定を確認", data[0]["frames"][-1]["flags"])

    def test_wpf_named_controls(self):
        xaml = ElementTree.parse(WINDOWS / "Preview.xaml")
        names = {e.get("Name") for e in xaml.iter() if e.get("Name")}
        script = (WINDOWS / "Preview.ps1").read_text(encoding="utf-8-sig")
        self.assertEqual(names, set(re.findall(r"\$ui\.(\w+)", script)))
