import unittest

from tools.captions import Captions, review


class MeaningTests(unittest.TestCase):
    def test_contrasts(self):
        pairs = [
            ("The goods will not arrive until Monday.",
             "商品は月曜日には届かない予定です。", "商品は月曜まで届きません。"),
            ("It won't arrive until Friday.", "金曜には到着しません。", "金曜以降に到着します。"),
            ("We can ship Friday only if the carrier confirms.",
             "確認された場合、金曜日だけ発送できます。", "確認された場合に限り金曜に発送できます。"),
            ("Not yet.", "まだではありません。", "まだです。"),
            ("Not yet.", "承認しましたか？", "まだ承認していません。"),
            ("I meant 80 units, not 18.", "80個ではなく18個です。", "18個ではなく80個です。"),
            ("Orders of more than 300 units", "300個以上", "300個を超える注文"),
            ("Orders of at most 90 units", "90個未満", "最大90個"),
            ("The price excludes shipping.", "送料込みです。", "送料は含まれていません。"),
        ]
        for en, bad, good in pairs:
            with self.subTest(en=en):
                self.assertTrue(review(en, bad))
                self.assertFalse(review(en, good))

    def test_withdraw_on_new_information(self):
        for suffix in ("I mean 80", "actually 80", "until Monday", "or fewer"):
            with self.subTest(suffix=suffix):
                board = Captions()
                board.recognize(0, 1, 1, False, "We need 18")
                board.translate(0, 1, 1, "18個必要です")
                row = board.recognize(0, 1, 2, False, "We need 18 " + suffix)
                self.assertFalse(row.japanese)
                self.assertIsNone(board.translate(0, 1, 1, "18個必要です"))

    def test_context_is_limited_to_adjacent_answer(self):
        board = Captions()
        board.recognize(0, 1, 1, True, "When can you inspect the parts?")
        board.recognize(0, 2, 1, True, "We can do it on Monday.")
        wrong = board.translate(0, 2, 1, "月曜に発送できます。")
        self.assertEqual(wrong.status, "要確認")
        self.assertEqual(wrong.japanese, "月曜に発送できます。")
        board.recognize(0, 3, 1, True, "We can do it on Monday.")
        self.assertFalse(board.translate(0, 3, 1, "月曜に発送できます。").flags)
        board.recognize(0, 4, 1, True, "When can you ship the parts?")
        board.switch()
        board.recognize(1, 5, 1, True, "We can do it on Monday.")
        self.assertFalse(board.translate(1, 5, 1, "月曜に検査できます。").flags)

    def test_quantity_correction(self):
        en = "Sorry, I meant fifty units, not fifteen."
        self.assertFalse(review(en, "十五個ではなく五十個です。"))
        self.assertIn("15の否定を確認", review(en, "五十個、ではなく十五個です。"))
        self.assertTrue(review(en, "百十五個ではなく五十個です。"))
        self.assertTrue(review("Only 5 units", "十五個だけ"))

    def test_wait_for_incomplete_phrase(self):
        from tools.live import hold_partial
        for text in ("I meant", "unless", "Until", "We need more than", "I mean,"):
            self.assertTrue(hold_partial(text, False))
            self.assertFalse(hold_partial(text, True))
        for text in ("Not yet.", "We need more than 5 units", "We can do it."):
            self.assertFalse(hold_partial(text, False))

    def test_delayed_answer_and_ellipsis(self):
        for question, response, warn in (
            ("When can you ship it?", "月曜に検査します。", True),
            ("When can you ship it?", "月曜にできます。", False),
            ("When can you ship it?", "月曜に発送できます。", False),
            ("When can you inspect and ship it?", "月曜に発送できます。", False),
        ):
            with self.subTest(question=question, response=response):
                board = Captions()
                board.recognize(0, 1, 1, True, question)
                board.recognize(0, 2, 1, True, "We can do it on Monday.")
                board.recognize(0, 3, 1, True, "A different topic.")
                answer = board.translate(0, 2, 1, response)
                self.assertEqual(bool(answer.flags), warn)
                self.assertEqual(answer.japanese, response)
                self.assertFalse(board.answers)

    def test_question_scope(self):
        from tools.meaning import question_action
        self.assertEqual(question_action("Have you shipped the parts?"), "ship")
        self.assertEqual(question_action("Have you inspected the goods?"), "inspect")
        self.assertEqual(question_action("Did you receive the invoice?"), "receive")
        self.assertIsNone(question_action("Did you see the ship?"))
        self.assertIsNone(question_action("Did you inspect it? Did you ship it?"))
        self.assertIsNone(question_action("Did you inspect or ship it?"))

    def test_only_if_is_necessary(self):
        en = "We can ship Friday only if the carrier confirms by noon."
        self.assertTrue(review(en, "運送業者が正午までに確認してくれれば、金曜日に出荷できます。"))
        for text in ("正午までの確認が金曜出荷の必須条件です。",
                     "正午までに確認した場合のみ金曜に出荷できます。",
                     "金曜の出荷には正午までの確認が必要です。"):
            self.assertFalse(review(en, text), text)
