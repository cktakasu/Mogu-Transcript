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

from tools import business_guard, fastmt, partial_mt
from tools.amounts import unfinished_price
from tools.captions import Captions
from tools.meaning import OPEN_TAIL, invalidates_prefix
from tools.nano import FRAME, LOCAL, RATE, WEIGHTS, load_nano, read
from tools.translate import translator, verify
from tools.reading_preview import ReadingPreview
from tools.rolling import RollingDecoder, ClauseTranslator, missing_details, stable_contrast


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


def segments(source, level, hints=None, *, timed=False, onset_ms=None, interval_ms=800, silence_ms=600, extended_ms=1000):
    """20 ms blocks. Without live feedback, preserve the fixed benchmark schedule."""
    import numpy as np

    if interval_ms not in (400, 600, 800) or silence_ms not in (400, 600) or extended_ms not in (800, 1000):
        raise ValueError("Unsupported timing profile")
    step, quiet, extended = interval_ms // 20, silence_ms // 20, extended_ms // 20

    onset = onset_ms // 20 if onset_ms else step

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
            silence_limit = quiet
        frames.append(block)
        count += 1
        silence = silence + 1 if amplitude < 0.01 else 0
        if silence == 0:
            silence_limit = quiet
        if hints is not None and silence == quiet and hints.extend(group, update):
            silence_limit = extended
        final = silence >= silence_limit or count >= 1500
        # Probe a short reply or an uncovered tail once after 200 ms of quiet.
        # Do not repeat a request already covering the end of speech.
        probe = (hints is not None and silence == 10
                 and count - silence - last_request >= 10)
        if final or probe or (count >= onset and (count - onset) % step == 0 and silence < 10):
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


def quantities(text):
    return re.findall(r"\b(\d+(?:[.,]\d+)?)(?:\s+([a-z]+))?", text.lower())


def draft_source(text, previous=""):
    """Translate a completed clause before an unfinished continuation, never a guess."""
    clean = text.rstrip(" .,!?")
    if re.fullmatch(r"(?:sorry|sorry,? i|i mean|i meant|um|uh)", clean, re.I):
        return ""
    # Do not leave an unconditional promise visible when a qualifier arrives.
    if re.search(r"\b(?:only if|unless|provided that|if|not|i mean|i meant|except|until|more than|at least)\s*$", clean, re.I):
        return ""
    numbers = quantities(text)
    if numbers and (numbers != quantities(previous) or re.search(
            r"\b(\d+)\b.*\bnot\s+\1\b", text, re.I)):
        # Preserve a separate complete sentence only, not a dangling amount.
        parts = re.split(r"(?<=[!?])\s+|(?<!\d)\.\s+", text)
        if len(parts) > 1 and not quantities(parts[0]) and not expects_more(parts[0]):
            return parts[0]
        return ""
    # A comma followed by an independent conjunction or a hard sentence break.
    boundaries = list(re.finditer(r"[;!?]\s+|(?<!\d)\.\s+|,\s+(?=(?:and|but|so)\s)", text, re.I))
    for boundary in reversed(boundaries):
        prefix = text[:boundary.start()].strip()
        tail = text[boundary.end():].strip()
        if re.search(r"^(?:but\s+)?(?:if|unless|only|not|sorry|actually|except|i mean|i meant|correction)\b", tail, re.I):
            return ""
        if len(prefix.split()) >= 3 and not expects_more(prefix) and not hold_partial(prefix, False):
            if len(tail.split()) < 4 or hold_partial(tail, False):
                return prefix
            break
    return "" if hold_partial(text, False) else text


def evolving_source(text, previous):
    """Translate the changing utterance, withholding only unresolved tails."""
    clean = text.rstrip(" .,!?…")
    if re.fullmatch(r"sorry,? i(?: mean| meant)?(?: [0-9]+)?", clean, re.I):
        return clean[:5] + "."
    if not clean or re.fullmatch(r"(?:um|uh|erm)", clean, re.I):
        return ""
    # Never leave a positive assertion on screen through a dangling reversal.
    if (OPEN_TAIL.search(clean) or re.search(
            r"\b(?:except|provided that|but only|actually|correction|instead|rather than|"
            r"never|cannot|can['’]t|won['’]t|no|sorry)\s*$", clean, re.I)):
        return "" if clean.lower() != "sorry" else text
    amounts = quantities(clean)
    if re.search(r"\b(\d+(?:\.\d+)?)\b.*\bnot\s+\1(?![\d.])", clean, re.I):
        return ""
    if unfinished_price(text):
        return draft_source(text, previous)
    if hold_ordinal(text, False):
        prefix = clean.rsplit(" ", 1)[0]
        if re.fullmatch(r"(?:this|that) is the", prefix, re.I):
            return prefix.rsplit(" ", 1)[0]
        if (len(prefix.split()) >= 3 and not expects_more(prefix)
                and not quantities(prefix) and not re.search(r"\b(?:on|the|by|for)$", prefix, re.I)):
            return prefix
        return ""
    earlier = quantities(previous)
    if amounts and amounts != earlier[:len(amounts)]:
        # A corrected quantity with an explicit rejected alternative is useful
        # immediately. Otherwise wait for the ASR to confirm the new numeral.
        correction = re.search(r"\bnot\s+\d+\b", clean, re.I) and len(amounts) >= 2
        if not correction:
            matched = 0
            for old, new in zip(earlier, amounts):
                if old != new and not (old == (new[0], "") and new[1] in
                                       {"units", "boxes", "dollars", "euros", "yen", "items"}):
                    break
                matched += 1
            if matched == len(amounts):
                return text
            number = list(re.finditer(r"\b\d+(?:[.,]\d+)?", clean))[matched]
            prefix = clean[:number.start()].rstrip(" ,.")
            if (len(prefix.split()) >= 3 and not expects_more(prefix)
                    and not re.search(r"\b(?:at|on|to|by|from|of|for|and|or|but|than|"
                                      r"before|after|between|about|over|under|is|are|was|were)$",
                                      prefix, re.I)):
                return prefix
            return ""
    if ARTICLE_TAIL.search(clean):
        prefix = ARTICLE_TAIL.sub("", clean).rstrip(" ,")
        if expects_more(prefix):
            return ""
        return prefix
    return text


def translation_profile(parser, args):
    """Resolve matching defaults for the app and synthetic replay."""
    if args.retranslate:
        if args.model not in (None, "fugu-prices", "fugu") or args.final_model:
            parser.error("--retranslate uses FuguMT for both draft and final translations")
        args.rolling = True
    if args.threads is None:
        args.threads = 2 if args.retranslate else 4
    defaults = (("fugu-prices", 400, 600, 1, 1) if args.retranslate else
                ("qwen", 800, 600, 4, None))
    for name, value in zip(("model", "interval_ms", "silence_ms", "fugu_beam", "mt_threads"),
                           defaults, strict=True):
        if getattr(args, name) is None:
            setattr(args, name, value)


def pace_extension(anchor, target, previous, elapsed):
    """Delay additions only. Reversals and ASR corrections bypass the timer."""
    if not target or not anchor or anchor.flags or elapsed >= 1.2:
        return target
    prefix = re.findall(r"\w+", anchor.english.lower())
    current = re.findall(r"\w+", target.lower())
    if (not prefix or len(current) <= len(prefix) or current[:len(prefix)] != prefix
            or invalidates_prefix(prefix, current)
            or set(current[len(prefix):]) & {"but", "however"}):
        return target
    # Do not expose a freshly guessed final word on the very next tick.
    confirmed = re.findall(r"\w+", previous.lower())[:len(current)] == current
    return anchor.english if elapsed < .8 or not confirmed else target


def prepare_drafts(decode, translate, args):
    """Pay cold-start costs before signalling ready. Never read meeting audio here."""
    if args.retranslate:
        decode(read("correction")[RATE:2 * RATE])
        translate("Good morning.")
        if args.interval_ms == 400:
            return 660
    return None


def stream(source, decode, translate, send=emit, *, trace=None, interval_ms=800,
           silence_ms=600, extended_ms=1000, early=False, final_translate=None, rolling=False,
           retranslate=False, protect=False, onset_ms=None):
    """Bound work at each stage. Never replace a queued final with a partial."""
    rolling = rolling or retranslate
    if rolling:
        early = True
        bounded = RollingDecoder(decode)
        draft_engine = ClauseTranslator(translate)
        final_engine = ClauseTranslator(final_translate) if final_translate else draft_engine
    queue = deque()
    ready = Condition()
    finished = False
    stopped = Event()
    board = Captions()
    hints = PauseHints()
    pending = deque()
    levels = deque(maxlen=1)

    errors = deque(maxlen=1)

    def mark(stage, group, update):
        if trace is not None:
            trace(stage, group, update)

    def translated(key, text, final):
        mark("mt_start", *key[1:])
        try:
            if rolling:
                engine = final_engine if final else draft_engine
                return engine(key[1], text, lambda stage: mark(stage, *key[1:]))
            return (final_translate if final and final_translate else translate)(text)
        finally:
            mark("mt_end", *key[1:])

    def produce():
        nonlocal finished
        try:
            for task in segments(source, levels.append, hints, timed=True, onset_ms=onset_ms, interval_ms=interval_ms,
                                 silence_ms=silence_ms, extended_ms=extended_ms):
                if stopped.is_set():
                    return
                mark("asr_queue", *task[:2])
                with ready:
                    # Each partial contains the whole utterance. Only its newest
                    # snapshot is useful; the final supersedes it in the same slot.
                    if queue and queue[-1][0] == task[0] and not queue[-1][2]:
                        mark("asr_skipped", *queue[-1][:2])
                        queue[-1] = task
                    elif len(queue) < 8:
                        queue.append(task)
                    elif task[2]:
                        raise RuntimeError("Recognition backlog")
                    else:
                        mark("asr_skipped", *task[:2])
                    ready.notify()
        except Exception as exc:  # noqa: BLE001 - re-raised on the consumer thread
            errors.append(exc)
        finally:
            with ready:
                finished = True
                ready.notify()

    thread = Thread(target=produce, daemon=True)
    thread.start()

    originals = {}
    checking = set()
    previews = {}
    evidence = {}
    spans = {}
    last_draft = {}
    safe_fragments = {}

    def publish(row, start_ms):
        if row:
            original = originals.get(row.group, row.english)
            visible = replace(row, english=original) if original != row.english else row
            if rolling and row.japanese and not row.pending:
                extra = missing_details(row.english, row.japanese)
                if extra:
                    visible = replace(visible, flags=visible.flags + extra,
                                      status="要確認" if row.final else "暫定・要確認")
            if protect:
                conflict = evidence[row.group].conflict(original) if row.closed else None
                if conflict:
                    mark("withheld", row.group, row.update)
                    visible = replace(visible, japanese="", status="訳を保留・原文を確認",
                                      flags=visible.flags + (conflict,))
                elif row.group in checking and not row.closed:
                    visible = replace(visible, japanese="", flags=(), status="重要事項を確認中")
                elif row.japanese:
                    reasons = tuple(dict.fromkeys((*visible.flags,
                        *business_guard.concerns(original, row.japanese))))
                    if reasons:
                        mark("withheld", row.group, row.update)
                        visible = replace(visible, japanese="", flags=reasons,
                                          status="訳を保留・原文を確認")
                        board.anchors.pop(row.group, None)
                if row.closed:
                    checking.discard(row.group)
                    evidence.pop(row.group)
            frame = visible.frame()
            if retranslate and row.group in checking and not row.closed:
                if row.group not in previews:
                    previews[row.group] = ReadingPreview()
                preview = previews[row.group].update(original, time.monotonic())
                span = spans.get(row.group)
                if row.final:
                    # A final ASR update may correct the preceding partial.
                    span = partial_mt.select(original, original)
                if row.pending and span and span == spans.get(row.group):
                    if row.group in safe_fragments:
                        preview = partial_mt.with_context(safe_fragments[row.group], preview)
                    elif preview and preview[0] == "topic" and row.update == 1:
                        # Do not flash a topic for the few ms before the first phrase.
                        preview = None
                elif not row.final and span and row.english == span.source and row.japanese and not row.flags:
                    fragment = span.render(row.japanese)
                    if fragment:
                        safe_fragments[row.group] = fragment
                        preview = partial_mt.with_context(fragment, preview)
                if preview:
                    kind, fragment = preview
                    frame.update(reading_preview=fragment, preview_kind=kind,
                                 display_status=("Topic" if kind == "topic" else "Draft")
                                 + " · Checking details…")
            if row.closed:
                previews.pop(row.group, None)
                spans.pop(row.group, None)
                last_draft.pop(row.group, None)
                safe_fragments.pop(row.group, None)
            elif frame["japanese"] and not row.pending:
                if last_draft.get(row.group, (None,))[0] != frame["japanese"]:
                    last_draft[row.group] = (frame["japanese"], time.monotonic())
            send("caption", start_ms=start_ms, **frame)
            if row.closed:
                board.rows.pop(row.group, None)
                originals.pop(row.group, None)

    def wake_consumer(_):
        # Do not wait for the next audio packet to publish a finished translation.
        with ready:
            ready.notify()

    def work_ready():
        return bool(queue or finished or (pending and pending[0][-1].done()))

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
        with ThreadPoolExecutor(max_workers=1) as worker, ThreadPoolExecutor(max_workers=1) as recognizer:
            while True:
                collect()
                if levels:
                    send("level", percent=levels.pop())
                with ready:
                    if not ready.wait_for(work_ready, timeout=0.04):
                        continue
                    if pending and pending[0][-1].done():
                        continue
                    task = queue.popleft() if queue else None
                if task is None:
                    collect(True)
                    if errors:
                        raise errors[0]
                    return
                group, update, final, pcm, started = task
                mark("asr_start", group, update)
                if early:
                    # Keep the caption board on one thread while ASR runs.
                    if rolling:
                        job = recognizer.submit(bounded, group, pcm, final,
                                                lambda stage: mark(stage, group, update))
                    else:
                        job = recognizer.submit(decode, pcm)
                    job.add_done_callback(wake_consumer)
                    while not job.done():
                        collect()
                        with ready:
                            ready.wait_for(lambda: job.done() or (pending and pending[0][-1].done()))
                    text = job.result()
                else:
                    text = decode(pcm)
                mark("asr_end", group, update)
                if rolling and text is None:
                    # Invalidate any pending translation for an ambiguous overlap.
                    # An empty draft takes the normal held-revision path.
                    text = ""
                    board.anchors.pop(group, None)
                if not final:
                    hints.observe(group, update, text)
                key = (board.generation, group, update)
                previous_text = originals.get(group, "")
                originals[group] = text
                if protect:
                    if group not in evidence:
                        evidence[group] = business_guard.RecognitionEvidence()
                    if not final:
                        evidence[group].observe(text)
                if protect and business_guard.RISK.search(text) and group not in checking:
                    checking.add(group)
                    board.anchors.pop(group, None)
                    mark("business_hold", group, update)
                target = text
                if not final and group in checking:
                    span = partial_mt.select(text, previous_text) if retranslate else None
                    if span != spans.get(group):
                        # A grammatical revision (prices were -> price is) can
                        # preserve the identical validated Japanese subject.
                        prior = safe_fragments.get(group, "")
                        if not span or not prior or span.render(prior.removesuffix("…")) != prior:
                            safe_fragments.pop(group, None)
                        board.anchors.pop(group, None)
                    spans[group] = span
                    target = span.source if span else ""
                elif early and not final:
                    select = evolving_source if retranslate else draft_source
                    target = select(text, previous_text)
                    if protect and retranslate and group in last_draft:
                        target = pace_extension(board.anchors.get(group), target, previous_text,
                                                time.monotonic() - last_draft[group][1])
                priority = rolling and not final and target and stable_contrast(text, previous_text, target)
                if priority:
                    # Match the normalized translation input used by ClauseTranslator.
                    target += "."
                if target and target != text:
                    mark("clause", group, update)
                # Keep a compatible draft visible, but never certify a different model's draft.
                row = board.recognize(*key, final, target or text,
                                      retranslate=final and (final_translate is not None or group in checking))
                if row is None:
                    continue
                held = (not final and not target) if early or group in checking else hold_partial(text, final)
                if held and early and not target:
                    row = replace(row, japanese="", flags=())
                    board.anchors.pop(group, None)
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
                        if row.pending and target == source_text and not (final and final_translate):
                            # Transfer the job to the newest revision, even if
                            # it has just finished while decoding this update.
                            mark("mt_reused", group, update)
                            pending[-1] = (key, final, target, started, future)
                            continue
                        if future.cancel():
                            mark("mt_cancelled", *previous[1:])
                            pending.pop()
                collect()
                if not row.pending:
                    continue
                if rolling and not final:
                    with ready:
                        superseded = bool(queue and queue[0][0] == group)
                        final_waiting = superseded and queue[0][2]
                    # A newer audio block has no transcript yet. Use idle MT time
                    # while ASR decodes it, without queuing behind a final.
                    can_start = (priority or retranslate) and not pending and not final_waiting
                    if (superseded and not can_start) or len(pending) >= 2:
                        # A pending label must not survive a dropped draft.
                        mark("mt_deferred", group, update)
                        deferred = replace(row, pending=False, status=(
                            "前の暫定訳・更新中" if row.japanese else "認識中"))
                        board.rows[group] = deferred
                        publish(deferred, started)
                        continue
                if len(pending) >= 8:
                    raise RuntimeError("Translation backlog")
                mark("mt_queue", group, update)
                future = worker.submit(translated, key, target, final)
                pending.append((key, final, target, started, future))
                future.add_done_callback(wake_consumer)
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
    parser.add_argument("--interval-ms", type=int, choices=(400, 600, 800))
    parser.add_argument("--silence-ms", type=int, choices=(400, 600))
    parser.add_argument("--extended-ms", type=int, choices=(800, 1000), default=1000)
    parser.add_argument("--early", action="store_true")
    parser.add_argument("--rolling", action="store_true")
    parser.add_argument("--retranslate", action="store_true", help="Use evolving FuguMT drafts")
    parser.add_argument("--fugu-beam", type=int, choices=(1, 4))
    parser.add_argument("--mt-threads", type=int, choices=range(1, 9))
    parser.add_argument("--final-model", choices=["hymt2", "translategemma"])
    parser.add_argument(
        "--model",
        choices=[*fastmt.FILES, "opus", "m2m", "qwen", "qwen35", "fugu", "fugu-prices"],
    )
    parser.add_argument("--threads", type=int, choices=range(1, 9))
    parser.add_argument("--parent", type=int)
    args = parser.parse_args()
    translation_profile(parser, args)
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
            args.model, args.fugu_beam if args.model.startswith("fugu") else 1, args.mt_threads or args.threads,
            careful=args.retranslate,
        )
        final_translate = None
        if args.final_model:
            from tools.mt_trial import load
            final_translate = load(args.final_model, args.mt_threads or args.threads)
        onset = prepare_drafts(decode, translate, args)
        emit("ready", name=name)
        stream(source, decode, translate, interval_ms=args.interval_ms,
               onset_ms=onset,
               silence_ms=args.silence_ms, extended_ms=args.extended_ms,
               early=args.early, final_translate=final_translate, rolling=args.rolling,
               retranslate=args.retranslate, protect=True)
        emit("complete")
    finally:
        if audio is not None:
            audio.terminate()


if __name__ == "__main__":
    main()
