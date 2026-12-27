"""Refine selected source-clock captions using two local decodes and speech cues.

Run before applying reviewed subtitle edits. The returned list includes the
untouched remainder of the transcript so cuts can still be moved on that clock.
"""
from difflib import SequenceMatcher
from functools import lru_cache
import math
import re
import subprocess
import unicodedata

import numpy as np

from . import source as media


RATE = 16000


@lru_cache(maxsize=1)
def _model():
    from faster_whisper import WhisperModel
    return WhisperModel("small", device="cpu", compute_type="int8", cpu_threads=4,
                        local_files_only=True)


def _audio(path, start, end):
    p = media.command([media.FF, "-v", "error", "-nostdin", "-ss", str(start),
                       "-protocol_whitelist", "file,pipe", "-i", path,
                       "-t", str(end-start), "-map", "0:a:0", "-ac", "2", "-ar", str(RATE),
                       "-f", "f32le", "-"], timeout=60)
    if p.returncode or len(p.stdout) < 512*8:
        raise ValueError("No readable audio in this region.")
    return np.frombuffer(p.stdout, "<f4").reshape(-1, 2)


def _decode(mono, start, language):
    # Removing silence before decoding collapses music and pauses into adjacent
    # words. Both passes keep the original clock, with different lead-in audio.
    segments, info = _model().transcribe(
        mono, language=language, task="transcribe", beam_size=3, temperature=0,
        condition_on_previous_text=False, word_timestamps=True, vad_filter=False)
    if info.language != "en" or info.language_probability < .70:
        return []
    return [dict(text=w.word.strip(), start=start+float(w.start), end=start+float(w.end),
                 probability=round(float(w.probability), 4))
            for segment in segments for w in segment.words or ()
            if w.word.strip() and w.end > w.start and w.probability is not None
            and math.isfinite(w.probability)]


def _key(word):
    text = unicodedata.normalize("NFKC", word["text"]).casefold()
    return "".join(c for c in text if c.isalnum())


def _match(a, b):
    return SequenceMatcher(None, [_key(w) for w in a], [_key(w) for w in b], autojunk=False)


def _mid(word):
    return (word["start"]+word["end"])/2


class _Speech:
    """10 ms spectral measurements and the bundled 32 ms speech detector."""
    def __init__(self, stereo, start):
        from faster_whisper.vad import get_vad_model
        self.start = start
        mono = stereo.mean(axis=1)
        self.voice = get_vad_model()(np.pad(mono, (0, -len(mono) % 512)))
        # In a stereo mix, centered speech often emerges from a wide effects bed.
        # Compare mid and side energy between 340 Hz and 5.3 kHz. Ignore bass hits.
        frames = np.lib.stride_tricks.sliding_window_view(stereo, 512, axis=0)[::160]
        spectrum = np.fft.rfft(frames * np.hanning(512), axis=-1)[:, :, 11:170]
        left, right = spectrum[:, 0], spectrum[:, 1]
        self.level = 10*np.log10(1e-8 + np.sum(abs(left+right)**2, axis=1))
        side = 10*np.log10(1e-8 + np.sum(abs(left-right)**2, axis=1))
        self.center = np.where(side > -65, self.level-side, 0)

    def peak(self, start, end):
        a = max(0, int((start-self.start)/.032))
        b = max(a, math.ceil((end-self.start)/.032))
        return float(self.voice[a:b].max(initial=0))

    def supports(self, start, end):
        # A noisy bed can delay VAD. Accept a sustained centered voice if the
        # two transcripts agree and the detector rises in the following syllable.
        if self.peak(start, end+.22) > .25:
            return True
        a, b = (max(0, round((t-self.start)*100)) for t in (start, end))
        return (self.peak(start, end+.60) > .18 and b-a >= 12
                and np.count_nonzero(self.center[a:b] > 12) > (b-a)/2)

    def attack(self, start):
        i = round((start-self.start)*100)
        return (i >= 14 and i+10 <= len(self.level)
                and np.median(self.level[i:i+10]) > np.median(self.level[i-14:i-4])+6)

    def onset(self, a, b, length):
        """Locate the first sustained attack near a word's reliable right boundary."""
        first = max(a, b-min(.95, .32+.075*length))
        lo = max(15, round((first-self.start)*100))
        hi = min(len(self.level)-7, round((b-self.start-.045)*100))
        onset = previous = None
        for i in range(lo, hi):
            before = slice(i-15, i-2)
            after = slice(i, i+6)
            centered = max(9.5, float(np.median(self.center[before]))+3)
            louder = float(np.median(self.level[before])) + 9
            # A short pickup may have only 30 ms of centered speech before
            # the following word. Require stronger evidence for that case.
            if ((self.center[after] >= centered).sum() >= 4 or
                    (length<=3 and (self.center[after] >= centered+1.5).sum() >= 3
                     and np.median(self.center[after]) >= centered-.25) or
                    (self.level[after] >= louder).sum() >= 4):
                now = self.start+i*.01
                # A much earlier hit in the soundtrack can also be centered.
                # Restart only after a gap without evidence of a voiced syllable.
                if previous is None or (now-previous > .16 and self.peak(previous, now) < .25):
                    onset = now
                previous = now
        # An accented final syllable can be much louder than the beginning.
        # Reject an implausibly short remainder rather than cutting off the word.
        if onset is not None:
            if b-onset < min(.34, .026*length):
                return max(a, b-min(.65, .09+.045*length))
            return max(a, onset)
        # Mono dialogue or a continuous background need not have a clear attack.
        # Bound the leading silence only when the recognizer stretched the word.
        return max(a, b-min(.75, .10+.055*length))

    def release(self, end):
        """Allow the last syllable to finish, discounting detector decay."""
        i = max(0, int((end-self.start)/.032))
        if i < len(self.voice) and self.voice[i] > .65:
            for j in range(i+1, min(i+11, len(self.voice))):
                if self.voice[j] < .50:
                    return max(end, min(end+.14, self.start+j*.032-.07))
        return end


def _timings(words, speech):
    spans = [(w["start"], w["end"]) for w in words]
    for i, w in enumerate(words):
        a, b = w["start"], w["end"]
        n = len(_key(w))
        after_pause = not i or a-spans[i-1][1] > .25
        # Ending ellipses describe a trailing pause. Keep the onset next to
        # the preceding word instead of snapping it to the following phrase.
        stretched = b-a > max(.95, .14*n) and not w["text"].endswith(("...", "…"))
        if b-a > max(.36, .10+.065*n) and (after_pause or stretched):
            if b-a > .95 and speech.peak(a+.15, a+.45) > .65 and speech.peak(b-.3, b+.4) < .12:
                b = a + min(.75, .16+.065*n)
            else:
                a = speech.onset(a, b, n)
        w.update(start=round(a, 3), end=round(b, 3))
    # Whisper sometimes distributes one pause across a short lead-in and the
    # word after it. Shortening each in isolation then leaves a second, artificial
    # pause between them. Attach a weak pickup to the better-anchored next word.
    for i, (w, following) in enumerate(zip(words, words[1:])):
        a, b = spans[i]
        c, d = spans[i+1]
        n = len(_key(w))
        if (0 < n <= 3 and b-a > .55 and d-c > .85 and abs(c-b) < .06
                and (not i or a-spans[i-1][1] > .32) and following["start"]-w["end"] > .42
                and w["text"][-1].isalnum() and speech.peak(max(a, b-.40), b) < .55):
            join = following["start"]
            if speech.peak(d-.4, d) > .5:
                join = max(join, d-max(.18, .055*len(_key(following))))
            w.update(start=round(join-.04-.085*n, 3), end=round(join, 3))
            following["start"] = w["end"]
    for i, w in enumerate(words):
        if i+1 == len(words) or words[i+1]["start"]-w["end"] > .5:
            w["end"] = round(speech.release(w["end"]), 3)


def _reviewed(word):
    return any(word.get(k) for k in ("corrected", "manual", "reviewed"))


def _protected(word):
    token = word["text"].strip()
    return (_reviewed(word) or (word.get("probability") or 0) >= .95 or
            _key(word) in {"no","not","never","none","without","neither","nor","cannot"} or
            _key(word).endswith("nt") and "'" in token.replace("’","'") or
            any(c.isdigit() or (c.isalpha() and not c.isascii()) for c in token)
            or any(c.isupper() for c in token[1:]))


def _reconcile(old, fresh, check, speech, region_end, stats):
    """Keep the original spelling unless both passes corroborate a missing phrase."""
    agreed = set()
    for i, j, n in _match(fresh, check).get_matching_blocks():
        for k in range(n):
            a, b = fresh[i+k], check[j+k]
            if abs(a["end"]-b["end"]) <= .40 and _key(a):
                agreed.add(i+k)
    ops = _match(old, fresh).get_opcodes()
    anchors = sum(j in agreed for tag, _, _, j0, j1 in ops if tag == "equal"
                  for j in range(j0, j1))
    if anchors < 2 or anchors < .5*len(old):
        stats["review"] += 1
        return old

    out, uncertain = [], False
    for tag, i, stop, j, end in ops:
        prior, new = old[i:stop], fresh[j:end]
        if tag == "equal":
            for k, (original, heard) in enumerate(zip(prior, new), j):
                if (k not in agreed or _reviewed(original)
                        or abs(_mid(original)-_mid(heard)) > 4):
                    out.append(original)
                    uncertain = True
                    continue
                text = re.sub(r"^(?:\.{2,}|…)|(?:\.{2,}|…)$", "", original["text"].strip())
                # Quiet, distorted voices can fool the detector. If the ASR
                # agrees on the end and the original start is plausible, keep it.
                if (abs(original["end"]-heard["end"]) < .15
                        and .25 < original["end"]-original["start"] <= .9
                        and heard["start"]-original["start"] > .25
                        and len(_key(original)) >= 4 and speech.peak(original["start"], heard["end"]) < .25
                        and speech.attack(original["start"])):
                    heard = original
                    uncertain = True
                changed = (max(abs(heard[t]-original[t]) for t in ("start", "end")) > .055)
                if changed or text != original["text"]:
                    out.append(dict(original, text=text or original["text"].strip(),
                                    start=heard["start"], end=heard["end"], aligned=True))
                    stats["retimed"] += int(changed)
                else:
                    out.append(original)
            continue
        # Avoid rewriting uncertain names, numbers or code-switched fragments on
        # one-for-one substitutions. Require a phrase and acoustic support.
        if (len(prior) <= 1 and len(new) >= 3 and all(k in agreed for k in range(j, end))
                and (not prior or (not _protected(prior[0]) and not i
                                   and new[0]["start"] < prior[0]["start"]-.2))
                and min(w["probability"] for w in new) >= .50
                and speech.supports(new[0]["start"], new[-1]["end"])):
            out.extend(dict(w, aligned=True) for w in new)
            stats["added"] += len(new)
            stats["removed"] += len(prior)
        elif (tag == "delete" and len(prior) == 1 and i >= 2 and j-1 in agreed
              and region_end-prior[0]["end"] > .45 and not _protected(prior[0])
              and not prior[0]["text"].strip().istitle()
              and _key(prior[0]) not in {_key(w) for w in check}
              and speech.peak(prior[0]["start"], prior[0]["end"]) < .28):
            stats["removed"] += 1
        else:
            out.extend(prior)
            uncertain = True
            for word in prior:
                confidence = word.get("probability")
                if confidence is not None and confidence < .35 and not _reviewed(word):
                    word["needs_review"] = True
                    if len(stats["warnings"]) < 3:
                        stats["warnings"].append(f"Check unclear speech near {word['start']:.2f}s in the source.")
    if uncertain:
        stats["review"] += 1
    for previous, current in zip(out, out[1:]):
        if (previous["start"] < current["start"] < previous["end"]
                and (previous.get("aligned") or current.get("aligned")) and not _reviewed(previous)):
            previous["end"] = current["start"]
    return out


def _regions(segments):
    merged = []
    for a, b in sorted((float(c["start"]), float(c["end"])) for c in segments):
        if not 0 <= a < b <= 7202 or b-a > 54.01:
            raise ValueError("Invalid source interval for word alignment.")
        if merged and a-merged[-1][1] <= 2:
            merged[-1][1] = max(b, merged[-1][1])
        else:
            merged.append([a, b])
    for a, b in merged:
        # Both context windows stay within Whisper's 30-second audio limit.
        count = math.ceil((b-a)/23)
        for i in range(count):
            left, right = a+(b-a)*i/count, a+(b-a)*(i+1)/count
            yield left, right, left-(.55 if not i else 0), right+(1 if i+1 == count else 0)


def align(source, words, segments, language="auto", progress=None, *, report=None):
    """Return a new source-clock transcript. No writes, downloads or translation."""
    stats = dict(retimed=0, added=0, removed=0, regions=0, review=0, warnings=[])
    track = [dict(w) for w in words]
    regions = list(_regions(segments))
    if language not in ("auto", "en", None):
        stats["review"] = len(regions)
        stats["warnings"].append("Check the selected caption track and its timing against the original speech.")
        regions = []
    for i, (a, b, left, right) in enumerate(regions):
        if progress:
            progress(i/len(regions))
        # Anchor the 10 ms feature windows to the source clock. Changing a
        # picture handle by one frame must not shift the detector's time grid.
        start = max(0., math.floor(100*(a-1.5)+1e-6)/100)
        old = [w for w in track if left <= _mid(w) < right]
        try:
            stereo = _audio(source, start, b+2)
            mono = stereo.mean(axis=1)
            broad = _decode(mono, start, "en" if language == "en" else None)
            offset = round(max(0, a-.2-start)*RATE)
            limit = round((b+1.2-start)*RATE)
            narrow = _decode(mono[offset:limit], start+offset/RATE, "en") if broad else []
            if not broad or not narrow:
                stats["review"] += 1
                continue
            speech = _Speech(stereo, start)
            for words_in_window in (broad, narrow):
                _timings(words_in_window, speech)
            fresh = [w for w in broad if left <= _mid(w) < right]
            refined = _reconcile(old, fresh, narrow, speech, start+len(mono)/RATE, stats)
            track = [w for w in track if not left <= _mid(w) < right] + refined
            track.sort(key=lambda w: w["start"])
            stats["regions"] += 1
        except (OSError, RuntimeError, ValueError, ImportError, subprocess.TimeoutExpired):
            stats["review"] += len(regions)-i
            stats["warnings"].append("Local alignment unavailable. Original timings retained for unchecked cuts.")
            break
    if stats["review"] and not stats["warnings"]:
        stats["warnings"].append("Some words lacked agreement. Check names and captions against the audio.")
    if report is not None:
        report.update(stats)
    if progress:
        progress(1.)
    return track
