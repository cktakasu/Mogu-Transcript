import csv
import unittest

from tools.business import ROOT
from tools.captions import Captions, review


class ConditionTests(unittest.TestCase):
    def test_late_condition(self):
        with (ROOT / 'translation-context.tsv').open(encoding='utf8') as f:
            for case in list(csv.DictReader(f, delimiter='\t'))[:2]:
                with self.subTest(case=case['id']):
                    c = Captions()
                    c.recognize(0, 1, 1, False, case['途中英文'])
                    c.translate(0, 1, 1, '金曜に50台出荷できます。')
                    row = c.recognize(0, 1, 2, True, case['完成英文'])
                    self.assertFalse(row.japanese)
                    self.assertFalse(c.translate(0, 1, 2, case['参考訳']).flags)

    def test_missing_condition(self):
        for word in ('unless', 'only if', 'if'):
            en = f'We can ship on Friday {word} they call.'
            self.assertTrue(review(en, '金曜に出荷できます。'), word)
        self.assertFalse(review('Check if they called.', '電話があったか確認してください。'))


class QualityTests(unittest.TestCase):
    def test_exposure(self):
        from tools.quality import exposure

        events = [[100, "wrong"], [600, "correct"], [700, "wrong"],
                  [800, "blank"], [900, "correct"], [950, "correct"]]
        self.assertEqual(exposure(events, 500, 1000), dict(
            wrong_ms=600, wrong_after_ready_ms=200,
            blank_after_ready_ms=100, stable_delay_ms=400))
        self.assertIsNone(exposure([], 500, 1000)["stable_delay_ms"])
        for invalid in ([[300, "wrong"], [200, "blank"]], [[1, "end"]], [[1000, "correct"]]):
            with self.assertRaises(ValueError):
                exposure(invalid, 500, 1000)

    def test_blind_review(self):
        import tempfile
        from pathlib import Path
        from tools.quality import blind, corpus, report, sheet

        data = {"items": {k: [*v, "評価対象"] for k, v in corpus().items()}}
        rows = blind(data)
        with tempfile.TemporaryDirectory() as temp:
            paths = [Path(temp) / name for name in ("left.csv", "right.csv")]
            sheet(rows, paths[0])
            sheet(rows, paths[1])
            with self.assertRaises(ValueError):
                report(rows, paths)

            def save(path, items):
                with path.open("w", encoding="utf8", newline="") as f:
                    csv.writer(f).writerows(items)

            with paths[0].open(encoding="utf-8-sig") as f:
                lines = list(csv.reader(f))
            for row in lines[1:]:
                row[-5:] = ["1", "1", "4", "0", ""]
            save(paths[0], lines)
            lines[-1][-5:] = ["0", "0", "2", "1", "文脈と矛盾"]
            save(paths[1], lines)
            result = report(rows, paths)
            self.assertEqual(result["disagreements"], ["C06B"])
            self.assertEqual(result["context"]["critical_either"], ["C06B"])
            self.assertEqual(result["markers"]["n"], 4)
            with self.assertRaises(ValueError):
                report(rows, paths[:1] * 2)
            save(paths[1], lines[:-1])
            with self.assertRaises(ValueError):
                report(rows, paths)
            lines[-1][2] += "!"
            save(paths[1], lines)
            with self.assertRaises(ValueError):
                report(rows, paths)
            data["items"]["C01A"][1] += "!"
            with self.assertRaises(ValueError):
                blind(data)

    def test_reserve_identity(self):
        import tempfile
        from pathlib import Path
        from tools.acceptance import score, template
        from tools.business import cases

        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp) / "set.tsv"
            path = Path(temp) / "form.csv"
            body = "category\tenglish\tkey\n" + "".join(
                f"{r['category']}\tExample {n}\tTarget\n"
                for n, r in enumerate(cases()[:30]))
            source.write_text(body, encoding="utf8")
            template(path, source)
            with path.open(encoding="utf-8-sig") as f:
                rows = list(csv.DictReader(f))
            for r in rows:
                r.update(first_s="1", end_s="1", updates_s="1", critical="0",
                         mismatch="0", overwrite="0", A="1", B="1", C="1")
            self.assertTrue(score(rows, source)["pass_sheet"])
            with self.assertRaises(ValueError):
                score(rows)
            source.write_text(body.replace("Example 0", "Different"), encoding="utf8")
            with self.assertRaises(ValueError):
                score(rows, source)
