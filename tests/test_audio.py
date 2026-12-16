import csv
import io
import unittest
import wave

from tools.play import ROOT, sample


def rows(name):
    with (ROOT / name).open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.reader(stream))[1:]


class AudioTests(unittest.TestCase):
    def test_references(self):
        for name, count in (("caption", 10), ("long", 6)):
            with self.subTest(name=name), wave.open(io.BytesIO(sample(name))) as audio:
                self.assertEqual((audio.getnchannels(), audio.getsampwidth()), (1, 2))
                self.assertEqual(audio.getframerate(), 22050)
                duration = audio.getnframes() / audio.getframerate()
                refs = rows(f"EN_{name}_reference.csv")
                self.assertEqual(len(refs), count)
                last = 0
                for index, (number, start, stop, spoken, meaning) in enumerate(refs, 1):
                    self.assertEqual(int(number), index)
                    self.assertTrue(last <= float(start) < float(stop) <= duration)
                    self.assertTrue(spoken.strip() and meaning.strip())
                    last = float(stop)

    def test_correction(self):
        with wave.open(io.BytesIO(sample("correction"))) as cut:
            with wave.open(io.BytesIO(sample("caption"))) as full:
                frames = 12 * full.getframerate()
                self.assertEqual(cut.getnframes(), frames)
                self.assertEqual(cut.readframes(frames), full.readframes(frames))

    def test_observations(self):
        last = {"長文": 0, "訂正": 0}
        for name, start, stop, original, translation, note in rows("SuperIntern_observations.csv"):
            self.assertTrue(last[name] <= float(start) <= float(stop))
            self.assertTrue(original and translation and note)
            last[name] = float(stop)
        self.assertTrue(all(last.values()))
