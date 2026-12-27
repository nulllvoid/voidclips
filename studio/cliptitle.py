"""Extract short ClipStudio topic labels from speech without a model or network."""
from collections import Counter
import re


_BREAKS = set("""
a an and or as at by for from in into of on the to up with about over after before
but so while because however if when where what why who which how than then there here
is are was were be been being i me my we us our you your he him his she her they them
their this these those that it its am i'm he's she's it's that's we're you're i've
would should could may can must will have has had having do does did get got just
really very also all each every anything everything something thing things some any
more only too even many much other still always now like well okay ok um uh yeah yes
hey guys hello everyone welcome today actually basically let's talk talking discuss
explain tell say says said think know mean means want see look watch thanks please
subscribe video podcast episode channel show make makes made take give go going come
work works use used using try start help helps find learn need keep keeps happened
added cut changed change matters important good question people protects lead leads
improve improves mujhe aaj batana ki ka ke ko hai hain hoon aur mein kya kaam
""".split())
_NOISE = re.compile(
    r"https?://\S+|[@#]\S+|\b(?:shocking truth|what happens next|you won't believe|"
    r"watch (?:till|until) the end|everything changed|must watch|viral clip)\b", re.I)
_TOKEN = re.compile(r"[+\-₹$£€]?\d+(?:[.,–-]\d+)*%?\w*|[^\W_]+(?:[-'][^\W_]+)*|[^\s]")
_NEGATIVE = {"not", "no", "never", "cannot", "without", "nahi"}


def _phrases(words):
    """Keep the subject of a denial. Never turn a rejected claim into a headline."""
    run = []
    denied = False
    for word in [*words, "."]:
        key = word.casefold()
        boundary = not any(c.isalnum() for c in word)
        if key == "nahi":  # Hinglish can negate the preceding phrase.
            run = []
        if key in _NEGATIVE or key.endswith("n't"):
            denied = True
        if boundary or denied or key in _BREAKS:
            if run:
                yield run
                run = []
            if word in ".!?,;।":
                denied = False
        else:
            run.append(word)


def headline(text, title, focus=""):
    """Rank phrases across the excerpt. Metadata can boost a match, never supply it."""
    speech = _NOISE.sub(" . ", text.replace("’", "'"))
    words = _TOKEN.findall(speech)
    counts = Counter(w.casefold() for w in words)
    prior = set(_TOKEN.findall(title.casefold()))
    wanted = set(_TOKEN.findall(focus.casefold()))
    lines = {tuple(_TOKEN.findall(s.casefold())) for s in re.split(r"[.!?।\n]", speech)}
    candidates = {}
    for run in _phrases(words):
        width = min(len(run), 3)
        for start in range(len(run) - width + 1):
            phrase = run[start:start + width]
            keys = tuple(w.casefold() for w in phrase)
            if (keys in lines or len(set(keys)) < width or
                    not any(len(w) > 1 and w[0].isalpha() for w in keys)):
                continue
            label = " ".join(w[:1].upper() + w[1:] if w.islower() else w for w in phrase)
            if len(label) <= 48:
                score = sum(min(counts[k], 3) + (k in prior) + 2 * (k in wanted) for k in keys)
                candidates.setdefault(keys, (score, label))
    if not candidates:
        return ""

    ranked = sorted(candidates, key=lambda k: candidates[k][0], reverse=True)
    best = ranked[0]
    score, label = candidates[best]
    # Pair equally strong subjects in spoken order, without inventing a relationship.
    for other in ranked[1:]:
        weight, second = candidates[other]
        if weight < score or weight < 2:
            break
        if (len(best) + len(other) < 6 and set(best).isdisjoint(other)
                and len(label) + len(second) + 3 <= 48):
            return f"{label} & {second}"
    return label
