"""ClipStudio 7.2 sentence and visual window ranking on the Studio source clock."""
import math
import re
from bisect import bisect_right
from itertools import accumulate

from . import action, editor


_HOOKS = re.compile(
    r"\b(why|how|secret|mistake|never|always|truth|problem|nobody|best|worst|"
    r"imagine|here['’]s|the thing is|what if)\b", re.I)
_WEAK = re.compile(
    r"^(and|but|so|or|um|uh|like|because|which|also|then|yeah|okay|right|well|"
    r"he|she|it|they|this|that|these|those)\b", re.I)
_STOP = set("and are but can does for from how that the their this what when where which who why with".split())
_FPS = 2


class _Activity:
    """Reuse the shot scan at ClipStudio's two samples per second without decoding again."""

    def __init__(self, scan, focus):
        values = [0.] * math.ceil(scan["duration"] * _FPS)
        self.cuts = set()
        for shot in scan.get("shots", ()):
            i = max(0, round(shot["start"] * _FPS))
            j = min(len(values), round(shot["end"] * _FPS))
            if i >= j:
                continue
            # Studio already measures contrast, exposure and detail in each shot.
            motion = shot.get("motion", 0)
            clarity = shot.get("visibility", 1)
            quality = shot.get("score", 0) / 100
            v = .48 * motion * (.3 + .7 * clarity) + .22 * (clarity + quality)
            values[i:j] = [v] * (j-i)
            if i:
                self.cuts.add(i)
                values[i] += .08
        # A long take can have nearly constant average motion and a short burst.
        # Local event samples distinguish those sections when an action scan exists.
        requested = {k for k, (_, pattern) in action.SIGNALS.items()
                     if re.search(r"\b(?:" + pattern + r")\w*", focus, re.I)}
        self.events = []
        for row in scan.get("events", ()):
            t = row["time"]
            if not 0 <= t < scan["duration"]:
                continue
            weights = {k: row.get(k, 0) * (3 if k in requested else 1) for k in action.SIGNALS}
            strength = sum(weights.values()) / 4
            if strength:
                values[int(t * _FPS)] += strength
                name = action.SIGNALS[max(weights, key=weights.get)][0]
                self.events.append((strength, t, name))
        self.sums = list(accumulate(values, initial=0.))

    def score(self, start, end):
        """Weight sustained activity, the first three seconds and natural cuts."""
        i, j = round(start * _FPS), min(len(self.sums)-1, round(end * _FPS))
        if i >= j:
            return 0.
        k = min(j, i + 3 * _FPS)
        average = (self.sums[j] - self.sums[i]) / (j-i)
        opening = (self.sums[k] - self.sums[i]) / (k-i)
        return .80 * average + .15 * opening + .025 * ((i in self.cuts) + (j in self.cuts))


def speech(lines, scan, mode, lo, hi, focus):
    """Return descending (score, first, last) with inclusive transcript indices."""
    total = scan["duration"]
    activity = _Activity(scan, focus) if mode == "auto" else None
    terms = set(re.findall(r"\w{3,}", focus.casefold())) - _STOP
    counts = [len(line.text.split()) for line in lines]
    matches = [terms.intersection(re.findall(r"\w+", line.text.casefold())) for line in lines]
    joined = [editor._continuation(lines, i) or bool(editor._CHALLENGE.search(line.text))
              for i, line in enumerate(lines)] + [False]
    unfinished = [editor._TRAIL.search(line.text) for line in lines]
    ideal = (lo + hi) / 2
    ranked = []
    for first, line in enumerate(lines):
        if line.excluded or joined[first]:
            continue
        opening, count, hits = "", 0, set()
        for last in range(first, len(lines)):
            row = lines[last]
            length = round(row.end - line.start, 3)
            if row.excluded or length > hi or row.end > total:
                break
            count += counts[last]
            hits.update(matches[last])
            if len(opening) < 160:
                opening = (opening + " " + row.text).lstrip()[:160]
                hook = .3 * min(len(_HOOKS.findall(opening)), 3) + .4 * ("?" in opening)
                hook -= bool(_WEAK.match(opening))
            if not count or length < lo or joined[last+1] or unfinished[last]:
                continue
            score = 1 - abs(length-ideal) / ideal + hook + min(count / length, 3.) / 3
            if not row.text.rstrip("\"”’') ").endswith((".", "?", "!", "।", "॥", "！", "？")):
                score -= .7
            weight = .43 + .13 * score
            if activity:
                weight += .24 * activity.score(line.start, row.end)
            if terms:
                weight += .25 * min(1., len(hits) / min(3, len(terms)))
            ranked.append((weight, first, last))
    ranked.sort(key=lambda row: row[0], reverse=True)
    return ranked


def choose(ranked, count):
    """Pick up to count disjoint (score, start, exclusive end) tuples in time order.

    A single strong middle clip can block two complete clips. Keep the best
    attainable batch at each end time so a short source can still meet the count.
    """
    ranked = [item for item in ranked if 0 <= item[1] < item[2] < math.inf]
    ends = sorted({end for _, _, end in ranked})
    slots = {end: i for i, end in enumerate(ends, 1)}
    rows = [(item, bisect_right(ends, item[1]), slots[item[2]]) for item in ranked]
    best = [(0., ())] * (len(ends) + 1)
    for _ in range(count):
        next_best = [None] * len(best)
        for item, before, at in rows:
            prefix = best[before]
            if prefix is None:
                continue
            score = prefix[0] + item[0]
            if next_best[at] is None or score > next_best[at][0]:
                next_best[at] = (score, (*prefix[1], item))
        for i in range(1, len(next_best)):
            previous = next_best[i-1]
            if previous and (next_best[i] is None or previous[0] >= next_best[i][0]):
                next_best[i] = previous
        if next_best[-1] is None:
            break
        best = next_best
    return list(best[-1][1])


def visual(scan, count, lo, hi, focus, reserved=()):
    """Choose disjoint short, medium and long visual windows, including the last start."""
    total = scan["duration"]
    if total < lo or count < 1:
        return []
    activity = _Activity(scan, focus)
    ideal = min((lo + hi) / 2, max(lo, math.floor(total / count)))
    step = max(1, round(min(3, lo / 8) * _FPS))
    ranked = []
    for length in sorted({lo, ideal, min(hi, total)}):
        last = round(total - length, 3)
        starts = {i / _FPS for i in range(0, math.floor(last * _FPS) + 1, step)}
        starts.update(i / _FPS for i in activity.cuts if i / _FPS <= last)
        # Preserve exact tilings even when a length doesn't divide the search step.
        starts.update(i * length for i in range(count) if i * length <= last)
        starts.update(s["end"] for s in reserved if s["end"] <= last)
        starts.add(last)
        for a in sorted(starts):
            b = round(a + length, 3)
            if b > total or any(a < s["end"] and b > s["start"] for s in reserved):
                continue
            value = activity.score(a, b)
            if value > 0:
                ranked.append((value + .04 * (1 - abs(length-ideal) / ideal), a, b))

    plans = []
    for _, a, b in choose(ranked, count):
        _, t, label = max((event for event in activity.events if a <= event[1] < b),
                          default=(0, a, "Visual highlight"))
        title = f"{label} at {int(t//60)}m {t%60:04.1f}s"
        plans.append(dict(title=title, hook=label, opening="none", takeaway="", caption=title,
                          reason="Selected for visual activity and scene timing. Check the lead-in and result.",
                          event=t, action_mode=True, segments=[dict(start=a, end=b)]))
    return plans
