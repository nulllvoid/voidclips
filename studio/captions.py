"""Timed subtitle corrections and collision checks for the portrait compositor."""

from __future__ import annotations

import math
import re
from functools import lru_cache

import numpy as np
from PIL import Image


def _checked(track):
    """Keep edited text and phrase breaks tied to source time, never output time."""
    previous = 0.0
    for item in track:
        a, b = float(item["start"]), float(item["end"])
        text = str(item["text"]).strip()
        if not (previous <= a <= b and math.isfinite(b) and text):
            raise ValueError("Subtitle words must be nonempty and in source time order.")
        previous = a
        yield {**item, "start": a, "end": b, "text": text}


def _repair_times(track):
    """Distribute a run of tied ASR timestamps within its available audio."""
    i = 0
    while i < len(track):
        start = track[i]["start"]
        j = i + 1
        while j < len(track) and track[j]["start"] == start:
            j += 1
        stop = max(w["end"] for w in track[i:j])
        if j < len(track):
            stop = min(stop, track[j]["start"])
        if stop == start:
            if i and track[i-1]["end"] == start:
                # An untimed word at a phrase end borrows the preceding slot.
                i -= 1
                start = track[i]["start"]
            elif j < len(track):
                stop = min(start + .2 * (j-i), track[j]["start"])
        if j-i > 1 or track[i]["end"] != stop:
            for k in range(i, j):
                track[k]["estimated_time"] = True
                track[k]["start"] = start + (stop-start) * (k-i) / (j-i)
                track[k]["end"] = start + (stop-start) * (k+1-i) / (j-i)
        i = j
    return track


def prepare_words(words, plan):
    """Use a reviewed subtitle track when provided, otherwise clean up ASR boundaries."""
    reviewed = plan.get("subtitle_words")
    track = list(_checked(reviewed if reviewed is not None else words))
    if reviewed is not None:
        return _repair_times(track)

    corrected = []
    for i, word in enumerate(track):
        # Only fix the standalone idiom. Financial uses of "maturities" are valid.
        if (word["text"].lower() == "maturities" and i+3 < len(track)
                and (i == 0 or track[i-1]["end"] + .5 < word["start"]
                     or re.search(r"[.!?]$", track[i-1]["text"]))
                and track[i+1]["text"].lower() == "when"
                and track[i+2]["text"].lower() == "you"
                and track[i+3]["text"].lower().strip(",.!?") in {"realize", "realise"}
                and track[i+3]["start"] - word["end"] < 1.5):
            boundary = word["start"] + .8 * (word["end"] - word["start"])
            corrected.append({**word, "end": boundary, "text": "Maturity"})
            corrected.append({"start": boundary, "end": word["end"], "text": "is"})
        else:
            corrected.append(word)
    return _repair_times(corrected)


def _has_text(image):
    """Look for repeated bright glyph strokes in the region used for subtitles."""
    width, height = image.size
    area = (.03 * width, .59 * height, .97 * width, .855 * height)
    band = image.resize((300, 150), Image.Resampling.BILINEAR, box=area)
    pixels = np.asarray(band, dtype=np.int16)[:, :, :3]
    r, g, b = pixels.transpose(2, 0, 1)
    white = (r > 221) & (g > 219) & (b > 214) & (np.abs(r-b) < 34)
    yellow = (r > 230) & (g > 193) & (b < 85)
    ink = white | yellow
    strokes = np.count_nonzero(ink[:, 1:] != ink[:, :-1], axis=1)
    coverage = ink.sum(axis=1)
    rows = np.flatnonzero((strokes >= 18) & (coverage >= 18) & (coverage <= 180))
    if len(rows) < 7 or strokes[rows].max() < 26:
        return False
    runs = np.split(rows, np.flatnonzero(np.diff(rows) > 2) + 1)
    return any(7 <= len(run) <= 41 for run in runs)


def _small_text(image, wide):
    """Check for tightly packed letter strokes at the foot of a widescreen insert.

    In a portrait crop the same subtitles can extend off both sides, below the
    safe region. Detect them separately from the larger readable caption band.
    """
    w, h = image.size
    y0, y1 = (.566, .646) if wide else (.855, .959)
    strip = image.crop((0, round(y0*h), w, round(y1*h))).convert("L")
    if w != 1080:
        strip = strip.resize((1080, max(1, round(1920 * (y1-y0)))))
    ink = np.asarray(strip) > 188
    edges = np.count_nonzero(ink[:, 1:] != ink[:, :-1], axis=1)
    if edges.max(initial=0) < (42 if wide else 34):
        return False
    area = ink.sum(axis=1)
    rows = np.flatnonzero((edges >= 26) & (area >= 32) & (area < 650))
    if len(rows) < (10 if wide else 18):
        return False
    runs = np.split(rows, np.flatnonzero(np.diff(rows) > 2) + 1)
    low, high = (6, 44) if wide else (13, 67)
    return any(low <= len(run) <= high for run in runs)


@lru_cache(maxsize=4)
def _shade(width, height, wide):
    """Softly fade into the existing lower-third background above the baked text."""
    source = (.515, .572, .65, .77) if wide else (.785, .851, 1., 1.)
    start, top, bottom, stop = [round(point * height) for point in source]
    if wide:
        levels = np.interp(np.arange(start, stop), [start, top, bottom, stop], [0, 255, 255, 0])
    else:
        levels = np.interp(np.arange(start, stop), [start, top], [0, 255])
    mask = Image.fromarray(levels.astype("uint8")[:, None]).resize((width, stop-start))
    return (0, start, width, stop), mask


class CaptionGuard:
    """Detect text after cropping, with reviewed source intervals taking precedence."""
    def __init__(self, cuts=(), plan=None, fps=24):
        self.ranges = None
        self.cover = (plan or {}).get("cover_subtitles",False)
        self.last_text = -math.inf
        self.last_small = -math.inf
        self.wide = None
        self.fps = fps
        self.starts = {cut.first for cut in cuts}
        self.montage = (plan or {}).get("style_kind")=="highlights" and bool((plan or {}).get("_shots"))
        self.previous_ink = None
        self.stable = 0
        for cut in cuts:
            for shot in (plan or {}).get("_shots",()):
                if cut.start<shot["start"]<cut.end:
                    self.starts.add(cut.first+round((shot["start"]-cut.start)*fps))
        ranges = (plan or {}).get("embedded_ranges")
        if ranges is not None:
            self.ranges = []
            for cut in cuts:
                for interval in ranges:
                    a = max(cut.start, float(interval["start"]))
                    b = min(cut.end, float(interval["end"]))
                    if b > a:
                        offset = cut.first / fps - cut.start
                        self.ranges.append((a + offset, b + offset))

    def mask_small(self, raw, t, wide):
        """Cover illegible source captions while retaining space for the corrected track."""
        if self.ranges and any(a <= t < b for a, b in self.ranges):
            return raw
        if self.wide != wide or round(t * self.fps) in self.starts:
            self.wide = wide
            self.last_small = -math.inf
            self.previous_ink = None
            self.stable = 0
        small = _small_text(raw,wide)
        if self.montage and not self.cover:
            # A burst of sparks or a moving reflection can look like tiny
            # lettering in one frame. Require persistent strokes at the same
            # position and never carry that mask into the following shot.
            ink = None
            if small:
                lo,hi = (.566,.646) if wide else (.855,.959)
                strip = raw.crop((0,round(lo*raw.height),raw.width,round(hi*raw.height)))
                ink = np.diff((np.asarray(strip.convert("L"))>188).astype(np.int8),axis=1)!=0
            if ink is not None and self.previous_ink is not None and ink.shape==self.previous_ink.shape:
                overlap = np.count_nonzero(ink & self.previous_ink)
                self.stable = self.stable+1 if overlap>.52*max(ink.sum(),self.previous_ink.sum()) else 0
            else:
                self.stable = 0
            self.previous_ink = ink
            small = self.stable>=2
        if self.cover or small:
            self.last_small = t
        # Do not flicker through a brief pause between successive subtitle lines.
        age = t - self.last_small
        if not 0 <= age < .65:
            return raw
        box, mask = _shade(*raw.size, wide)
        if age > .45:
            mask = mask.point(lambda value: value * (.65-age) / .2)
        out = raw.copy()
        out.paste((12, 16, 20), box, mask)
        return out

    def detect(self, raw, t):
        if self.ranges is not None:
            return any(a <= t < b for a, b in self.ranges)
        if round(t * self.fps) in self.starts:
            self.last_text = -math.inf
        if _has_text(raw):
            self.last_text = t
        # Bridge isolated misses during highlighting and motion blur.
        return 0 <= t - self.last_text < .12
