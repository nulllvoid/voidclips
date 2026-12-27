"""Sample a local source on its original clock. Keep descriptors, never full frames."""
from __future__ import annotations

import math
from pathlib import Path

import av
import numpy as np


SPLIT_VERSION = 1
_WIDTH, _HEIGHT = 160, 90
_X = (np.arange(_WIDTH)+.5)/_WIDTH


def _separator(image, lo, hi):
    """Find long, sharp colour changes, tolerating resampling at a panel edge."""
    # A two-pixel baseline survives antialiasing and includes chroma-only edges.
    delta = np.abs(image[:,lo-1:hi] - image[:,lo+1:hi+2]).max(axis=2)
    strong = delta >= 19
    supported = strong.mean(axis=0) >= .7
    if not supported.any():
        return None
    # A shoulder, a title bar or a chart may end abruptly partway down the image.
    for band in np.array_split(strong,3):
        supported &= band.mean(axis=0) >= .45
    scores = np.minimum(delta,60).mean(axis=0)
    candidates = np.flatnonzero(supported & (scores > np.median(scores)+11))
    if not len(candidates):
        return None
    # Center a narrow gutter rather than snapping to one of its edges.
    # Several equally strong, widely separated dividers suggest a multi-feed grid.
    peaks = candidates[scores[candidates] >= .8*scores[candidates].max()]
    if peaks[-1]-peaks[0] > 6:
        return None
    return min(hi, lo + (int(peaks[0])+int(peaks[-1])+1)//2)


def _split_column(im):
    """One normalized-thumbnail coordinate per sample. Zero means no evidence."""
    # Exclude station logos, letterboxing and full-width lower thirds.
    body = im[5:71:2]
    x = _separator(body, _WIDTH//4, 3*_WIDTH//4)
    if x is None:
        return 0
    # A crossing horizontal seam usually means a four-camera grid.
    if _separator(im[:,5:-5:2].transpose(1,0,2), 30, 60) is not None:
        return 0
    return x if _detailed_panels(body, x) else 0


def _detailed_panels(body, x):
    for panel in (body[:,:x-3],body[:,x+3:]):
        # Each side needs real interior detail. Flat fills and vertical bars
        # alone are not evidence of two independent feeds.
        if np.minimum(np.abs(np.diff(panel,axis=0)),60).mean() < .65:
            return False
    return True


def _stable_edge(columns):
    """Require the same seam in most samples, not a transient wipe."""
    votes = columns[columns>0]
    if len(votes) < 3 or len(votes) < .7*len(columns):
        return None
    seam = float(np.median(votes))
    if np.count_nonzero(np.abs(votes-seam)<=2) < .7*len(columns):
        return None
    return seam


def _stable_split(columns):
    seam = _stable_edge(columns)
    return None if seam is None else round(seam/_WIDTH,4)


def _title_card(im, y, dx):
    """Detect title-like strokes without reading the words."""
    white = (y[16:72,10:-10]>156) & (np.ptp(im[16:72,10:-10],axis=2)<65)
    strokes = np.count_nonzero(white[:,1:]!=white[:,:-1],axis=1)
    return (np.count_nonzero(strokes>=18)>=6 and
            np.count_nonzero((dx[16:72,10:-10]>80).sum(axis=1)>=10)>=8)


def _features(rgb):
    """Small colour signature, clarity, text-like strokes and visual weight by column."""
    im = rgb.astype(np.float32)
    small = im.reshape(18,5,32,5,3).mean(axis=(1,3))
    # A fast pan can change many pixels but often keeps a similar colour mix.
    codes = rgb[::2,::2].astype(np.int16)//64
    bins = codes[:,:,0]*16 + codes[:,:,1]*4 + codes[:,:,2]
    hist = np.bincount(bins.ravel(),minlength=64)/bins.size
    y = im @ np.array([.27,.6,.13],dtype=np.float32)
    dx = np.abs(np.diff(y,axis=1,prepend=y[:,:1]))
    dy = np.abs(np.diff(y,axis=0,prepend=y[:1]))
    edge = np.maximum(dx,dy)
    bright = np.mean((y>25)&(y<242))
    contrast = min(1.,float(y.std())/42)
    detail = min(1.,float(np.minimum(edge,70).mean())/13)
    visibility = contrast*(.35 + .65*min(1.,bright*2.4))
    # Repeated high-contrast strokes across several scanlines usually mean a
    # title, chart, game overlay, or fine detail that needs the entire width.
    text = np.count_nonzero((dx[3:-3,7:-7]>46).sum(axis=1)>=20)>=3
    # Avoid keyframes dominated by a high-contrast title card when there is a
    # clearer view in the same shot. This does not require reading the words.
    title = _title_card(im,y,dx)
    # A subject that differs from both sides of the same row is a better crop
    # candidate than a bright wall. Ignore the bottom strip with station logos.
    body = im[5:70]
    left = body[:,:9].mean(axis=1,keepdims=True)
    right = body[:,-9:].mean(axis=1,keepdims=True)
    contrast = np.minimum(np.abs(body-left).mean(axis=2),np.abs(body-right).mean(axis=2))
    weight = (np.maximum(0,contrast-14) + .7*np.minimum(edge[5:70],80)).mean(axis=0)
    weight[:3] = weight[-3:] = 0
    return small,hist,visibility,detail,text,weight,title,_split_column(im)


def _open_video(path):
    opts = {"protocol_whitelist":"file,pipe","enable_drefs":"0","use_absolute_path":"0"}
    return av.open(str(path.resolve()),format="mov",options=opts)


def _samples(path,start,end,progress):
    # Sources have already been normalized to a single local MP4. Use a
    # decoder thread cap and progressively sample longer conversations less.
    with _open_video(path) as media:
        if not media.streams.video:
            raise ValueError("The source has no video track.")
        stream = media.streams.video[0]
        stream.codec_context.thread_count = 4
        stream.codec_context.thread_type = "AUTO"
        duration = float(stream.duration*stream.time_base if stream.duration else
                         (media.duration or 0)/av.time_base)
        end = duration if end is None else float(end)
        if not 0 <= start < end <= duration+.1 or duration>7201:
            raise ValueError("Choose a valid source time range up to two hours.")
        end = min(end,duration)
        span = end-start
        if span <= 0:
            raise ValueError("The selection is outside the video.")
        fps = min(12., max(1.,9000/span))
        origin = float((stream.start_time or 0)*stream.time_base)
        if start:
            media.seek(int((start+origin)/stream.time_base),stream=stream)
        times, features = [], []
        due, step = start, .02
        for frame in media.decode(stream):
            if frame.time is None:
                continue
            t = float(frame.time-origin)
            if t >= end:
                break
            if t < due-.0001:
                continue
            rotation = frame.rotation % 360
            w,h = (_HEIGHT,_WIDTH) if rotation%180 else (_WIDTH,_HEIGHT)
            thumb = frame.reformat(width=w,height=h,format="rgb24",interpolation="BILINEAR")
            rgb = np.rot90(thumb.to_ndarray(),rotation//90)
            if not times:
                aspect = frame.width/frame.height
                if rotation%180:
                    aspect = 1/aspect
            times.append(t)
            features.append(_features(rgb))
            due = start + (math.floor((t-start+.0001)*fps)+1)/fps
            if progress and (t-start)/span >= step:
                progress(.93*(t-start)/span)
                step += .02
        if not times:
            raise ValueError("No video frames could be decoded for this selection.")
    return duration,end,aspect,np.array(times),tuple(map(np.stack,zip(*features)))


def _boundaries(times,tiles,hists):
    """Return sample indices of hard changes, with single flashes suppressed."""
    delta = np.abs(np.diff(tiles,axis=0)).mean(axis=(1,2,3))
    color = np.abs(np.diff(hists,axis=0)).sum(axis=1)*.5
    jump = .65*delta + 31*color
    if len(jump)>1:
        returns = np.abs(tiles[2:]-tiles[:-2]).mean(axis=(1,2,3))
        flash = returns < .4*np.minimum(delta[:-1],delta[1:])
        jump[np.r_[flash,False] | np.r_[False,flash]] = 0
    cuts = []
    for i in np.flatnonzero(jump>=15):
        local = jump[max(0,i-5):i+6]
        # Two interview angles can have identical palettes. A sharp isolated
        # spatial change still counts even when the colour histogram is steady.
        baseline = float(np.median(local))
        if jump[i] < 1.6*baseline+4 or (color[i]<.09 and jump[i]<3*baseline+6):
            continue
        if times[i+1]-times[0]<.19 or times[-1]-times[i+1]<.12:
            continue
        if not cuts or times[i+1]-times[cuts[-1]]>=.24:
            cuts.append(i+1)
        elif jump[i]>jump[cuts[-1]-1]:
            cuts[-1] = i+1
    return [0,*cuts,len(times)],delta


def _framing(aspect,weights,text,visibility,motion,duration,tiles):
    """One stable horizontal crop per shot. Ambiguous or moving scenes stay wide."""
    width = min(1.,(9/16)/aspect)
    if width>.94:
        return "center",.5,"portrait"
    if np.mean(text)>=.18:
        return "fit",None,"text"
    if visibility<.26 or duration<.5 or len(weights)<2:
        return "fit",None,"uncertain"
    mass = weights.sum(axis=1)
    centers = (weights@_X)/np.maximum(mass,.01)
    x = float(np.median(centers))
    travel = float(np.ptp(np.quantile(centers,[.1,.9])))
    if travel > .32*width or motion>.6:
        return "fit",None,"action"
    # In a mostly still interview, localized movement can distinguish the
    # person from furniture. Never follow it across a busy or split scene.
    required = .71
    if motion<.095 and len(tiles)>=5:
        activity = np.abs(np.diff(tiles[:,2:13],axis=0)).mean(axis=3)
        moving = np.maximum(0,activity-2).mean(axis=(0,1))
        if moving.sum()>2:
            moving /= moving.sum()
            axis = (np.arange(len(moving))+.5)/len(moving)
            anchor = float(moving@axis)
            if abs(anchor-x)<.42*width and moving[np.abs(axis-anchor)<width/2].sum()>.73:
                x = .25*x+.75*anchor
                required = .44
    x = min(1-width/2,max(width/2,x))
    if abs(x-.5)<.025:
        x = .5
    retention = weights[:,np.abs(_X-x)<=width/2].sum(axis=1)/np.maximum(mass,.01)
    if np.quantile(retention,.2)<required:
        return "fit",None,"wide"
    return ("left" if x<.4 else "right" if x>.6 else "center"), round(x,3), "subject"


def analyze(path: Path, *, start=0., end=None, progress=None, action_mode=False) -> dict:
    """Return a JSON-safe shot list. Times remain absolute even for partial scans."""
    start = float(start)
    path = Path(path)
    if str(path).startswith(("//","\\\\")) or not path.is_file():
        raise ValueError("Choose a local video for visual analysis.")
    if progress:
        progress(0.)
    try:
        duration,end,aspect,times,features = _samples(path,start,end,progress)
    except (OSError,av.error.FFmpegError) as exc:
        raise ValueError("Unable to decode this source video.") from exc
    tiles,hists,visible,detail,text,weights,titles,dividers = features
    edges,delta = _boundaries(times,tiles,hists)
    # Include partial lettering during a title's entrance or exit. Do this in
    # seconds rather than samples so long sources use the same timing.
    cards = times[titles]
    titles |= text & (np.searchsorted(cards,times+.5)>np.searchsorted(cards,times-.5))
    shots = []
    for i,j in zip(edges,edges[1:]):
        a = float(times[i]) if i else start
        b = float(times[j]) if j<len(times) else end
        # Movement across an edit is not movement within a shot.
        movement = np.minimum(1.,delta[i:j-1]/24)
        motion = float(movement.mean()) if len(movement) else 0.
        clarity = visible[i:j]
        quality = clarity*(.64+.36*detail[i:j])*np.where(titles[i:j],.3,1.)
        margin = np.minimum(times[i:j]-a,b-times[i:j])
        key = i + int(np.argmax(quality+.12*np.clip(margin/.3,0,1)-.25*(margin<.07)))
        visibility = float(clarity.mean())
        framing,focus,reason = _framing(aspect,weights[i:j],text[i:j],visibility,motion,b-a,tiles[i:j])
        score = round(100*float(quality[key-i])*(.7+.3*motion))
        shots.append(dict(start=round(a,3),end=round(b,3),keyframe=round(float(times[key]),3),
                          score=score,motion=round(motion,2),visibility=round(visibility,2),
                          framing=framing,focus=focus,reason=reason))
        if aspect >= 1.25 and b-a >= .45 and titles[i:j].mean() < .5:
            split = _stable_split(dividers[i:j])
            if split is not None:
                shots[-1]["split"] = split
    if progress:
        progress(1.)
    result = dict(duration=round(duration,3),start=round(start,3),end=round(end,3),shots=shots,split_version=SPLIT_VERSION)
    if action_mode:
        from . import action
        result["events"] = action.events(times, tiles, visible, action.levels(path,duration))
    return result


def merged_windows(segments):
    """Source ranges in decoding order, merging overlaps and adjacent edits."""
    windows = []
    for cut in sorted(segments, key=lambda c: c["start"]):
        a,b = cut["start"],cut["end"]
        if windows and a <= windows[-1][1]:
            windows[-1] = (windows[-1][0], max(windows[-1][1],b))
        else:
            windows.append((a,b))
    return windows


def selected(path, segments):
    """Revisit selected footage for sparse overviews and older projects."""
    return dict(shots=[s for a,b in merged_windows(segments) for s in analyze(path,start=a,end=b)["shots"]])


def _seam_evidence(frame):
    """Measure every plausible divider before thumbnail scaling blurs thin borders."""
    rotation = frame.rotation % 360
    rgb = np.rot90(frame.to_ndarray(format="rgb24"),rotation//90)
    h,w = rgb.shape[:2]
    lo,hi = math.ceil(w/4), 3*w//4
    # Ignore the station logo and lower third. A fixed column must separate the
    # panels down most rows, not just along a sign behind the speakers.
    body = rgb[int(.06*h):int(.78*h):3,lo-1:hi+2].astype(np.int16)
    edges = np.abs(body[:,2:]-body[:,:-2]).max(axis=2)
    support = (edges>=20).mean(axis=0)
    size = (_HEIGHT,_WIDTH) if rotation%180 else (_WIDTH,_HEIGHT)
    tile = frame.reformat(width=size[0],height=size[1],format="rgb24",interpolation="BILINEAR")
    thumbnail = np.rot90(tile.to_ndarray(),rotation//90)
    return w,support,thumbnail


def _native_split(samples):
    """Require a single persistent edge with usable content on both sides."""
    if len(samples)<3 or len({w for w,_,_ in samples})!=1:
        return None
    width = samples[0][0]
    votes = np.stack([support for _,support,_ in samples])
    mean = votes.mean(axis=0)
    # Reject scenery that is interrupted by a person, and short-lived wipes.
    strong = (mean>=.82) & ((votes>=.75).mean(axis=0)>=.8)
    peaks = np.flatnonzero(strong & (mean>=.95*mean.max()))
    if not len(peaks) or peaks[-1]-peaks[0]>.03*width:
        return None
    # Center narrow gutters. A second independent divider is ambiguous.
    edge = math.ceil(width/4) + (int(peaks[0])+int(peaks[-1])+1)//2
    split = edge/width
    x = round(split*_WIDTH)
    valid = 0
    horizontal = []
    for _,_,thumbnail in samples:
        im = thumbnail.astype(np.float32)
        # A three-way call has a T-shaped join that only spans one pane.
        # Check each side separately and require the same row over time.
        horizontal.append([_separator(side.transpose(1,0,2),30,60) or 0
                           for side in (im[:,3:x-2],im[:,x+2:-3])])
        if _separator(im[:,5:-5:2].transpose(1,0,2),30,60) is not None:
            continue
        y = im @ np.array([.27,.6,.13],dtype=np.float32)
        dx = np.abs(np.diff(y,axis=1,prepend=y[:,:1]))
        if _detailed_panels(im[5:71:2],x) and not _title_card(im,y,dx):
            valid+=1
    if any(_stable_edge(rows) is not None for rows in np.array(horizontal).T):
        return None
    return round(split,4) if valid>=.6*len(samples) else None


def _inspect_window(path, shots):
    """Decode once per merged selection, keeping at most 12 small observations per shot."""
    with _open_video(path) as media:
        stream = media.streams.video[0]
        stream.codec_context.thread_count = 4
        stream.codec_context.thread_type = "AUTO"
        origin = float((stream.start_time or 0)*stream.time_base)
        if shots[0]["start"]:
            media.seek(int((shots[0]["start"]+origin)/stream.time_base),stream=stream)
        frames = media.decode(stream)
        for shot in shots:
            a,b = shot["start"],shot["end"]
            if b-a<.45 or shot["reason"]=="portrait":
                continue
            samples = []
            step = (b-a)/12
            due = a+step/2
            for frame in frames:
                if frame.time is None or frame.time-origin<due-.0001:
                    continue
                if frame.time-origin>=b:
                    break
                aspect = frame.width/frame.height
                if frame.rotation%180:
                    aspect = 1/aspect
                if aspect<1.25:
                    break
                samples.append(_seam_evidence(frame))
                if len(samples)==12:
                    break
                due+=step
            split = _native_split(samples)
            if split is not None:
                shot.update(split=split,split_reason="confirmed")
            elif shot.pop("split",None) is not None:
                shot.update(framing="fit",focus=None,split_reason="uncertain")


def refined(path, segments):
    """Recheck dividers on the selected source clock, never on the full overview."""
    result = []
    for a,b in merged_windows(segments):
        timeline = analyze(path,start=a,end=b)["shots"]
        if timeline and b-a<=60:
            try:
                _inspect_window(Path(path),timeline)
            except (OSError,av.error.FFmpegError) as exc:
                raise ValueError("Unable to verify split screens in this selection.") from exc
        result.extend(timeline)
    return dict(shots=result)


def best_frames(timeline, limit=8):
    """Pick clear, spaced-out visual candidates in presentation order."""
    if limit<=0:
        return []
    ranked = sorted(timeline["shots"],key=lambda s:-s["score"])
    start,end = timeline.get("start",0),timeline.get("end",timeline["duration"])
    gap = min(2.,(end-start)/(3*limit))
    # Reserve half the review frames for coverage. A fast finale should not
    # crowd out every scene establishing why the action matters.
    boundaries = np.linspace(start,end,min(len(ranked),limit//2)+1)
    overview = []
    for a,b in zip(boundaries,boundaries[1:]):
        best = next((s for s in ranked if a<=s["keyframe"]<b),None)
        if best:
            overview.append(best)
    picked = []
    for shot in overview+ranked:
        t = shot["keyframe"]
        if shot["score"]>=15 and all(abs(t-other)>=gap for other in picked):
            picked.append(t)
        if len(picked)>=limit:
            break
    return sorted(picked)


def schedule(timeline,segments):
    """Intersect source shots with the requested edits without moving edit boundaries."""
    result = []
    for seg in segments:
        a,b = float(seg["start"]),float(seg["end"])
        mode = seg.get("framing") or "auto"
        if mode!="auto":
            fixed = {"left":.255,"center":.5,"right":.745}
            result.append(dict(start=a,end=b,framing=mode if mode in fixed else "fit",
                               focus=fixed.get(mode)))
            continue
        first = len(result)
        cursor = a
        for shot in timeline["shots"]:
            lo,hi = max(a,shot["start"]),min(b,shot["end"])
            if hi>lo:
                if lo>cursor:
                    result.append(dict(start=cursor,end=lo,framing="fit",focus=None))
                result.append(dict(start=lo,end=hi,framing=shot["framing"],focus=shot["focus"]))
                if "split" in shot:
                    result[-1]["split"] = shot["split"]
                if "split_reason" in shot:
                    result[-1]["split_reason"] = shot["split_reason"]
                if "camera" in shot:
                    result[-1]["camera"] = shot["camera"]
                    if shot.get("wide_zoom"):
                        result[-1]["wide_zoom"] = True
                cursor = hi
        if cursor<b:
            result.append(dict(start=cursor,end=b,framing="fit",focus=None))
        # Sampled transitions can land a fraction of a frame after a manual
        # boundary. Do not flash a different crop or offer an uneditable sliver.
        if len(result)>first+1 and result[first]["end"]-a<1/24:
            result.pop(first)
            result[first]["start"]=a
        if len(result)>first+1 and b-result[-1]["start"]<1/24:
            result.pop()
            result[-1]["end"]=b
    return result
