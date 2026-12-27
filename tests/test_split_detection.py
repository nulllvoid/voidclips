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
    def scan(self, frames, *, compare=False):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/"studio.mp4"
            w,h = frames[0].size
            run = source.command([source.FF,"-v","error","-f","rawvideo","-pix_fmt","rgb24",
                                  "-s",f"{w}x{h}","-r","12","-i","-","-an","-c:v","libx264",
                                  "-preset","ultrafast","-pix_fmt","yuv420p",path],
                                 input=b"".join(f.tobytes() for f in frames),timeout=20)
            self.assertEqual(run.returncode,0,run.stderr)
            overview = shots.analyze(path)
            if compare:
                cuts = [dict(start=0,end=overview["duration"])]
                return overview,shots.refined(path,cuts)
            return overview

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
                for scan in self.scan([frame]*12,compare=True):
                    self.assertAlmostEqual(scan["shots"][0]["split"],expected,delta=.016)

    def test_reject_portrait_flat_card_grid_and_off_center_edges(self):
        flat = Image.new("RGB",(320,180),"navy")
        ImageDraw.Draw(flat).rectangle((160,0,319,179),fill="orange")
        grid = Image.new("RGB",(320,180))
        grid.paste(studio_frame(160).resize((320,90)))
        grid.paste(studio_frame(160).resize((320,90)),(0,90))
        for frame in [flat,grid,studio_frame(48),studio_frame().resize((180,320))]:
            with self.subTest(frame=frame):
                for scan in self.scan([frame]*12,compare=True):
                    self.assertNotIn("split",scan["shots"][0])

    def test_native_pass_recovers_thin_gutter_between_similar_feeds(self):
        # A one-pixel border is faint after downsampling for the first pass.
        host = studio_frame().crop((0,0,112,180))
        pair = Image.new("RGB",(320,180),"#172051")
        pair.paste(host)
        pair.paste(host.resize((202,180)),(118,0))
        ImageDraw.Draw(pair).line((112,0,112,148),fill="#3f4879")
        overview,scan = self.scan([pair]*12,compare=True)
        self.assertNotIn("split",overview["shots"][0])
        self.assertAlmostEqual(scan["shots"][0]["split"],.35,delta=.006)
        self.assertEqual(scan["shots"][0]["split_reason"],"confirmed")
        auto,manual = shots.schedule(scan,[dict(start=0,end=1),dict(start=0,end=1,framing="fit")])
        self.assertEqual(auto["split_reason"],"confirmed")
        self.assertNotIn("split",manual)
        self.assertNotIn("split_reason",manual)
        json.dumps(scan,allow_nan=False)

    def test_native_pass_rejects_backdrop_interrupted_by_foreground(self):
        backdrop = studio_frame()
        pen = ImageDraw.Draw(backdrop)
        pen.rectangle((94,50,128,67),fill="white")
        pen.rectangle((94,108,130,123),fill="white")
        overview,scan = self.scan([backdrop]*12,compare=True)
        self.assertIn("split",overview["shots"][0])
        shot = scan["shots"][0]
        self.assertNotIn("split",shot)
        self.assertEqual((shot["framing"],shot["focus"],shot["split_reason"]),
                         ("fit",None,"uncertain"))

    def test_native_pass_keeps_a_real_split_then_releases_to_solo(self):
        solo = Image.new("RGB",(320,180),"#79371f")
        frames = [studio_frame(tick=i) for i in range(12)] + [solo]*12
        _,scan = self.scan(frames,compare=True)
        first,last = scan["shots"]
        self.assertAlmostEqual(first["split"],.35,delta=.006)
        self.assertEqual(first["end"],last["start"])
        self.assertNotIn("split",last)
        self.assertNotIn("split_reason",last)

    def test_three_person_call_is_not_a_pair_in_either_order(self):
        # A full-width horizontal check misses the third view in a 40% pane.
        triple = studio_frame(128)
        host = studio_frame().crop((0,0,112,148)).resize((128,89))
        triple.paste(host,(0,0))
        triple.paste(host,(0,91))
        ImageDraw.Draw(triple).rectangle((0,88,127,91),fill="black")
        for frame in (triple,triple.transpose(Image.Transpose.FLIP_LEFT_RIGHT)):
            overview,scan = self.scan([frame]*12,compare=True)
            self.assertIn("split",overview["shots"][0])
            self.assertNotIn("split",scan["shots"][0])
            self.assertEqual(scan["shots"][0]["framing"],"fit")

    def test_transient_or_moving_boundary_is_not_a_split(self):
        for positions in ([0,0,80,0,0],[65,68,74,81,86,92],[80,80]):
            self.assertIsNone(shots._stable_split(np.array(positions)))
