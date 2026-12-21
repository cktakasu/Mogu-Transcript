import unittest

from tools.latency import measure, summarize
from tools.live import FRAME


class TimingTests(unittest.TestCase):
    def test_pooled_timing_keeps_withheld_in_denominator(self):
        from tools.latency_report import aggregate
        event = dict(stage="caption", group=1, final=False, at_ms=10, japanese="訳")
        run = dict(rows=[dict(first_ms=1000), dict(first_ms=2000), dict(error="withheld")],
                   events=[event, dict(event, at_ms=110, japanese="次"),
                           dict(event, at_ms=220, japanese=""), dict(event, final=True)])
        result = aggregate([run, dict(rows=[dict(first_ms=500)], events=[event])])
        self.assertEqual(result["first_ms"], dict(total=4, measured=3, within_1s=2,
                         percent=50, median=1000, p95=1900, maximum=2000))
        self.assertEqual(result["errors"], {"withheld": 1})
        self.assertIsNone(result["final_ms"]["maximum"])
        self.assertEqual(result["visible_revision_ms"]["total"], 1)
        self.assertEqual((result["under_500ms"], result["withdrawals"]), (1, 1))

    def test_wait_and_inference_are_separate(self):
        import numpy as np

        result = measure(np.ones(FRAME), [(1, 0, .02, "Hello")],
                         lambda pcm: "Hello", lambda text: "こんにちは")
        self.assertEqual(result["rows"][0]["japanese"], "こんにちは")
        for stage in ("asr", "mt"):
            for part in ("wait", "run"):
                self.assertGreaterEqual(result["jobs"][0][f"{stage}_{part}_ms"], 0)

    def test_empty_failed_or_split_not_counted_as_final(self):
        refs = [(1, 1, 2, "Hello")]
        event = dict(stage="caption", group=1, start_ms=1000, at_ms=2200,
                     closed=True, japanese="", flags=[])
        self.assertIsNone(summarize([event], refs)[0]["final_ms"])
        self.assertEqual(summarize([], refs)[0]["error"], "missing")
        self.assertEqual(summarize([event, dict(event, group=2)], refs)[0]["error"], "split")
        row = summarize([dict(event, closed=False, at_ms=1500),
                         dict(event, japanese="こんにちは")], refs)[0]
        self.assertEqual((row["first_ms"], row["final_ms"]), (1200, 200))

    def test_render_stability_excludes_retracted_text(self):
        from tools.latency import render_summary
        report = dict(source="correction", complete=True, unrendered=[], frames=[])
        for i, text in enumerate(["訳", "", "訳", "訳"]):
            report["frames"].append(dict(
                receive_ms=1990 + i * 500, render_ms=2000 + i * 500,
                frame=dict(start_ms=1060, group=1, japanese=text, flags=[], closed=i == 3)))
        first = render_summary(report)[0]
        self.assertEqual(first["first_ms"], 945)
        self.assertEqual(first["stable_text_ms_from_end"], 221)
        self.assertEqual(first["final_ms"], 721)
        report["complete"] = False
        with self.assertRaises(ValueError):
            render_summary(report)

    def test_summary_excludes_missing_jobs_and_text(self):
        from tools.latency_report import metrics
        result = metrics(dict(before=None, after=None,
                              rows=[dict(number=1, japanese="非表示")],
                              jobs=[{}, {"mt_run_ms": 10}, {"mt_run_ms": 30}],
                              events=[{"stage": "window"}, {"stage": "mt_deferred"}]))
        self.assertEqual(result["mt_run_p95_ms"], 29)
        self.assertIsNone(result["asr_run_p95_ms"])
        self.assertNotIn("非表示", str(result))
        self.assertEqual(result["mt_deferred"], 1)
