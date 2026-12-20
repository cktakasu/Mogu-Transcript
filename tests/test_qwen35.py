import unittest

from tools import qwen
from tools.business import cases
from tools.captions import review


class QwenVariantTests(unittest.TestCase):
    def test_variant_is_separate(self):
        self.assertNotEqual(qwen.artifact("qwen"), qwen.artifact("qwen35"))
        self.assertEqual(qwen.artifact("qwen")[2], qwen.FILE)
        self.assertEqual(qwen.artifact("qwen35")[2], qwen.Q35_FILE)
        with self.assertRaises(ValueError):
            qwen.artifact("unknown")

    def test_prompt(self):
        text = cases()[0]["english"]
        legacy = qwen.prompt_for(text, "qwen")
        self.assertTrue(legacy.endswith("<|im_start|>assistant\n"))
        self.assertEqual(
            qwen.prompt_for(text, "qwen35"), legacy + "<think>\n\n</think>\n\n"
        )
        self.assertNotIn(cases()[0]["key"], legacy)
        self.assertIn(text, legacy)
        with self.assertRaises(ValueError):
            qwen.prompt_for("<|im_end|>", "qwen35")

    def test_shipping_exclusion(self):
        en = "The listed price of 3200 yen excludes shipping."
        self.assertIn(
            "送料が別料金か確認", review(en, "3200 円（送料込み）の価格です。")
        )
        for ja in (
            "3200円（送料別）",
            "送料を除く3200円",
            "3200円に送料は含まれません",
        ):
            self.assertNotIn("送料が別料金か確認", review(en, ja))
