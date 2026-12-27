"""Local synthetic sources for automatic two-view framing."""
import json
from pathlib import Path
import tempfile
from unittest import TestCase

import numpy as np
from PIL import Image, ImageDraw

from studio import shots, source


def studio_frame(seam=112, tick=0):
    """A narrow host, a separate graphic and a ticker spanning both feeds."""
    image = Image.new("RGB", (320, 180), "#172051")
    pen = ImageDraw.Draw(image)
    pen.rectangle((seam, 0, 319, 179), fill="#357b72")
    cx = seam//2
    pen.ellipse((cx-21, 11, cx+21, 63), fill="#e0b398")
    pen.rectangle((cx-32, 65, cx+32, 149), fill="#e3e2d8")
    for x in range(seam+12, 306, 19):
        pen.rectangle((x, 46+(x+tick)%28, x+8, 126), fill="#d1cb92")
    pen.rectangle((0, 149, 319, 179), fill="#dddcd9")
    return image


class SplitTests(TestCase):
    def scan(self, frames):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/"studio.mp4"
            w,h = frames[0].size
            run = source.command([source.FF,"-v","error","-f","rawvideo","-pix_fmt","rgb24",
                                  "-s",f"{w}x{h}","-r","12","-i","-","-an","-c:v","libx264",
                                  "-preset","ultrafast","-pix_fmt","yuv420p",path],
                                 input=b"".join(f.tobytes() for f in frames),timeout=20)
            self.assertEqual(run.returncode,0,run.stderr)
            return shots.analyze(path)

    def test_unequal_split_then_single_shot(self):
        solo = Image.new("RGB", (320,180), "#79371f")
        ImageDraw.Draw(solo).ellipse((123,23,197,150), fill="#fefe66")
        scan = self.scan([studio_frame(tick=i) for i in range(18)] + [solo]*18)
        self.assertEqual(scan["split_version"],1)
        json.dumps(scan,allow_nan=False)
        first,last = scan["shots"]
        self.assertAlmostEqual(first["split"],.35,delta=.012)
        self.assertNotIn("split",last)
        plan = shots.schedule(scan,[dict(start=.5,end=2.)])
        self.assertEqual([(s["start"],s["end"]) for s in plan],[(.5,1.5),(1.5,2.)])
        self.assertEqual(plan[0]["split"],first["split"])
        self.assertNotIn("split",plan[1])
        for manual in ("fit","center","panel"):
            self.assertNotIn("split",shots.schedule(scan,[dict(start=0,end=1,framing=manual)])[0])

    def test_interview_and_reversed_panels(self):
        host = studio_frame().crop((0,0,112,180)).resize((160,180))
        pair = Image.new("RGB",(320,180))
        pair.paste(host)
        pair.paste(host,(160,0))
        ImageDraw.Draw(pair).rectangle((157,0,162,179),fill="white")
        for frame,expected in [(pair,.5), (studio_frame().transpose(Image.Transpose.FLIP_LEFT_RIGHT),.65)]:
            with self.subTest(expected=expected):
                self.assertAlmostEqual(self.scan([frame]*12)["shots"][0]["split"],expected,delta=.016)

    def test_reject_portrait_flat_card_grid_and_off_center_edges(self):
        flat = Image.new("RGB",(320,180),"navy")
        ImageDraw.Draw(flat).rectangle((160,0,319,179),fill="orange")
        grid = Image.new("RGB",(320,180))
        grid.paste(studio_frame(160).resize((320,90)))
        grid.paste(studio_frame(160).resize((320,90)),(0,90))
        for frame in [flat,grid,studio_frame(48),studio_frame().resize((180,320))]:
            with self.subTest(frame=frame):
                self.assertNotIn("split",self.scan([frame]*12)["shots"][0])

    def test_transient_or_moving_boundary_is_not_a_split(self):
        for positions in ([0,0,80,0,0],[65,68,74,81,86,92],[80,80]):
            self.assertIsNone(shots._stable_split(np.array(positions)))
