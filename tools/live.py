"""Windows WASAPI input or paced fixture -> in-memory captions on stdout."""

import argparse
import json
import os
import re
import sys
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from math import gcd
from threading import Condition, Event, Thread

from tools.amounts import unfinished_price
from tools.captions import Captions
from tools.meaning import OPEN_TAIL
from tools.nano import FRAME, LOCAL, RATE, WEIGHTS, load_nano, read
from tools.translate import translator, verify


def devices(audio, wasapi):
    for i in range(audio.get_device_count()):
        d = audio.get_device_info_by_index(i)
        if d["hostApi"] == wasapi and d["maxInputChannels"]:
            mode = "teams" if d.get("isLoopbackDevice", False) else "mic"
            yield mode, d


def blocks(pcm):
    import numpy as np

    for i in range(0, len(pcm), FRAME):
        block = pcm[i : i + FRAME]
        yield np.pad(block, (0, FRAME - len(block))) if len(block) < FRAME else block


def audio_blocks(raw, channels, rate):
    """Resample complete 100 ms batches; unsupported clock rates fail explicitly."""
    import numpy as np
    from scipy.signal import resample_poly

    if rate % 10 or len(raw) != (rate // 10) * channels * 2:
        raise ValueError("Audio packet size")
    mono = (
        np.frombuffer(raw, dtype="<i2").reshape(-1, channels).mean(axis=1, dtype="f")
        / 32768
    )
    divisor = gcd(rate, RATE)
    yield from blocks(resample_poly(mono, RATE // divisor, rate // divisor))


def capture(audio, d):
    rate = int(d["defaultSampleRate"])
    channels = int(d["maxInputChannels"])
    import pyaudiowpatch as pa

    with audio.open(
        format=pa.paInt16,
        channels=channels,
        rate=rate,
        input=True,
        input_device_index=int(d["index"]),
        frames_per_buffer=rate // 10,
    ) as stream:
        while True:
            yield from audio_blocks(stream.read(rate // 10), channels, rate)


ARTICLE_TAIL = re.compile(r"\s(?:a|an|the)\s*$", re.I)


def expects_more(text):
    """Use explicit continuation cues only. Punctuation from ASR can be unreliable."""
    if unfinished_price(text) or ARTICLE_TAIL.search(text):
        return True
    text = text.lower().strip().rstrip(".,!?… ")
    if OPEN_TAIL.search(text) or re.search(r"\b(?:um+|uh+|erm+|i mean|sorry i meant)$", text):
        return True
    # A standalone condition often receives a period during a hesitation.
    return bool(
        re.match(r"^(?:if|unless|provided that|as long as)\b", text)
        and not re.search(r"[,;.!?]|\b(?:then|please|we can|we will|we'll|you can|i will)\b", text)
    )


class PauseHints:
    """Single ASR writer, single audio reader. Never wait for an inference."""
    def __init__(self):
        self.latest = deque(maxlen=1)

    def observe(self, group, update, text):
        self.latest.append((group, update, expects_more(text)))

    def extend(self, group, update):
        return bool(self.latest and self.latest[0] == (group, update, True))


def segments(source, level, hints=None, *, timed=False):
    """20 ms blocks. Without live feedback, preserve the fixed benchmark schedule."""
    import numpy as np

    def snapshot(final):
        task = (group, update, final, np.concatenate(frames))
        return (*task, start_ms) if timed else task

    pre = deque(maxlen=10)
    frames = []
    group = update = silence = count = peak = 0
    for index, block in enumerate(source):
        amplitude = float(np.abs(block).max())
        peak = max(peak, amplitude)
        if index % 10 == 9:
            level(round(100 * peak))
            peak = 0
        if not frames:
            if amplitude < 0.01:
                pre.append(block)
                continue
            group += 1
            start_ms = index * FRAME * 1000 // RATE
            frames = list(pre)
            pre.clear()
            update = count = silence = last_request = 0
            silence_limit = 30
        frames.append(block)
        count += 1
        silence = silence + 1 if amplitude < 0.01 else 0
        if silence == 0:
            silence_limit = 30
        if hints is not None and silence == 30 and hints.extend(group, update):
            silence_limit = 50
        final = silence >= silence_limit or count >= 1500
        # Probe a short reply or an uncovered tail once after 200 ms of quiet.
        # Do not repeat a request already covering the end of speech.
        probe = (hints is not None and silence == 10
                 and count - silence - last_request >= 10)
        if final or probe or (count % 40 == 0 and silence < 10):
            update += 1
            last_request = count
            yield snapshot(final)
        if final:
            frames = []
    if frames:
        update += 1
        yield snapshot(True)


def emit(kind, **data):
    print(json.dumps({"kind": kind, **data}, ensure_ascii=True), flush=True)


def hold_ordinal(text, final):
    """Wait for more audio when a provisional phrase ends on an ordinal."""
    return not final and bool(
        re.search(
            r"\b(?:first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|"
            r"eleventh|twelfth|\d+(?:st|nd|rd|th))[.?!, ]*$",
            text,
            re.IGNORECASE,
        )
    )


def hold_partial(text, final):
    return not final and bool(
        hold_ordinal(text, final) or OPEN_TAIL.search(text)
        or ARTICLE_TAIL.search(text) or unfinished_price(text)
    )


def stream(source, decode, translate, send=emit):
    """Bound work at each stage. Never replace a queued final with a partial."""
    queue = deque()
    ready = Condition()
    finished = False
    stopped = Event()
    board = Captions()
    hints = PauseHints()
    pending = deque()
    levels = deque(maxlen=1)

    errors = deque(maxlen=1)

    def produce():
        nonlocal finished
        try:
            for task in segments(source, levels.append, hints, timed=True):
                if stopped.is_set():
                    return
                with ready:
                    # Each partial contains the whole utterance. Only its newest
                    # snapshot is useful; the final supersedes it in the same slot.
                    if queue and queue[-1][0] == task[0] and not queue[-1][2]:
                        queue[-1] = task
                    elif len(queue) < 8:
                        queue.append(task)
                    elif task[2]:
                        raise RuntimeError("Recognition backlog")
                    ready.notify()
        except Exception as exc:  # noqa: BLE001 - re-raised on the consumer thread
            errors.append(exc)
        finally:
            with ready:
                finished = True
                ready.notify()

    thread = Thread(target=produce, daemon=True)
    thread.start()

    def publish(row, start_ms):
        if row:
            send("caption", start_ms=start_ms, **row.frame())
            if row.closed:
                board.rows.pop(row.group, None)

    def collect(wait=False):
        while pending and (wait or pending[0][-1].done()):
            key, _, _, started, future = pending.popleft()
            if not future.cancelled():
                try:
                    text = future.result()
                except (ValueError, RuntimeError):
                    text = ""
                publish(board.translate(*key, text), started)

    try:
        with ThreadPoolExecutor(max_workers=1) as worker:
            while True:
                collect()
                if levels:
                    send("level", percent=levels.pop())
                with ready:
                    if not ready.wait_for(lambda: queue or finished, timeout=0.04):
                        continue
                    task = queue.popleft() if queue else None
                if task is None:
                    collect(True)
                    if errors:
                        raise errors[0]
                    return
                group, update, final, pcm, started = task
                text = decode(pcm)
                if not final:
                    hints.observe(group, update, text)
                key = (board.generation, group, update)
                row = board.recognize(*key, final, text)
                if row is None:
                    continue
                held = hold_partial(text, final)
                if held:
                    # Keep only an unchanged, safe prefix already vetted by
                    # Captions.recognize. Never submit an incomplete suffix.
                    row = replace(row, status="前の暫定訳・更新中" if row.japanese else "認識中",
                                  pending=False)
                    board.rows[group] = row
                publish(row, started)
                if pending:
                    previous, was_final, source_text, _, future = pending[-1]
                    if previous[:2] == key[:2] and not was_final:
                        if row.pending and text == source_text:
                            # Transfer the job to the newest revision, even if
                            # it has just finished while decoding this update.
                            pending[-1] = (key, final, text, started, future)
                            continue
                        if future.cancel():
                            pending.pop()
                collect()
                if not row.pending:
                    continue
                if len(pending) >= 8:
                    raise RuntimeError("Translation backlog")
                pending.append((key, final, text, started, worker.submit(translate, text)))
    finally:
        stopped.set()
        thread.join(timeout=1)


def paced(name):
    pcm = read(name)
    start = time.monotonic()
    for i, block in enumerate(blocks(pcm), 1):
        time.sleep(max(0, start + i * FRAME / RATE - time.monotonic()))
        yield block


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "mode", choices=["list", "mic", "teams", "correction", "caption", "long"]
    )
    parser.add_argument("--device", type=int)
    parser.add_argument(
        "--model",
        choices=["opus", "m2m", "qwen", "qwen35", "fugu", "fugu-prices"],
        default="qwen",
    )
    parser.add_argument("--threads", type=int, choices=range(1, 9), default=4)
    parser.add_argument("--parent", type=int)
    args = parser.parse_args()
    if args.parent:
        import psutil

        def watch():
            try:
                psutil.Process(args.parent).wait()
            finally:
                os._exit(1)

        Thread(target=watch, daemon=True).start()
    os.environ["HF_HUB_OFFLINE"] = "1"
    audio = None
    try:
        if args.mode in ("list", "teams", "mic"):
            if sys.platform != "win32":
                parser.error("WASAPI requires Windows")
            import pyaudiowpatch as pa

            audio = pa.PyAudio()
            available = list(
                devices(audio, audio.get_host_api_info_by_type(pa.paWASAPI)["index"])
            )
            if args.mode == "list":
                for mode, d in available:
                    print(mode, d["index"], d["name"])
                return
            d = next(
                (
                    d
                    for mode, d in available
                    if mode == args.mode and d["index"] == args.device
                ),
                None,
            )
            if d is None:
                parser.error("Select a matching device using list")
            name = d["name"]
            source = capture(audio, d)
        else:
            source = paced(args.mode)
            name = args.mode
        import torch

        torch.set_num_threads(args.threads)
        torch.set_num_interop_threads(1)
        verify(LOCAL / "model.safetensors", WEIGHTS)
        decode, _ = load_nano()
        translate = translator(
            args.model, 4 if args.model.startswith("fugu") else 1, args.threads
        )
        emit("ready", name=name)
        stream(source, decode, translate)
        emit("complete")
    finally:
        if audio is not None:
            audio.terminate()


if __name__ == "__main__":
    main()
