"""Measure the encoded edit on the reel clock and identify the matching source words."""
from bisect import bisect_right


def positions(rows, duration):
    if not isinstance(rows, list) or len(rows) > 150:
        raise ValueError("Choose up to 150 caption positions.")
    clean = []
    for row in rows:
        if not isinstance(row, dict) or row.get("band") not in ("raise", "lower"):
            raise ValueError("Choose a caption position.")
        a, b = row.get("start"), row.get("end")
        if (type(a) not in (int, float) or type(b) not in (int, float)
                or not 0 <= a < b <= duration + .05):
            raise ValueError("Check the phrase times against the source.")
        clean.append(dict(start=a, end=b, band=row["band"]))
    clean.sort(key=lambda row: row["start"])
    if any(a["end"] > b["start"] for a,b in zip(clean, clean[1:])):
        raise ValueError("Adjusted caption phrases overlap. Clear one position first.")
    return clean


class Review:
    def __init__(self, cuts, fps, plan):
        self.fps = fps
        self.cuts = cuts
        self.bands = plan.get("caption_positions", ())
        self.clock = []
        duration = 0.
        for cut in cuts:
            self.clock.append(duration)
            duration += cut.end - cut.start
        self.protected = set()
        self.changes = []
        self.previous = None

    def source(self, t):
        i = max(0, bisect_right(self.clock, t + 1e-8) - 1)
        return self.cuts[i].start + t - self.clock[i]

    def band(self, source_time):
        return next((row["band"] for row in self.bands
                     if row["start"] <= source_time < row["end"]), None)

    def separate(self, words):
        if not self.bands:
            return words
        result, last = [], None
        for word in words:
            band = self.band((word["start"] + word["end"]) / 2)
            result.append({**word, "phrase_start": True} if band != last else word)
            last = band
        return result

    def observe(self, t, layout, manual, uncertain, embedded):
        if embedded:
            self.protected.add(round(t * self.fps))
        current = layout, manual, uncertain
        if current != self.previous:
            if self.previous or uncertain or layout in ("Grid", "Stack"):
                self.changes.append(dict(time=round(t, 3), layout=layout,
                                         manual=manual, uncertain=uncertain))
            self.previous = current

    def issues(self, groups, shown):
        issues = []
        for i, group in enumerate(groups):
            for j, (start, end, word) in enumerate(group):
                actual = shown.get((i,j))
                if actual is not None and actual - start <= 1/self.fps + .001:
                    continue
                frame = int(start*self.fps + .999999)
                protected = frame in self.protected
                reason = ("Source text protected" if protected else
                          "Highlight started late" if actual is not None else
                          "No highlight frame")
                issues.append(dict(time=round(start,3), source=round(self.source(start),4),
                                   word=word, reason=reason, protected=protected,
                                   delay=None if actual is None else round((actual-start)*1000)))
        return issues
