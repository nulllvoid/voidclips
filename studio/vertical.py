"""Compose two synchronous landscape feeds directly from each decoded source frame."""
from dataclasses import dataclass
from functools import lru_cache

from PIL import Image

from .visuals import H, W, shot_at


STACK_MODES = ("stack", "stack_reverse")
DIVIDER = 980


@dataclass(frozen=True)
class View:
    split: float | None = None
    reverse: bool = False


def frames(cuts, schedule, default, fps, hold_at=None):
    """Resolve layout once on the edit clock, including reordered and repeated cuts."""
    # An earlier manual cut can cover the same source times as a later auto cut.
    splits = [s for s in schedule if 'split' in s]
    views = {}
    count = 0
    for cut in cuts:
        mode = cut.framing or default
        if mode == "portrait":
            views.update(dict.fromkeys(range(cut.first, cut.stop), View()))
            continue
        if mode not in STACK_MODES and (mode != "auto" or not splits):
            continue
        previous = None
        for n in range(cut.first, cut.stop):
            t = cut.start + (n-cut.first)/fps
            if cut is cuts[-1] and hold_at is not None:
                t = min(t, hold_at)
            shot = shot_at(splits, t)
            detected = (shot or {}).get("split")
            if mode == "auto":
                if detected is None:
                    previous = None
                    continue
                # In asymmetrical news layouts the presenter occupies the narrow feed.
                split, reverse = detected, detected > .52
            else:
                split = cut.split_fraction or detected or .5
                reverse = mode == "stack_reverse"
            identity = shot if shot is not None else cut
            if previous is not identity:
                count += 1
            previous = identity
            views[n] = View(split, reverse)
    return views, count


def _tile(image, x0, x1, height, cover):
    """Fill one pane without stretching or sampling pixels from the opposite feed."""
    width = x1 - x0
    available = image.height * (.805 if cover else 1.)
    w = min(width, available * W / height)
    h = w * height / W
    x = x0 + (width - w)/2
    # A narrow news desk has little headroom. Trim mainly below the shoulders.
    y = min((available - h)/2, image.height * .025)
    return image.resize((W, height), Image.Resampling.BILINEAR,
                        box=(x, y, min(x1, x+w), min(image.height, y+h)))


@lru_cache(maxsize=1)
def _seam():
    # A soft shadow blends the caption safe area into the surrounding pictures.
    mask = Image.new("L", (1, 340))
    mask.putdata([round(175 * (1 - abs(y-170)/170)**1.5) for y in range(340)])
    return mask.resize((W,340))


def compose(image, view, cover=False):
    if view.split is None:
        return _tile(image, 0, image.width, H, cover)
    edge = image.width * view.split
    gutter = min(0.007 * image.width, edge/4, (image.width-edge)/4)
    left, right = (0, edge-gutter), (edge+gutter, image.width)
    top, bottom = (right, left) if view.reverse else (left, right)
    out = Image.new("RGB", (W, H))
    out.paste(_tile(image, *top, DIVIDER, cover))
    out.paste(_tile(image, *bottom, H-DIVIDER, cover), (0, DIVIDER))
    out.paste((7, 10, 14), (0, DIVIDER-170, W, DIVIDER+170), _seam())
    return out
