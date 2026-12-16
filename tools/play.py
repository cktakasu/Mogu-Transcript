"""Play the synthetic test material on Windows without recording any input."""
import argparse
import io
import time
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "fixtures"


def sample(name):
    path = ROOT / f"EN_{'caption' if name == 'correction' else name}_test.wav"
    if name != "correction":
        return path.read_bytes()
    data = io.BytesIO()
    with wave.open(str(path)) as src, wave.open(data, "wb") as dest:
        dest.setparams(src.getparams())
        dest.writeframes(src.readframes(12 * src.getframerate()))
    return data.getvalue()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("test", choices=("caption", "long", "correction"))
    args = parser.parse_args()
    import winsound

    sound = sample(args.test)
    print("play_request_ms", time.time_ns() // 1_000_000, flush=True)
    winsound.PlaySound(sound, winsound.SND_MEMORY | winsound.SND_NODEFAULT)
    print("play_complete_ms", time.time_ns() // 1_000_000, flush=True)


if __name__ == "__main__":
    main()
