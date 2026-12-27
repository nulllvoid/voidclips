"""Read-only source analysis using temporary, silent test footage."""
import json
from pathlib import Path
import tempfile
from unittest import TestCase

import numpy as np
from PIL import Image, ImageDraw

from studio import shots, source

if __package__:
    from .media_fixtures import rotate_phone_video
else:
    from media_fixtures import rotate_phone_video


def scene(x=80, color="navy", two=False):
    image = Image.new("RGB",(320,180),color)
    draw = ImageDraw.Draw(image)
    for cx in (x,320-x) if two else (x,):
        draw.rectangle((cx-28,50,cx+28,155),fill="#FFBB30")
        draw.ellipse((cx-24,18,cx+24,66),fill="white")
        draw.rectangle((cx-12,94,cx+12,104),fill="black")
    return image


class ShotTests(TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)/"quiet clip.mp4"

    def movie(self, frames):
        w,h = frames[0].size
        result = source.command([source.FF,"-v","error","-y","-f","rawvideo","-pix_fmt","rgb24",
                                 "-s",f"{w}x{h}","-r","12","-i","-","-an","-c:v","libx264",
                                 "-preset","ultrafast","-pix_fmt","yuv420p",self.path],
                                input=b"".join(im.tobytes() for im in frames),timeout=20)
        self.assertEqual(result.returncode,0,result.stderr)

    def test_silent_source_cuts_have_stable_focus_and_keyframes(self):
        self.movie([scene(80)]*18+[scene(244,"#633523")]*18+[scene(70,"#174539",True)]*18)
        progress = []
        data = shots.analyze(self.path,progress=progress.append)
        self.assertEqual(data["duration"],4.5)
        self.assertEqual(progress,sorted(progress))
        self.assertEqual((progress[0],progress[-1]),(0.,1.))
        self.assertEqual([s["start"] for s in data["shots"]],[0.,1.5,3.])
        self.assertEqual([s["framing"] for s in data["shots"]],["left","right","fit"])
        self.assertAlmostEqual(data["shots"][0]["focus"],.25,delta=.025)
        self.assertAlmostEqual(data["shots"][1]["focus"],.7625,delta=.025)
        self.assertIsNone(data["shots"][2]["focus"])
        for shot in data["shots"]:
            self.assertLessEqual(shot["start"],shot["keyframe"])
            self.assertLess(shot["keyframe"],shot["end"])
            self.assertTrue(0<=shot["score"]<=100)
            self.assertTrue(0<=shot["visibility"]<=1)
        self.assertEqual(len(shots.best_frames(data,limit=2)),2)
        json.dumps(data,allow_nan=False)

    def test_single_flash_is_not_a_new_shot(self):
        still = scene(160)
        self.movie([still]*14+[Image.new("RGB",still.size,"white")]+[still]*15)
        result = shots.analyze(self.path)
        self.assertEqual(len(result["shots"]),1)
        self.assertEqual(result["shots"][0]["framing"],"center")
        self.assertNotAlmostEqual(result["shots"][0]["keyframe"],14/12,delta=.01)

    def test_similar_palette_camera_switch_and_display_rotation(self):
        self.movie([scene(80)]*18+[scene(240)]*18)
        data = shots.analyze(self.path)
        self.assertEqual([s["framing"] for s in data["shots"]],["left","right"])
        rotated = self.path.with_name("rotated.mp4")
        rotate_phone_video(self.path, rotated)
        data = shots.analyze(rotated)
        self.assertTrue(all(s["framing"]=="center" for s in data["shots"]))

    def test_wide_motion_and_titles_stay_uncropped(self):
        moving = [scene(60+i*7) for i in range(28)]
        self.movie(moving)
        data = shots.analyze(self.path)
        self.assertEqual(len(data["shots"]),1)
        shot = data["shots"][0]
        self.assertEqual(shot["framing"],"fit")
        self.assertGreater(shot["motion"],.05)
        self.assertEqual(shot["reason"],"action")
        title = np.zeros((180,320,3),dtype="uint8")
        for x in range(58,262,10):
            title[60:105,x:x+4] = 255
        self.movie([Image.fromarray(title)]*20)
        shot = shots.analyze(self.path)["shots"][0]
        self.assertEqual(shot["framing"],"fit")
        self.assertEqual(shot["reason"],"text")

    def test_blank_scenes_are_not_featured_and_portrait_is_retained(self):
        black = Image.new("RGB",(180,320),"black")
        portrait = scene(160).resize(black.size)
        self.movie([black]*12+[portrait]*12)
        data = shots.analyze(self.path)
        self.assertEqual(data["shots"][0]["score"],0)
        self.assertEqual(data["shots"][-1]["framing"],"center")
        self.assertTrue(all(t>=1 for t in shots.best_frames(data)))
        self.assertEqual(shots.best_frames(data,0),[])

    def test_partial_scan_on_source_clock_and_ordered_schedule(self):
        self.movie([scene(80)]*24+[scene(245,"#633523")]*24)
        timeline = shots.analyze(self.path,start=.5,end=3.5)
        self.assertEqual(timeline["shots"][0]["start"],.5)
        self.assertEqual(timeline["shots"][-1]["end"],3.5)
        segments = [dict(start=2.4,end=3.1,framing="left"),dict(start=0,end=3.9)]
        choices = shots.schedule(timeline,segments)
        self.assertEqual([(s["start"],s["end"]) for s in choices],
                         [(2.4,3.1),(0,.5),(.5,2.),(2.,3.5),(3.5,3.9)])
        self.assertEqual([s["framing"] for s in choices],["left","fit","left","right","fit"])
        self.assertEqual(choices[0]["focus"],.255)

    def test_subframe_fragment_at_cut_does_not_flash_or_block_a_crop_override(self):
        scan=dict(shots=[dict(start=0,end=1.007,framing='fit',focus=None),
                         dict(start=1.007,end=2.99,framing='fit',focus=None,split=.35),
                         dict(start=2.99,end=5,framing='fit',focus=None)])
        result=shots.schedule(scan,[dict(start=0,end=1),dict(start=1,end=3),dict(start=3,end=4)])
        self.assertEqual([(s['start'],s['end'],s.get('split')) for s in result],
                         [(0,1,None),(1,3,.35),(3,4,None)])

    def test_invalid_or_empty_input(self):
        with self.assertRaises(ValueError):
            shots.analyze(self.path)
        self.path.write_bytes(b"not a movie")
        with self.assertRaises(ValueError):
            shots.analyze(self.path)
        self.movie([scene()]*12)
        for start,end in [(-1,.4),(.5,.5),(0.,2),(0.,float("nan"))]:
            with self.subTest(start=start,end=end), self.assertRaises(ValueError):
                shots.analyze(self.path,start=start,end=end)
