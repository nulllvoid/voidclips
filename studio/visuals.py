"""Framing and type for the four optional portrait treatments."""
from __future__ import annotations

from functools import lru_cache

import numpy as np
from PIL import Image, ImageDraw


W, H = 1080, 1920
WHITE, RED, GOLD, LIME = "#FFFDF9", "#FF4046", "#FFDA29", "#C4FD4E"
# Video bounds reserve the upper controls and leave the lower caption line
# clear of the app's description. The podcast frame extends behind the text.
_BOUNDS = {
    "speaker": (1080, 910, 386, "#000000"),
    "podcast": (1080, 1340, 372, "#090A0D"),
    "reaction": (1008, 852, 414, "#101115"),
    "fitness": (1080, 876, 398, "#081210"),
}


@lru_cache(maxsize=1)
def _podcast_shade():
    shade = Image.new("L", (1,H))
    shade.putdata([round(230 * max(0,min(1,(y-1050)/630))) for y in range(H)])
    return shade.resize((W,H))


def _resize(image, w, h, focus):
    """Crop only horizontally. Preserve the full height and never stretch faces."""
    if focus is None:
        scale = min(w/image.width, h/image.height)
        size = (max(1,round(image.width*scale)), max(1,round(image.height*scale)))
        return image.resize(size, Image.Resampling.LANCZOS)
    width = min(image.width, image.height*w/h)
    x = max(0, min(image.width-width, image.width*focus-width/2))
    return image.resize((max(1,round(width*h/image.height)),h), Image.Resampling.BILINEAR,
                        box=(x,0,x+width,image.height))


def shot_at(schedule, source_time):
    return next((s for s in schedule if s["start"]<=source_time<s["end"]),None)


def auto_shot(schedule, source_time):
    # When a manual cut replays a source interval, only the automatic occurrence
    # carries camera keyframes. Manual cuts ignore the automatic schedule.
    return next((s for s in schedule if "camera" in s and s["start"]<=source_time<s["end"]),
                None) or shot_at(schedule,source_time)


def highlighted_words(pane):
    """Short portrait captions often mix a white phrase with one orange or lime word."""
    w,h = pane.size
    if w/h > .8:
        return False
    band = pane.resize((360,180),Image.Resampling.BILINEAR,box=(.03*w,.59*h,.97*w,.855*h))
    r,g,b = np.asarray(band,dtype=np.int16).transpose(2,0,1)
    color = ((r>140)&(g>187)&(b<120)) | ((r>200)&(g>121)&(b<90))
    white = (r>185)&(g>185)&(b>182)&(np.abs(r-b)<34)
    ink = white | color
    strokes = np.count_nonzero(ink[:,1:] != ink[:,:-1],axis=1)
    rows = np.flatnonzero((strokes>=16)&(color.sum(axis=1)>6)&(white.sum(axis=1)>6))
    return any(7 <= len(run) <= 37 for run in np.split(rows,np.flatnonzero(np.diff(rows)>2)+1))


class Layout:
    """Work from native frames so black margins never crop a previously cropped portrait."""
    def __init__(self, name, framing, cuts, schedule=()):
        if not isinstance(name, str) or name not in _BOUNDS:
            raise ValueError("Choose standard, speaker, podcast, reaction or fitness.")
        self.name, self.framing, self.cuts = name, framing, cuts
        self.schedule = schedule
        self.w, self.h, self.top, self.color = _BOUNDS[name]
        self.accent = {"speaker":GOLD, "podcast":RED, "reaction":GOLD, "fitness":LIME}[name]
        self.blank = Image.new("RGB",(W,H),self.color)

    def pane(self, image, frame):
        cut = next((item for item in self.cuts if item.first <= frame < item.stop), self.cuts[-1])
        mode = cut.framing or self.framing
        if mode == "auto":
            if self.schedule and self.name in ("speaker","podcast"):
                from .render import FPS
                t = cut.start+(frame-cut.first)/FPS
                shot = auto_shot(self.schedule,t)
                if shot and shot.get("camera"):
                    from .camera import crop
                    height = round(image.height*self.w/image.width) if shot.get("wide_zoom") else self.h
                    return crop(image,shot["camera"],t,(self.w,height))
                if shot:
                    return _resize(image,self.w,self.h,shot["focus"])
            mode = "center" if self.name in ("speaker","podcast") else "fit"
        if mode == "panel" and self.name != "fitness":
            # Explicit four-person grid. Each quadrant appears exactly once.
            w, h = self.w//2, self.h//2
            pane = Image.new("RGB",(2*w,2*h),self.color)
            for index in range(4):
                x, y = index%2, index//2
                box = (image.width*x//2, image.height*y//2,
                       image.width*(x+1)//2, image.height*(y+1)//2)
                cell = _resize(image.crop(box),w,h,.5)
                pane.paste(cell,(x*w+(w-cell.width)//2,y*h))
            return pane
        # A demo, chart, or comparison is one image. Never synthesize a second
        # exercise or divide an unlabelled shot into two "before/after" views.
        focus = {"left":.255,"center":.5,"right":.745}.get(mode)
        return _resize(image,self.w,self.h,focus)

    def mount(self, pane, embedded):
        out = self.blank.copy()
        top = self.top + (self.h-pane.height)//2
        out.paste(pane,((W-pane.width)//2,top))
        if self.name == "podcast" and not embedded:
            out.paste(self.blank, (0,0), _podcast_shade())
        return out, top

    def headline(self, text, wrap, font):
        """Set the supplied question only. Never use the ending as the hook."""
        name = self.name
        face, maximum, width = {
            "speaker": ("impact",106,842),
            "podcast": ("seguibl",79,795),
            "reaction": ("seguibl",76,824),
            "fitness": ("seguibli",83,824),
        }[name]
        if name in ("speaker","fitness"):
            text = text.upper()
        # Reflow to the available height instead of shrinking a three-line
        # headline when two more generous lines would fit.
        n, lines = wrap(text,face,min(maximum,57),width,3)
        for rows in (2,1):
            try:
                candidate = wrap(text,face,min(maximum,int(191/rows/1.10)),width,rows)
            except ValueError:
                continue
            if candidate[0] > n:
                n, lines = candidate
        count = max(1,len(lines))
        font = font(face,n)
        step = round(n*1.1)
        # Keep the reaction band flush with the top edge of the inset.
        strip = name == "reaction"
        h = step*count + (42 if strip else 12)
        layer = Image.new("RGBA",(W,h),(0,0,0,0))
        pen = ImageDraw.Draw(layer)
        if strip:
            left = (W-self.w)//2
            pen.rectangle((left,0,W-left-1,h-1),fill="#FFF9EC")
        if name == "podcast":
            pen.rectangle((84,9,94,h-10),fill=RED)
        for i,line in enumerate(lines):
            a,b,c,d = font.getbbox(line)
            y = (h-step*count)//2 + round((i+.5)*step - (b+d)/2)
            x = 121-a if name=="podcast" else round(514-(a+c)/2)
            color = "#101115" if strip else WHITE
            if name in ("speaker","fitness") and i==count-1:
                emphasis = RED if name=="speaker" else LIME
                if count==1 and " " in line:
                    # Even a two-word question gets one visible point of emphasis.
                    lead,_,line = line.rpartition(" ")
                    pen.text((x,y),lead,font=font,fill=WHITE)
                    x += round(font.getlength(lead+" "))
                color = emphasis
            pen.text((x,y),line,font=font,fill=color)
        return layer
