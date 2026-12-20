import unittest
from importlib.util import find_spec

from tools import fugu
from tools.amounts import prices
from tools.captions import review
from tools.live import hold_ordinal
from tools.translate import translator


class FuguTests(unittest.TestCase):
    def test_prices(self):
        for source, target in [
            ("one hundred and twenty dollars per unit", "120 dollars per unit"),
            ("Nine hundred ninety-nine euros", "999 euros"),
            ("twenty seven pounds", "27 pounds"),
            ("Sixty yen", "60 yen"),
        ]:
            self.assertEqual(prices(source), target)
            self.assertEqual(prices(target), target)
        for source in (
            "one thousand two hundred dollars",
            "one point five euros",
            "fifty units, not fifteen",
            "one hundred and two cartons",
            "two million and three dollars",
            "1.50 dollars",
            "a hundred dollars",
        ):
            self.assertEqual(prices(source), source)

    def test_business_flags(self):
        for en, bad, good in [
            (
                "85 euros per person, including tax",
                "税込85ユーロです",
                "税込1人85ユーロです",
            ),
            ("85 euros", "85ドル", "85ユーロ"),
            ("No earlier than Saturday", "土曜日までに", "早くても土曜日"),
            (
                "Reduce the order by 12 units to 68.",
                "12単位から68単位に減らします。",
                "12台減らし68台にする",
            ),
            ("Friday afternoon", "火曜の午後", "金曜の午後"),
            ("one hundred and twenty dollars", "単価100ドル/20ドル", "120ドル"),
        ]:
            with self.subTest(en=en):
                self.assertTrue(review(en, bad))
                self.assertFalse(review(en, good))

    def test_hold_only_partial_ordinals(self):
        for text in ["We can ship fifth.", "The 21st", "First,"]:
            self.assertTrue(hold_ordinal(text, False))
            self.assertFalse(hold_ordinal(text, True))
        for text in ["We can ship 15 units", "The fifth day", "We can ship 50."]:
            self.assertFalse(hold_ordinal(text, False))

    @unittest.skipUnless(
        fugu.PATH.exists() and find_spec("ctranslate2"), "optional FuguMT files"
    )
    def test_real_price_translation(self):
        fugu.check()
        translate = translator("fugu-prices", 4, 1)
        for text in (
            "The price is one hundred and twenty dollars per unit before tax.",
            "we can keep the price at one hundred and twenty dollars per unit.",
        ):
            result = translate(text)
            self.assertIn("120ドル", result)
            self.assertNotIn("100ドル", result)
