"""Portrait edit compositor. All assets, including source audio, stay on disk locally."""
from __future__ import annotations

import math
import os
import re
import subprocess
import tempfile
from bisect import bisect_right
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import av
import numpy as np
from PIL import Image, ImageColor, ImageDraw, ImageFilter, ImageFont

from . import captions, vertical, visuals, camera as speaker_camera
from .review import Review
from . import indic
from .source import command, media_environment

TOOLS = Path(__file__).resolve().parents[1] / ".tools"
FFMPEG = str(TOOLS / "ffmpeg.exe") if (TOOLS / "ffmpeg.exe").is_file() else "ffmpeg"
FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0)
W, H, FPS, SR = 1080, 1920, 24, 48000
CX = 506  # stay clear of the row of buttons on the right
INK, WHITE = "#0C1014", "#FAFAF6"
FONTS = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"


@lru_cache(maxsize=160)
def _font(name, size):
    for face in (FONTS / (name + ".ttf"), FONTS / "arialbd.ttf", "DejaVuSans-Bold.ttf"):
        try:
            return ImageFont.truetype(face, size)
        except OSError:
            pass
    raise RuntimeError("Install Arial Bold or DejaVu Sans Bold to render captions.")


def _clean(text):
    return " ".join(str(text or "").split())


def _ease(x):
    return 1 - (1 - max(0, min(x, 1))) ** 3


def _accent(hexcode):
    if not re.fullmatch(r"#[\da-fA-F]{6}", str(hexcode)):
        return "#C4FD4E"
    rgb = ImageColor.getrgb(hexcode)
    # Keep accent text legible against the dark lower third.
    if np.dot(rgb, [.21, .72, .07]) < 135:
        return tuple(round(105 + c * .59) for c in rgb)
    return hexcode


def _wrap(text, face, size, width, maxlines):
    """Balance display lines, including the final phrase, at the largest fitting size."""
    words = text.split()
    for n in range(size, 17, -3):
        font = _font(face, n)
        widths = [font.getlength(w) for w in words]
        if max(widths, default=0) > width:
            continue
        space = font.getlength(" ")
        # Dynamic programming avoids a one-word orphan at the end of a headline.
        cost = [(0, [])]
        for j in range(1, len(words) + 1):
            line_width = -space
            best = (math.inf, [])
            for i in range(j - 1, -1, -1):
                line_width += widths[i] + space
                if line_width > width:
                    break
                penalty = cost[i][0] + (width - line_width)**2 + width**2
                if penalty < best[0]:
                    best = penalty, cost[i][1] + [" ".join(words[i:j])]
            cost.append(best)
        if cost[-1][1] and len(cost[-1][1]) <= maxlines:
            return n, cost[-1][1]
    raise ValueError("This line is too long for a portrait frame. Shorten the text or split long words.")


@dataclass
class Cut:
    start: float
    end: float
    first: int
    stop: int
    framing: str = ""
    split_fraction: float | None = None


def _timeline(segments, duration):
    cuts, seconds = [], 0.0
    for item in segments:
        a, b = float(item["start"]), float(item["end"])
        if not 0 <= a < b <= duration + .12 or b-a < .2-1e-8:
            raise ValueError(f"Invalid source selection {a:g}–{b:g} s, video is {duration:.2f} s.")
        first = round(seconds * FPS)
        seconds += b-a
        cuts.append(Cut(a, b, first, round(seconds * FPS), item.get("framing",""),
                        item.get("split_fraction")))
    if not cuts or len(cuts) > 60 or seconds > 54.001:
        raise ValueError("Select 1–60 cuts totalling up to 54 seconds.")
    return cuts


def _caption_tokens(words):
    """Count visible words even when a transcript entry contains a whole phrase."""
    for w in words:
        a, b = float(w["start"]), float(w["end"])
        parts = _clean(w["text"]).split()
        for i, token in enumerate(parts):
            # A leading ASR ellipsis introduces a new timed word. Treating
            # it as a decimal suffix shows a reveal with the preceding word.
            token = re.sub(r"^(?:\.{2,}|…)(?=\w)", "", token)
            start = a if not i else a + (b-a)*i/len(parts)
            end = b if i+1 == len(parts) else a + (b-a)*(i+1)/len(parts)
            yield start, end, token, not i and w.get("phrase_start")


def _phrases(cuts, words, max_words=6):
    """Group only the selected words, preserving order even after rearranging cuts."""
    if type(max_words) is not int or max_words not in (3, 4, 6):
        raise ValueError("Choose 3, 4 or 6 words per subtitle.")
    result = []
    tokens = list(_caption_tokens(words))
    cap_font = _font("seguibl", 72)
    clock = 0.
    for cut in cuts:
        group = []
        for a, b, token, phrase_start in tokens:
            if not cut.start <= (a+b)/2 < cut.end:
                continue
            t = max(0, a-cut.start) + clock
            stop = min(cut.stop/FPS, max(t+.04, b-cut.start + clock))
            if group and phrase_start:
                result.append(group)
                group = []
            if group and re.match(r"^([.,%?!:;]|-\w|['’]\w)", token):
                old = group.pop()
                group.append((old[0], stop, old[2] + token))
                continue
            if group and (t-group[-1][1] > .4 or t-group[0][0] > 2.0 or
                          len(group) >= max_words or group[-1][2].endswith((".", "!", "?", ";", ":", "।", "॥")) or
                          cap_font.getlength(" ".join(x[2] for x in group) + " " + token) > 1380):
                # Don't split a number from its unit or strand a short function word.
                tail = group[-1][2].lower()
                carry = len(group) > 1 and t-group[-1][1] < .32 and (
                    tail in {"a","an","and","the","of","to","this","your","in","at","from","for"} or
                    re.fullmatch(r"[+-]?[0-9]+(?:[.,][0-9]+)?", tail))
                next_group = [group.pop()] if carry else []
                result.append(group)
                group = next_group
            group.append((t, stop, token))
        if group:
            result.append(group)
        clock += cut.end-cut.start
    return result


def _subtitle(group, idx, accent, layout="standard", reveal=False):
    text = " ".join(x[2] for x in group)
    if indic.DEVANAGARI.search(text):
        return indic.subtitle(group,idx,accent,layout,reveal)
    if layout == "speaker":
        text = text.upper()
    face, size = ("impact",88) if layout=="speaker" else ("seguibl",76)
    n, lines = _wrap(text,face,size,806 if layout=="podcast" else 826,2)
    font = _font(face, n)
    height = n+24
    layer = Image.new("RGBA", (900, len(lines)*height + 14))
    draw = ImageDraw.Draw(layer)
    token = 0
    for j, line in enumerate(lines):
        left = (900-font.getlength(line))/2
        for word in line.split():
            # Keep the layout stable, but never show the payoff in advance.
            if reveal and token > idx:
                return layer
            y = height*(j+.5)+6
            chip = layout == "podcast" and token == idx
            if chip:
                draw.rounded_rectangle((left-9,y-.56*n,left+font.getlength(word)+9,y+.60*n),
                                       radius=9,fill="#D61633")
            draw.text((left, y), word, anchor="lm", font=font,
                      fill=accent if token == idx and not chip else WHITE,
                      stroke_width=0 if chip else 5, stroke_fill=INK)
            left += font.getlength(word+" ")
            token += 1
    return layer


def _mix(source, cuts, nframes):
    """Join cuts on the sample clock. Never round a gap into a continuous line."""
    samples = np.zeros((nframes * (SR//FPS), 2), dtype=np.float32)
    # A change of framing alone must not interrupt a continuous line of dialogue.
    spans = []
    for item in cuts:
        if spans and abs(spans[-1].end - item.start) < .0001:
            spans[-1].end, spans[-1].stop = item.end, item.stop
        else:
            spans.append(Cut(item.start,item.end,item.first,item.stop))
    cursor, elapsed = 0, 0.
    for cut in spans:
        seek = ["-ss", str(cut.start)] if cut.start else []
        p = command([FFMPEG, "-v", "error", "-nostdin", *seek,
                     "-protocol_whitelist", "file,pipe", "-i", str(source),
                     "-t", str(cut.end-cut.start), "-map", "0:a:0",
                     "-ac", "2", "-ar", str(SR), "-f", "f32le", "-"], timeout=90)
        if p.returncode:
            raise ValueError("The selected video needs a playable audio track. " +
                             p.stderr.decode(errors="replace")[-300:])
        frames = np.frombuffer(p.stdout, "<f4").reshape(-1, 2)
        elapsed += cut.end-cut.start
        stop = min(round(elapsed*SR), cuts[-1].stop*(SR//FPS))
        window = samples[cursor:stop]
        cursor = stop
        if len(frames) < len(window) - SR//5 or not len(frames):
            raise ValueError("The selected section extends beyond the audio track.")
        n = min(len(window), len(frames))
        window[:n] = frames[:n]
        for part, fade in ((window[:n], .008), (window[:n][::-1], .055 if cut is spans[-1] else .012)):
            length = min(n//2, int(fade*SR))
            part[:length] *= np.linspace(0, 1, length)[:, None]
    peak = np.max(np.abs(samples))
    if not np.isfinite(peak) or peak < 1e-4:
        raise ValueError("No audible sound in these selections. Check the source audio.")
    return samples


_PCM = ["-f", "f32le", "-ar", str(SR), "-ac", "2", "-i", "-"]


def _meter(args, **kwargs):
    """Integrated LUFS and linked stereo true peaks in 100 ms EBU R128 blocks."""
    p = command([FFMPEG, "-hide_banner", "-nostats", *args, "-vn",
                 "-af", "ebur128=peak=true", "-f", "null", "-"], timeout=60, **kwargs)
    log = p.stderr.decode(errors="replace")
    summary = log.rsplit("Summary:", 1)[-1]
    level = re.search(r"I:\s+([-\d.]+) LUFS", summary)
    peak = re.search(r"Peak:\s+(\S+) dBFS", summary)
    blocks = [max(float(l), float(r)) for l,r in re.findall(r"FTPK:\s+(\S+)\s+(\S+) dBFS",log)]
    if p.returncode or not level or not peak or not blocks:
        raise ValueError("Unable to measure the audio. Check the FFmpeg installation.")
    return float(level[1]), float(peak[1]), np.array(blocks)


def _level(samples):
    # Analyze speech once, excluding the silent end slate. A constant gain keeps
    # room tone, pauses and dynamics intact unless a transient needs headroom.
    block = SR//10
    count = max(4, math.ceil(len(samples)/block))
    padded = np.pad(samples, ((0,count*block-len(samples)),(0,0)))
    loudness, _, peaks = _meter(_PCM, input=padded.tobytes())
    if len(peaks) != count:
        raise ValueError("Unexpected number of loudness measurements.")
    # Set both edges of each block below its true-peak ceiling. Interpolation
    # anticipates peaks without changing pitch, delaying audio or hard clipping.
    gains = 10**(np.minimum(min(12., -16.-loudness), -2.-peaks)/20)
    if gains.min() == gains.max():
        samples *= gains[0]
    else:
        edges = np.minimum(np.r_[gains[0],gains], np.r_[gains,gains[-1]])
        samples *= np.interp(np.arange(len(samples)),np.arange(count+1)*block,edges)[:,None]


def _audio(source, cuts, nframes, sound):
    """Encode once from float PCM, then verify decoded AAC before muxing."""
    samples = _mix(source, cuts, nframes)
    _level(samples[:cuts[-1].stop*(SR//FPS)])
    for _ in range(2):
        result = command([FFMPEG, "-v", "error", "-y", *_PCM, "-c:a", "aac",
                          "-b:a", "128k", sound], input=samples.tobytes(), timeout=90)
        if result.returncode:
            raise ValueError("Unable to encode Reel audio.")
        _, peak, _ = _meter(["-i", sound])
        if peak <= -1.0:
            return samples
        # AAC can overshoot even when PCM is safe. Retry only from the untouched
        # floating-point mix, never by transcoding the first lossy encode.
        samples *= 10**((-2.-peak)/20)
    raise ValueError("The audio still exceeds the safe peak level after encoding.")


class Camera:
    """Use a stable crop unless an automatic shot has a verified camera path."""
    def __init__(self, mode):
        self.mode, self.last, self.choice = mode, None, .5

    def focus(self, im):
        if self.mode != "auto":
            return {"left": .255, "right": .745, "fit": None}.get(self.mode, .5)
        if im.width / im.height < .77:
            return .5
        tiny = np.asarray(im.resize((112, 64), Image.Resampling.BILINEAR), dtype=np.int16)
        last, self.last = self.last, tiny
        if last is not None and np.mean(np.abs(tiny-last)) < 37:
            return self.choice
        r, g, b = tiny.transpose(2, 0, 1)
        gray = (r*3 + g*6 + b) // 10
        edge = np.abs(np.diff(gray, axis=1, prepend=gray[:, :1]))
        flat = np.mean((edge < 4) & ((gray > 200) | (gray < 40)))
        if flat > .47 or (np.mean(edge > 35) > .24 and np.mean(abs(r-b)) < 10):
            self.choice = None
        else:
            # Prefer the top-middle of a shot and people over background detail.
            warm = ((r > 65) & (r > g+8) & (r > b+11) & (abs(g-b) < 48))
            score = (np.minimum(edge, 55) + 28*warm)[7:43].mean(axis=0)
            score = np.convolve(score, np.ones(24)/24, mode="same")
            score *= 1 - .62*((np.arange(112)-56)/56)**2
            peak = score.argmax()/112
            self.choice = .5 if .32 < peak < .68 else .5 + (peak-.5)*.83
        return self.choice

    def project(self, im, shot=None, cinema=False, source_time=0.):
        path = shot.get("camera") if self.mode=="auto" and not cinema and shot else None
        if path and not shot.get("wide_zoom"):
            return speaker_camera.crop(im,path,source_time,(W,H)), False
        if self.mode=="panel":
            # Keep all four reactions when a widescreen call switches to a 2×2 grid.
            bg = im.resize((54,96)).filter(ImageFilter.GaussianBlur(6))
            bg = bg.point(lambda x: x*.34).resize((W,H), Image.Resampling.BILINEAR)
            sw,sh = im.width/2, im.height/2
            tile_w,tile_h = W//2,570
            crop_w = min(sw,sh*tile_w/tile_h)
            crop_h = crop_w*tile_h/tile_w
            for i in range(4):
                x = (i%2)*sw + (sw-crop_w)/2
                y = (i//2)*sh + (sh-crop_h)/2
                tile = im.resize((tile_w,tile_h),Image.Resampling.LANCZOS,
                                 box=(x,y,x+crop_w,y+crop_h))
                bg.paste(tile,((i%2)*tile_w,210+(i//2)*tile_h))
            return bg,False
        focus = shot["focus"] if shot and self.mode=="auto" else self.focus(im)
        inset = cinema and self.mode=="auto" and im.width/im.height>1.
        if inset or (focus is None and im.width/im.height > .66):
            bg = im.resize((54, 96), Image.Resampling.BILINEAR).filter(ImageFilter.GaussianBlur(7))
            bg = bg.point(lambda x: x*.36).resize((W,H), Image.Resampling.BILINEAR)
            # Keep two subjects or fast action in view. A tight shot can
            # use more of the portrait without pushing a face under text.
            size = (W,round(im.height*W/im.width))
            if path:
                pane = speaker_camera.crop(im,path,source_time,size)
            else:
                pane = visuals._resize(im,W,938,focus) if inset else im.resize(size,Image.Resampling.LANCZOS)
            bg.paste(pane, ((W-pane.width)//2, int((H-pane.height)*.45)))
            return bg, True
        w = min(im.width, im.height*W/H)
        h = w*H/W
        x = min(im.width-w, max(0, (focus or .5)*im.width - w/2))
        y = (im.height-h)/2
        return im.resize((W,H), Image.Resampling.BILINEAR, box=(x,y,x+w,y+h)), False


def _frames(container, stream, cuts, mode, native=False, schedule=(), cinema=False, hold_at=None,
            vertical_frames=()):
    offset = (stream.start_time or 0)*float(stream.time_base)
    for cut in cuts:
        camera = Camera(cut.framing or mode)
        container.seek(int((offset+cut.start)/stream.time_base), stream=stream)
        decoded = container.decode(stream)
        frame = None
        for n in range(cut.first, cut.stop):
            target = offset+cut.start+(n-cut.first)/FPS
            if hold_at is not None and cut is cuts[-1]:
                target=min(target,offset+hold_at)
            while frame is None or frame.time is None or frame.time < target-.020:
                new = next(decoded, None)
                if new is None:
                    if frame is None or frame.time is None or target-frame.time > .5:
                        raise ValueError("Video ended before the selected cut.")
                    break
                frame = new
            picture = frame.to_image()
            # Preserve the original H.264 stream on import. PyAV exposes phone
            # display-matrix orientation separately from its unrotated pixels.
            rotation = frame.rotation % 360
            if rotation:
                picture = picture.rotate(rotation, expand=True)
            # Custom layouts crop against their actual picture window.
            if native or n in vertical_frames:
                yield picture,False
            else:
                t = target-offset
                yield camera.project(picture,visuals.auto_shot(schedule,t),cinema,t)


def _heading(text, accent, end=False):
    """Precompose type once. Transparent edges permit motion over the footage."""
    face = "seguibl" if end else "impact"
    size, lines = _wrap(text if end else text.upper(), face, 102 if end else 156, 825, 6 if end else 3)
    font = _font(face, size)
    band = round(size*1.22)
    layer = Image.new("RGBA", (938, len(lines)*band + 24))
    draw = ImageDraw.Draw(layer)
    for j, line in enumerate(lines):
        l,t,r,b = font.getbbox(line)
        last = j == len(lines)-1
        y = round(band*(j+.5))+12
        if last and not end:
            w = round((r-l)/2)+24
            draw.rounded_rectangle((469-w,y-band//2+4,469+w,y+band//2-4), 5, accent)
        color = (accent if end else INK) if last else WHITE
        draw.text((469-(r+l)/2, y-(t+b)/2), line, font=font, fill=color,
                  stroke_width=0 if last else 3, stroke_fill=INK)
    return layer


def _ticket(text):
    """A short, sentence-case question on a perforated train ticket."""
    size, lines = _wrap(text, "seguibl", 69, 647, 2)
    font = _font("seguibl", size)
    band = round(size*1.18)
    height = max(182, len(lines)*band+45)
    face = Image.new("RGBA",(872,height))
    ink, paper, orange = "#192231", "#FFF6DF", "#EF6035"
    pen = ImageDraw.Draw(face)
    pen.rounded_rectangle((0,0,871,height-1), radius=24, fill=paper)
    pen.rounded_rectangle((0,0,140,height-1), radius=24, fill=orange)
    pen.rectangle((90,0,143,height-1), fill=orange)
    for y in range(21,height-15,15):
        pen.line((144,y,144,y+7),fill="#A64A2A",width=3)
    for y in (0,height):
        pen.ellipse((130,y-14,158,y+14), fill=(0,0,0,0))
    # Draw the rail symbol at export resolution to avoid platform emoji fonts.
    cy=height//2
    pen.rounded_rectangle((36,cy-47,108,cy+28),14,fill=ink)
    pen.rounded_rectangle((46,cy-31,98,cy-3),5,fill=paper)
    pen.line((72,cy-31,72,cy-3),fill=ink,width=5)
    for x in (53,91):
        pen.ellipse((x-5,cy+7,x+5,cy+17),fill=paper)
    for x,dx in ((55,-16),(89,16)):
        pen.line((x,cy+26,x+dx,cy+47),fill=ink,width=7)
    pen.line((47,cy+38,96,cy+38),fill=ink,width=6)
    for j,line in enumerate(lines):
        l,t,r,b=font.getbbox(line)
        y=height/2 + (j-(len(lines)-1)/2)*band
        pen.text((508-(l+r)/2,y-(t+b)/2),line,font=font,fill=ink)
    face=face.rotate(1.7,Image.Resampling.BICUBIC,expand=True)
    shadow=Image.new("RGBA",(face.width+50,face.height+54))
    alpha=Image.new("L",shadow.size)
    alpha.paste(face.getchannel("A"),(25,30))
    shadow.putalpha(alpha.filter(ImageFilter.GaussianBlur(11)).point(lambda p:p*.48))
    shadow.alpha_composite(face,(25,21))
    return shadow


def _cinema_heading(text,accent):
    """Use the width above a landscape action scene without obscuring the shot."""
    size, lines = _wrap(text.upper(),"impact",108,864,2)
    font = _font("impact",size)
    layer = Image.new("RGBA",(938,len(lines)*int(size*1.12)+10))
    draw = ImageDraw.Draw(layer)
    for i,line in enumerate(lines):
        y=(i+.5)*int(size*1.12)+4
        a,b,c,d=font.getbbox(line)
        draw.text((469-(a+c)/2,y-(b+d)/2),line,font=font,stroke_width=3,stroke_fill=INK,
                  fill=accent if i==len(lines)-1 else WHITE)
    return layer


def _mask():
    im = Image.new("L", (1, H))
    im.putdata([round(136*max(0, 1-y/395) + 174*max(0, min(1, (y-970)/340)))
                for y in range(H)])
    return im.resize((W,H))


class Compositor:
    def __init__(self, plan, cuts, words, nframes):
        self.layout = plan.get("layout","standard")
        self.art = (None if self.layout=="standard" else
                    visuals.Layout(self.layout,plan.get("framing","auto"),cuts,plan.get("_shots",())))
        self.views, self.stacked_shots = vertical.frames(
            cuts, plan.get("_shots",()), plan.get("framing","auto"), FPS, plan.get("_hold_at"))
        self.reveal = plan.get("_reveal",False)
        self.cinema = self.reveal and plan.get("style_kind")=="highlights"
        self.shown = {}
        self.follow_speaker = plan.get("follow_speaker", False)
        self.layouts = set()
        self.cuts, self.schedule = cuts, plan.get("_shots", ())
        self.default = plan.get("framing", "auto")
        hook = _clean(plan.get("hook") or plan.get("title"))
        duration = plan.get("hook_seconds", min(5.1, max(2.45, .31*len(hook.split()))))
        if type(duration) not in (int, float) or not 1.2 <= duration <= 5.1:
            raise ValueError("Choose an opening duration between 1.2 and 5.1 seconds.")
        self.open_time = min(duration, cuts[-1].stop/FPS*.55)
        self.caption_band = plan.get("caption_band", "auto")
        if self.caption_band not in ("middle", "lower", "auto"):
            raise ValueError("Choose middle, lower or auto for the subtitle position.")
        limit = 3 if self.layout=="speaker" else 4 if self.art else 6
        self.review = Review(cuts, FPS, plan)
        prepared = self.review.separate(captions.prepare_words(words, plan))
        self.groups = _phrases(cuts, prepared, plan.get("caption_words",limit))
        self.accent = self.art.accent if self.art else _accent(plan.get("accent"))
        self.mask = _mask()
        self.ink = Image.new("RGB", (W,H), INK)
        self.source_credit = _clean(plan.get("credit"))[:80]
        self.credit = "" if self.art else self.source_credit
        self.style = plan.get("opening","classic")
        self.fixed = self.layout=="speaker" and self.style=="classic"
        if self.style=="none":
            self.head = None
        elif self.style=="ticket":
            self.head = _ticket(hook)
        elif self.art:
            self.head = self.art.headline(hook,_wrap,_font)
        else:
            self.head = _heading(hook,self.accent)
        self.banner = _cinema_heading(hook,self.accent) if self.cinema and self.style=="classic" and not self.art else None
        self.end = _heading(_clean(plan["takeaway"]), self.accent, True) if _clean(plan["takeaway"]) else None
        self.guard = captions.CaptionGuard(cuts, plan, FPS)
        self.panels = [(c.first,c.stop) for c in cuts if c.framing=="panel"]
        self.starts = [g[0][0] for g in self.groups]
        self.cut_starts = [c.first/FPS for c in cuts]
        self.active, self.layer = None, None
        self.stop, self.nframes = cuts[-1].stop, nframes

    def header(self, im, progress, full_frame=False):
        credit = self.source_credit if full_frame else self.credit
        if not credit:
            return
        draw = ImageDraw.Draw(im)
        draw.rectangle((86,158,926,163), fill="#6D7472")
        draw.rectangle((86,158,88+int(838*progress),163), fill=self.accent)
        font = _font("seguisb", 34)
        line = credit
        while font.getlength(line) > 785:
            line = line[:-2]+"…"
        draw.text((86,180), line, fill=WHITE, font=font, stroke_fill=INK, stroke_width=2)

    def opening(self, im, t, wide, embedded=False, top=None):
        if self.style=="none":
            return im
        fade = 1 if self.fixed else 1-_ease((t-self.open_time+.26)/.26)
        layer = self.head
        if self.style=="ticket":
            # Do not dim the speaker or cover the eyes with the opening question.
            im = im.copy()
            y = (235 if self.credit else 182) - round(21*(1-_ease(t/.23))+12*(1-fade))
        elif self.art:
            im = im.copy()
            edge = self.art.top if self.fixed or top is None else top
            y = edge-layer.height if self.layout=="reaction" else round((146+edge-layer.height)/2)
            if fade < 1:
                layer = layer.copy()
                layer.putalpha(layer.getchannel("A").point(lambda x: x*fade))
            im.paste(layer, (0,y), layer)
            return im
        else:
            # Keep source subtitles visible and place the question above faces.
            im = im.copy() if embedded else Image.blend(im, self.ink, .30*fade)
            wide = wide or embedded
            if wide and self.banner:
                layer = self.banner
                y = 418-layer.height + round(18*(1-_ease(t/.36)))
            else:
                if wide and self.head.height > 320:
                    layer = self.head.resize((round(self.head.width*320/self.head.height),320), Image.Resampling.LANCZOS)
                y = (264 if wide else 1170-layer.height) + round(42*(1-_ease(t/.36)))
        if fade < 1:
            layer = layer.copy()
            layer.putalpha(layer.getchannel("A").point(lambda x: x*fade))
        im.paste(layer, (CX-layer.width//2,y), layer)
        return im

    def _vertical_title(self, im, t, stacked):
        # Leave the presenter and the captions at the seam clear. Even a
        # fixed headline expires here so the rest of the graphic is readable.
        if self.head is None or t >= self.open_time:
            return
        layer = self.head
        at_seam = stacked and self.caption_band != "lower"
        limit = 332 if at_seam else 252
        if layer.height > limit:
            layer = layer.resize((round(layer.width*limit/layer.height),limit), Image.Resampling.LANCZOS)
        if t > self.open_time-.2:
            alpha = (self.open_time-t)/.2
            layer = layer.copy()
            layer.putalpha(layer.getchannel("A").point(lambda x: x*alpha))
        center = 1320 if at_seam else 1080
        y = center-layer.height//2
        shade = Image.new("RGB",(W,layer.height+32),INK)
        im.paste(shade,(0,y-16),Image.new("L",shade.size,round(170*min(1,(self.open_time-t)/.2))))
        im.paste(layer, ((W-layer.width)//2,y), layer)

    def _prepare(self, raw, wide, t):
        view = self.views.get(round(t*FPS))
        if view is not None:
            # A ticker outside the two final crops should not hide new captions.
            keep_text = self.guard.ranges is not None and self.guard.detect(raw,t)
            image = vertical.compose(raw,view,self.guard.cover and not keep_text)
            return image,self.guard.detect(image,t),None
        if self.art:
            # Inspect the source pane alone. Our own title and highlighted words
            # must never trigger embedded-caption detection on a later frame.
            pane = self.art.pane(raw,round(t*FPS))
            if self.layout != "fitness" or self.guard.cover:
                pane = self.guard.mask_small(pane,t,False)
            embedded = self.guard.detect(pane,t)
            if (not embedded and self.guard.ranges is None and not self.guard.cover
                    and visuals.highlighted_words(pane)):
                self.guard.last_text = t
                embedded = True
            im, top = self.art.mount(pane,embedded)
            return im, embedded, top
        raw = self.guard.mask_small(raw,t,wide)
        return raw.copy(), self.guard.detect(raw,t), None

    def cover(self, raw, wide, t):
        im,embedded,top = self._prepare(raw,wide,t)
        view = self.views.get(round(t*FPS))
        if view is not None:
            self._vertical_title(im,.45,view.split is not None)
        else:
            im = self.opening(im,.45,wide,embedded,top)
        self.header(im,1,view is not None)
        return im

    def _layout(self, t, view, wide):
        """Describe what reached the compositor, including mixed framing within a reel."""
        if view is not None:
            return "Solo" if view.split is None else "Stack"
        n = round(t*FPS)
        cut = self.cuts[max(0,bisect_right(self.cut_starts, t)-1)]
        mode = cut.framing or self.default
        if mode == "panel":
            return "Fit" if self.layout == "fitness" else "Grid"
        if mode == "auto":
            if self.layout in ("fitness", "reaction"):
                return "Fit"
            shot = visuals.auto_shot(self.schedule,cut.start+(n-cut.first)/FPS)
            if shot and shot.get("camera"):
                return "Follow" if self.follow_speaker else "Zoom"
            if self.art:
                return "Fit" if shot and shot["focus"] is None else "Crop"
        if self.art:
            return "Fit" if mode == "fit" else "Crop"
        return "Fit" if wide else "Crop"

    def body(self, raw, wide, t):
        im,embedded,top = self._prepare(raw,wide,t)
        panel = any(a <= round(t*FPS) < b for a,b in self.panels)
        view = self.views.get(round(t*FPS))
        layout = self._layout(t, view, wide)
        self.layouts.add(layout)
        cut = self.cuts[max(0,bisect_right(self.cut_starts, t)-1)]
        manual = (cut.framing or self.default) != "auto"
        shot = visuals.shot_at(self.schedule, cut.start + t - cut.first/FPS)
        uncertain = bool(not manual and shot and shot.get("split_reason") == "uncertain")
        self.review.observe(t,layout,manual,uncertain,embedded)
        if view is not None:
            self._vertical_title(im,t,view.split is not None)
        else:
            if not self.art and not panel and not embedded and not (self.cinema and wide):
                im.paste(self.ink, (0,0), self.mask)
            if self.fixed or t < self.open_time:
                im = self.opening(im, t, wide, embedded,top)
        self.header(im, t*FPS/self.nframes,view is not None)
        if embedded:
            return im
        idx = bisect_right(self.starts, t+1e-8)-1
        if idx >= 0:
            group = self.groups[idx]
            edge = self.cut_starts[bisect_right(self.cut_starts,t)-1]
            if t <= group[-1][1]+.18 and group[-1][1] > edge:
                word = max(i for i,w in enumerate(group) if w[0] <= t+1e-8)
                if self.active != (idx, word):
                    self.active = (idx, word)
                    self.shown.setdefault(self.active, t)
                    self.layer = _subtitle(group,word,self.accent,self.layout,self.reveal)
                # The 214px two-line layer stays below the eyes and within the
                # subtitle guard's scan area. Keep the same baseline for a whole
                # phrase that starts under the opening question.
                center = 1416 if self.caption_band == "lower" else 1360
                under_hook = self.style == "classic" and group[0][0] < self.open_time
                if view is not None:
                    if view.split is not None and self.caption_band != "lower":
                        center = vertical.DIVIDER
                elif self.art:
                    center = {"auto":1374,"middle":1250,"lower":1410}[self.caption_band]
                    if self.layout!="podcast":
                        # Keep every glyph clear of charts, demonstrations and faces.
                        bottom = 2*self.art.top+self.art.h-top
                        center = max(center, bottom+self.layer.height//2)
                        center = min(center,1530-self.layer.height//2)
                elif panel:
                    center = 1462  # the second row of faces ends at 1350
                elif self.cinema and wide:
                    center = 1460
                elif self.caption_band == "middle" and not wide and not under_hook:
                    center = 1240
                band = self.review.band(self.review.source((group[0][0]+group[0][1])/2))
                if band:
                    center = 800 if band == "raise" else 1480
                y = center - self.layer.height//2 + round(12*(1-_ease((t-group[0][0])/.14)))
                im.paste(self.layer,(CX-450,y), self.layer)
        return im

    def outro(self, raw):
        # Pull the eye toward one short answer, retaining the final shot as texture.
        if self.end is None:
            return
        if self.art or self.stop-1 in self.views:
            raw, _, _ = self._prepare(raw,False,(self.stop-1)/FPS)
        bg = raw.resize((90,160)).filter(ImageFilter.GaussianBlur(4)).resize((W,H))
        bg = Image.blend(bg, self.ink, .79)
        for n in range(self.stop,self.nframes):
            u = (n-self.stop)/FPS
            enter = _ease(u/.28)
            im = Image.blend(raw,bg,.68+.32*enter) if enter < 1 else bg.copy()
            self.header(im,n/self.nframes)
            y = 930-self.end.height//2+round(40*(1-enter))
            draw = ImageDraw.Draw(im)
            draw.text((CX,y-98), "T H E   T A K E A W A Y", fill=self.accent,
                      font=_font("consolab", 38), anchor="mm")
            draw.rectangle((CX-72, y-53, CX-72+round(144*_ease(u/.6)), y-46), fill=self.accent)
            im.paste(self.end, (CX-self.end.width//2,y), self.end)
            yield Image.blend(self.ink,im,min(1,(self.nframes-n-1)/8))


def _verify_mix(video, expected, stop):
    """Compare the decoded MP4 to the exact PCM on the edit clock, including the tail."""
    pcm = command([FFMPEG,"-v","error","-i",video,"-vn",*_PCM[:-2],"-"],timeout=60)
    if pcm.returncode:
        raise ValueError("Could not check the rendered soundtrack.")
    actual = np.frombuffer(pcm.stdout,"<f4").reshape(-1,2)
    if abs(len(actual)-len(expected)) > SR/FPS:
        raise ValueError("The encoded audio and picture differ by more than one frame.")
    # Check whole-second windows, always including the final spoken second.
    stop = min(stop*(SR//FPS),len(actual))
    scores = []
    for end in sorted({*range(SR,stop,SR),stop}):
        a,b = (x[max(0,end-SR):end].flatten() for x in (expected,actual))
        norm = np.linalg.norm(a)
        if norm < .0003*math.sqrt(len(a)):
            continue
        score = float(np.dot(a,b)/max(1e-10,norm*np.linalg.norm(b)))
        if not math.isfinite(score) or score < .82:
            raise ValueError("Encoded sound does not match the edit clock. Check the source audio.")
        scores.append(score)
    if not scores:
        raise ValueError("The encoded soundtrack is silent.")
    return round(min(scores),4)


def render(source: Path, words: list[dict], plan: dict, output: Path,
           progress=lambda fraction: None):
    """Render a local source using seconds on its original clock. Write MP4 and JPG."""
    source, output = Path(source).resolve(), Path(output).resolve()
    if source == output or output.suffix.lower() != ".mp4":
        raise ValueError("Use a new MP4 output path.")
    if plan.get("opening")!="none" and not _clean(plan.get("hook") or plan.get("title")):
        raise ValueError("Add an opening question.")
    output.parent.mkdir(parents=True, exist_ok=True)
    progress(0.0)
    with tempfile.TemporaryDirectory(dir=output.parent, prefix=".render-") as tmp, av.open(str(source)) as media:
        if not media.streams.video or not media.streams.audio:
            raise ValueError("Select a source containing both video and audio.")
        stream = media.streams.video[0]
        stream.codec_context.thread_type = "AUTO"
        length = float(stream.duration * stream.time_base) if stream.duration else media.duration/av.time_base
        cuts = _timeline(plan["segments"], length)
        hold = max(2.7, min(4.8, .55+.31*len(plan["takeaway"].split()))) if _clean(plan["takeaway"]) else 0
        nframes = cuts[-1].stop + math.ceil(FPS*hold)
        comp = Compositor(plan, cuts, words, nframes)
        if not comp.groups and not plan.get("action_mode"):
            raise ValueError("No transcript words inside the selected speech. Check your cuts.")
        fade_frames=min(5,max(0,int((nframes/FPS-comp.groups[-1][-1][1])*FPS))) if comp.groups else 5
        video, sound, jpg = (Path(tmp)/p for p in ("out.mp4","sound.m4a","cover.jpg"))
        mix = _audio(source, cuts, nframes, sound)
        target = round(plan.get("_cover",-1)*FPS)
        progress(.04)
        cmd = [FFMPEG, "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
               "-s", "1080x1920", "-r", str(FPS), "-i", "-", "-i", str(sound),
               "-c:v", "libx264", "-threads", "5", "-preset", "veryfast", "-crf", "18",
               "-maxrate", "22M", "-bufsize", "22M", "-pix_fmt", "yuv420p",
               "-c:a", "copy", "-movflags", "+faststart", str(video)]
        with tempfile.TemporaryFile(dir=tmp) as errors, subprocess.Popen(
                cmd, stdin=subprocess.PIPE, stderr=errors, creationflags=FLAGS, env=media_environment()) as proc:
            try:
                best = -1
                for n,(raw,wide) in enumerate(_frames(media,stream,cuts,plan.get("framing","auto"),
                        native=bool(comp.art),schedule=plan.get("_shots",()),cinema=comp.cinema,
                        hold_at=plan.get("_hold_at"),vertical_frames=comp.views)):
                    if n==target or (n < comp.open_time*FPS and n % 6 == 0):
                        score = np.std(np.asarray(raw.resize((48,80)).convert("L")))
                        if n==target and score>12:
                            score += 160
                        if score > best:
                            best = score
                            poster_time = n/FPS
                            cover = comp.cover(raw,wide,n/FPS)
                            cover.save(jpg,quality=95)
                    frame = comp.body(raw,wide,n/FPS)
                    if not hold and nframes-n<=fade_frames:
                        frame = Image.blend(comp.ink,frame,(nframes-n-1)/fade_frames)
                    proc.stdin.write(frame.tobytes())
                    if n%12 == 0:
                        progress(.04+.94*n/nframes)
                for n, frame in enumerate(comp.outro(raw), start=comp.stop):
                    proc.stdin.write(frame.tobytes())
                    if n%12 == 0:
                        progress(.04+.94*n/nframes)
                proc.stdin.close()
                progress(.985)
                if proc.wait(timeout=60):
                    raise BrokenPipeError("FFmpeg encoding failed")
            except BrokenPipeError as exc:
                errors.seek(0)
                raise RuntimeError("Encoding failed. " + errors.read().decode(errors="replace")[-500:]) from exc
            except BaseException:
                proc.kill()
                raise
        with av.open(str(video)) as check:
            if (not check.streams.audio or not check.streams.video or
                    check.streams.video[0].frames != nframes or check.duration >= 60*av.time_base):
                raise RuntimeError("Export validation failed. The incomplete file was not published.")
        match = _verify_mix(video,mix,cuts[-1].stop)
        delays = [t-comp.groups[i][j][0] for (i,j),t in comp.shown.items()]
        if any(t<-.0001 for t in delays):
            raise ValueError("A subtitle was shown ahead of its word.")
        report = dict(cover=round(poster_time,3),mix_match=match,frames=nframes,
                      stacked_shots=comp.stacked_shots,layouts=sorted(comp.layouts),
                      transitions=comp.review.changes,
                      highlight_issues=comp.review.issues(comp.groups,comp.shown),
                      words=sum(map(len,comp.groups)),shown=len(delays),
                      late=sum(t>1/FPS+.001 for t in delays))
        jpg.replace(output.with_suffix(".jpg"))
        video.replace(output)
    progress(1.0)
    return report
