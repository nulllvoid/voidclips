"""Local, transcript-free selection from changes in picture and original sound."""
import math
import re

import av
import numpy as np

from . import shots


def levels(path, duration):
    """Measure short energy peaks on the source clock with constant decoder memory."""
    buckets = np.zeros(math.ceil(duration*4)+1)
    with shots._open_video(path) as media:
        if not media.streams.audio:
            raise ValueError("Action highlights require the original audio.")
        stream = media.streams.audio[0]
        origin = float((stream.start_time or 0) * stream.time_base)
        mono = av.AudioResampler(format="flt",layout="mono",rate=8000)
        for source in media.decode(stream):
            for frame in mono.resample(source):
                if frame.time is None:
                    continue
                i = int(4*(frame.time-origin))
                if 0 <= i < len(buckets):
                    block = frame.to_ndarray()
                    buckets[i] = max(buckets[i], float(np.sqrt(np.mean(block*block))))
    db = 20*np.log10(np.maximum(1e-5,buckets))
    # A raised background alone is weak evidence. Reward local contrast.
    base = np.median(np.lib.stride_tricks.sliding_window_view(np.pad(db,16,mode="edge"),33),axis=1)
    return np.clip((db-base)/16,0,1) * np.clip((db+65)/30,0,1)


def events(times, tiles, visibility, levels):
    """A change near a screen edge is a possible HUD update, never a recognized game event."""
    if len(times)<2:
        return []
    delta = np.abs(np.diff(tiles,axis=0)).mean(axis=3)
    center = delta[:,3:-3,5:-5].mean(axis=(1,2))
    edges = np.maximum.reduce([z.mean(axis=(1,2)) for z in (
        delta[:,:3], delta[:,-3:], delta[:,:,:5], delta[:,:,-5:])])
    motion = np.clip(center/35,0,1)
    hud = np.clip((edges-center)/24,0,1)
    rows = {}
    for i,t in enumerate(times[1:]):
        if visibility[i+1] < .22:
            continue
        j = int(t*4)
        # Keep the adjacent reaction when a visual change precedes a sound.
        volume = float(np.max(levels[max(0,j-1):j+6],initial=0))
        change = min(1., float(center[i])/70)
        activity = float(motion[max(0,i-2):i+3].mean())
        row = dict(time=round(float(t),3), motion=round(activity,3), sound=round(volume,3),
                   scene=round(change,3), edge=round(float(hud[i]),3))
        weight = sum(row[k] for k in ("motion","sound","scene","edge"))
        sec = int(t)
        if weight>.18 and (sec not in rows or weight>rows[sec][0]):
            rows[sec] = (weight,row)
    return [row for _,row in rows.values()]


SIGNALS = {
    "motion": ("Fast movement", r"action|chase|race|speed|ride|fast|motion|movement|fight|jump|drift"),
    "sound": ("Sound peak", r"sound|loud|audio|reaction|cheer|laugh|shout|applause|crowd"),
    "scene": ("Scene change", r"reveal|transition|scene|cut|flash|surprise"),
    "edge": ("Screen edge change", r"score|hud|overlay|counter|health|win|kill"),
}


def rank(rows, focus, duration, count, reserved=()):
    """Rank non-overlapping continuous windows with lead-in and aftermath."""
    requested = {k for k,(_,pattern) in SIGNALS.items()
                 if re.search(r"\b(?:"+pattern+r")\w*\b",focus,re.I)}
    def score(row):
        value = sum(row[k]*(3 if k in requested else 1) for k in SIGNALS)
        return value + min(row["sound"],max(row["scene"],row["motion"],row["edge"]))
    length = min(18.,duration,max(8.,duration/count))
    chosen = []
    for row in sorted(rows,key=score,reverse=True):
        start = round(max(0.,min(duration-length,row["time"]-.45*length)),3)
        end = round(min(duration,start+length),3)
        if any(start < c["end"] and c["start"] < end for c in reserved):
            continue
        if any(start<b and a<end for a,b,_ in chosen):
            continue
        chosen.append((start,end,row))
        if len(chosen)>=count:
            break
    return chosen


def find(data):
    """Reweight a completed action scan without decoding again or changing a project."""
    from . import projects as db
    p = db.load(data["id"])
    r = db.reel(p,data["rid"])
    if not (p.get("action_mode") and r and r["rev"] == data.get("rev")
            and r["state"] in ("planned","review","failed")):
        raise ValueError("Open an editable action draft to find highlights.")
    scan = db.read(db.JOBS / p["id"] / "shots.json")
    reserved=[c for other in p["reels"] if other!=r for c in other["plan"]["segments"]]
    focus=str(data.get("focus",""))[:350]
    if p.get("pipeline")=="clipstudio":
        from .cliprank import visual
        matches=visual(scan,6,p["min_seconds"],p["max_seconds"],focus,reserved)
    else:
        matches=plans(scan,focus,6,reserved,allow_empty=True)
    current=[(c["start"],c["end"]) for c in r["plan"]["segments"]]
    return dict(matches=[m for m in matches if [(c["start"],c["end"]) for c in m["segments"]]!=current])


def plans(scan, focus, count, reserved=(), *, allow_empty=False):
    result = []
    for start,end,row in rank(scan["events"],focus,scan["duration"],count,reserved):
        cues = sorted(SIGNALS,key=lambda k:-row[k])
        label = SIGNALS[cues[0]][0]
        time = row["time"]
        title = f"{label} at {int(time//60)}m {time%60:04.1f}s"
        reason = " · ".join(SIGNALS[k][0] for k in cues if row[k]>.15)
        result.append(dict(title=title,hook=label,opening="none",takeaway="",caption=title,
                           reason=f"{reason} near {time:.2f}s. Check the lead-in and result.",
                           event=time,action_mode=True,segments=[dict(start=start,end=end)]))
    if not result and not allow_empty:
        raise ValueError("No clear changes in picture or sound. Try a speech-led project.")
    return result
