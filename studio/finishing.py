"""Plan on the source clock. Only the renderer converts a cut to output frames."""
from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
import re
import tempfile

import av
from PIL import Image, ImageDraw, ImageFont, ImageOps

from . import shots, vertical


def _overview(scan):
    """Cover the whole source even when all the action is concentrated in one scene."""
    moments = shots.best_frames(scan, limit=12)
    pool = scan["shots"]
    for i in range(12):
        a, b = scan["duration"]*i/12, scan["duration"]*(i+1)/12
        choices = [s for s in pool if a <= s["keyframe"] < b and s["visibility"] > .2]
        if choices:
            moments.append(max(choices, key=lambda s: s["score"])["keyframe"])
        elif any(s["start"] < b and s["end"] > a and s["visibility"] > .35 for s in pool):
            moments.append(round((a+b)/2, 3))
    return sorted(set(moments))


def _sheet(media, times, target):
    """Create only a time-labelled, low-resolution overview for opted-in jobs."""
    board = Image.new("RGB", (4*304, ((len(times)+3)//4)*196), "#101115")
    draw = ImageDraw.Draw(board)
    font = ImageFont.load_default(size=15)
    with av.open(str(media)) as src:
        stream = src.streams.video[0]
        origin = float((stream.start_time or 0)*stream.time_base)
        for index, t in enumerate(times):
            x, y = index % 4*304, index//4*196
            src.seek(int((origin+t)/stream.time_base), stream=stream)
            for frame in src.decode(stream):
                if frame.time is None or frame.time < origin+t-.025:
                    continue
                im = frame.to_image()
                if frame.rotation:
                    im = im.rotate(frame.rotation, expand=True)
                board.paste(ImageOps.pad(im,(300,168)), (x,y))
                draw.text((x+4,y+169),f"{t:.2f}s",font=font)
                break
    board.save(target, quality=85)


@contextmanager
def evidence(media, scan, project):
    """Local shot measurements by default. No source files or images in the request."""
    frames = _overview(scan)
    context = dict(duration=scan["duration"], frames=frames, images=[], shots=scan["shots"],
                   cuts=[s["start"] for s in scan["shots"][1:]],
                   peaks=shots.best_frames(scan,limit=20),
                   trailer=bool(re.search(r"\b(trailer|teaser)\b",project["title"],re.I)))
    if not frames or project.get("share_frames") is not True:
        yield context
        return
    with tempfile.TemporaryDirectory(prefix="voidclips-shots-") as temp:
        sheet = Path(temp)/"overview.jpg"
        _sheet(media, frames, sheet)
        context["images"] = [sheet]
        yield context


def _middle(w):
    return (w["start"]+w["end"])/2


def _token(w):
    return re.sub(r"[^\w]", "", w["text"].lower())


def _edge(words, original, lo, hi, first):
    """Follow a word shifted across an ASR boundary without grabbing the next sentence."""
    edge = original[0 if first else -1]
    nearby = [(i,w) for i,w in enumerate(words)
              if lo-.8 <= _middle(w) <= hi+.8 and _token(edge)==_token(w)]
    if nearby:
        i,w=min(nearby,key=lambda item:abs(_middle(item[1])-_middle(edge)))
        if abs(_middle(w)-_middle(edge))<.9:
            return i
    inside = [i for i,w in enumerate(words) if lo<=_middle(w)<hi]
    return inside[0 if first else -1] if inside else None


def boundaries(segments, original, words, duration, scan, *, reserved=(), limit=54):
    """Correct only proposed edits. Keep quiet handles within their own speech gap."""
    result = []
    warnings = []
    budget = max(0, limit-sum(c["end"]-c["start"] for c in segments))
    for pos, cut in enumerate(segments):
        a,b = cut["start"],cut["end"]
        old = [w for w in original if a<=_middle(w)<b]
        if not old:
            raise ValueError("A proposed cut contains no speech.")
        i,j = (_edge(words,old,a,b,first) for first in (True,False))
        if i is None or j is None or j<i:
            raise ValueError("The selected line could not be confirmed in the soundtrack.")
        first, last = words[i], words[j]
        others = [*reserved,*result,*segments[pos+1:]]
        floor = max([0., words[i-1]["end"] if i else 0.] +
                    [s["end"] for s in others if s["end"]<=a])
        ceiling = min([duration,words[j+1]["start"] if j+1<len(words) else duration] +
                      [s["start"] for s in others if s["start"]>=b])
        # Keep a recovered opening clause even if its first word wasn't in
        # the primary pass. Never open on a preceding exchange.
        while i and a<=_middle(words[i-1]) and words[i-1]["end"]>=first["start"]-.25:
            if re.search(r"[.!?]$", words[i-1]["text"]):
                break
            i -= 1
            first = words[i]
            floor = max([0.,words[i-1]["end"] if i else 0.] +
                        [s["end"] for s in others if s["end"]<=a])
        start = max(floor, min(a,first["start"]-.14))
        # Avoid a few stray frames from the previous scene. Prefer an
        # adjacent, legible action beat when the original opening is static.
        edges = [s for s in scan["shots"] if max(floor,first["start"]-.62)<=s["start"]
                 <=first["start"]-.075 and s["visibility"]>.32 and s["end"]>first["start"]]
        if edges and (start>=edges[-1]["start"]-.28 or edges[-1]["motion"]>.45):
            start = edges[-1]["start"]
        end = min(ceiling,max(b,last["end"]+(.43 if pos==len(segments)-1 else .18)))
        # Spend available time on speech and the final syllable before any lead-in.
        end = min(end,b+budget)
        start = max(start,a-max(0,budget-(end-b)))
        start,end = round(max(0,start),3),round(min(duration,end),3)
        if end-start<.2 or start>first["start"]+.045 or end<last["end"]-.045:
            raise ValueError("The complete line does not fit the available speech window.")
        if pos==len(segments)-1 and end-last["end"]<.08:
            warnings.append("The final word runs close to the source boundary.")
        result.append({**cut,"start":start,"end":end})
        budget = max(0,budget-(end-start)+(b-a))
    return result,warnings


def decisions(plan, scan, words=()):
    """Use a separate picture schedule so a shot change never splits an audio word."""
    cuts = plan["segments"]
    chosen, offset, windows = [], 0., []
    for cut in cuts:
        a,b=cut["start"],cut["end"]
        windows.append((offset,a,b))
        for s in scan["shots"]:
            t = s["keyframe"]
            if a<=t<b:
                chosen.append((s["score"], round(offset+t-a,3), t))
        offset+=b-a
    # For the cover prefer an expressive frame early enough to avoid spoilers.
    eligible = [s for s in chosen if .08<=s[1]<=max(1.,offset*.68)]
    cover = max(eligible or chosen or [(0,min(.4,offset/2),0)],
                key=lambda item:item[0]-12*item[1]/offset)
    from .render import FPS
    last_frame=max(0,round(offset*FPS)-1)/FPS
    keys = []
    for n in range(5):
        lo,hi=offset*n/5,offset*(n+1)/5
        pool=[item for item in chosen if lo<=item[1]<hi]
        if n==0: hi=min(hi,1.2)
        if n==4: lo=max(lo,offset-1.25)
        t=max((item for item in pool if lo<=item[1]<hi),default=(0,(lo+hi)/2,None))[1]
        t=min(t,last_frame)
        base,a,b=next(w for w in reversed(windows) if w[0]<=t)
        keys.append(dict(time=round(t,3),source=round(min(b,t-base+a),3)))
    # A manual order still uses the detected divider unless its width was specified.
    schedule = shots.schedule(scan, [
        {**cut, "framing": "auto"} if cut.get("framing") in vertical.STACK_MODES
        and "split_fraction" not in cut else cut for cut in cuts])
    # When the protective audio handle would flash the first few frames
    # of a different scene, hold the closing picture through that handle.
    # Only freeze *after* the line, leaving every sample of dialogue intact.
    hold=None
    last=cuts[-1]
    release=max((w["end"] for w in words if last["start"]<=_middle(w)<last["end"]),default=None)
    if release is not None and len(schedule)>1:
        switch=schedule[-1]["start"]
        if (switch>last["start"]+.25 and release+.085<=switch and last["end"]-switch<.42
                and any(s["start"]==switch and s["end"]>last["end"]+.08 for s in scan["shots"])):
            hold=round(switch-.085,3)
            for item in keys:
                if item["time"]>=windows[-1][0] and item["source"]>=hold:
                    item["source"]=hold
            if cover[1]>=windows[-1][0] and cover[2]>=hold:
                cover=(0,windows[-1][0]+hold-last["start"],hold)
            schedule.pop()
            schedule[-1]["end"]=last["end"]
    return dict(schedule=schedule,cover=cover[1],keys=keys,hold=hold)


def storyboard(video, keys):
    """Decode actual rendered frames, including final captions and framing."""
    board = Image.new("RGB",(180*len(keys),320))
    i=0
    with av.open(str(video)) as src:
        stream=src.streams.video[0]
        stream.codec_context.thread_count=4
        for frame in src.decode(stream):
            while i<len(keys) and frame.time>=keys[i]["time"]-.02:
                board.paste(frame.to_image().resize((180,320),Image.Resampling.LANCZOS),(180*i,0))
                i+=1
            if i==len(keys):
                break
    if i!=len(keys):
        raise ValueError("The rendered picture ended before its final keyframe.")
    board.save(video.with_suffix(".frames.jpg"),quality=91)
