"""Exercise vertical layouts on generated, local footage only."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import call, patch

import av
from PIL import Image, ImageChops

from studio import alignment, finishing, projects, render, shots, source, vertical
from test_split_detection import studio_frame


def plan(**extras):
    return dict(dict(title="Two screens", hook="What happens next?", caption="A demonstration",
                     takeaway="", accent="#e7cf20", framing="auto", layout="speaker",
                     embedded_ranges=[], cover_subtitles=True, segments=[dict(start=0, end=2)]),
                **extras)


class VerticalTests(TestCase):
    def test_validation_and_round_trip(self):
        for mode, width in (("stack", .25), ("stack_reverse", .75), ("stack", .35)):
            cut = dict(start=0, end=1, framing=mode, split_fraction=width)
            data = projects.clean_plan(plan(segments=[cut]), dict(duration=2))
            self.assertEqual(data["segments"], [cut])
        for bad in [True, "35", .19, .81, None, float("nan")]:
            with self.assertRaises(ValueError):
                projects.clean_plan(plan(segments=[dict(cut, split_fraction=bad)]), dict(duration=2))
        with self.assertRaises(ValueError):
            projects.clean_plan(plan(segments=[dict(cut, framing="auto")]), dict(duration=2))

    def test_reordered_repeated_source_and_held_picture(self):
        cuts = render._timeline([dict(start=0,end=1,framing="left"),
                                 dict(start=1,end=2), dict(start=0,end=1)], 2)
        schedule = [dict(start=0,end=1), dict(start=1,end=2,split=.65),
                    dict(start=0,end=.8,split=.5), dict(start=.8,end=1)]
        views,count = vertical.frames(cuts,schedule,"auto",render.FPS,hold_at=.7)
        self.assertNotIn(0,views)
        self.assertEqual(views[render.FPS],vertical.View(.65,True))
        self.assertEqual(views[3*render.FPS-1],vertical.View(.5))
        self.assertEqual(count,2)
        self.assertEqual(vertical.frames(cuts,schedule,"fit",render.FPS),({},0))

    def test_manual_order_auto_width_and_solo(self):
        segments = [dict(start=0,end=1,framing="stack_reverse"),
                    dict(start=1,end=2,framing="portrait")]
        scan = dict(shots=[dict(start=0,end=2,keyframe=.1,score=4,framing="fit",focus=None,split=.35)])
        schedule = finishing.decisions(plan(segments=segments),scan)["schedule"]
        cuts = render._timeline(segments,2)
        views,count = vertical.frames(cuts,schedule,"center",render.FPS)
        self.assertEqual(count,1)
        self.assertEqual(views[0],vertical.View(.35,True))
        self.assertEqual(views[render.FPS],vertical.View())
        raw = studio_frame()
        image = vertical.compose(raw,views[0],True)
        self.assertEqual(image.size,(1080,1920))
        self.assertEqual(image.getpixel((100,100)),raw.getpixel((130,10)))
        self.assertEqual(image.getpixel((540,1240)),raw.getpixel((54,28)))
        self.assertNotEqual(image.getpixel((540,1919)),raw.getpixel((0,179)))
        self.assertEqual(vertical.compose(raw,views[render.FPS]).size,(1080,1920))

    def test_caption_at_seam_and_cover_in_all_presets(self):
        cuts = render._timeline([dict(start=0,end=2,framing="stack",split_fraction=.35)],2)
        raw = studio_frame()
        for layout in ("standard","speaker","reaction","fitness","podcast"):
            with self.subTest(layout=layout):
                comp = render.Compositor(plan(layout=layout),cuts,
                    [dict(start=.25,end=1.7,text="Demo")],2*render.FPS)
                self.assertEqual(comp.cover(raw,False,0).size,(1080,1920))
                clean = vertical.compose(raw,vertical.View(.35),True)
                captioned = comp.body(raw,False,1.5)
                box = ImageChops.difference(clean,captioned).getbbox()
                self.assertIsNotNone(box)
                self.assertGreater(box[1],800)
                self.assertLess(box[3],1160)

    def test_overlapping_and_reordered_windows_are_only_decoded_once(self):
        cuts = [dict(start=a,end=b) for a,b in [(8,9),(1,4),(3,5),(2,3),(5,6)]]
        with patch.object(shots, "analyze", return_value=dict(shots=[])) as scan:
            shots.selected("source.mp4", cuts)
        self.assertEqual(scan.call_args_list,[call("source.mp4",start=1,end=6),
                                              call("source.mp4",start=8,end=9)])

    def test_native_render_rescans_old_project_and_switches_back_to_solo(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        folder = root/"example"
        folder.mkdir()
        self.enterContext(patch.object(projects,"JOBS",root))
        solo = Image.new("RGB",(320,180),"#ad4422")
        frames = [studio_frame(tick=i) for i in range(12)] + [solo]*12
        result = source.command([source.FF,"-v","error","-f","rawvideo","-pix_fmt","rgb24",
            "-s","320x180","-r","12","-i","-","-f","lavfi","-i","sine=frequency=375",
            "-t","2","-c:v","libx264","-pix_fmt","yuv420p","-c:a","aac",folder/"source.mp4"],
            input=b"".join(f.tobytes() for f in frames), timeout=25)
        self.assertEqual(result.returncode,0,result.stderr)
        projects.write(folder/"shots.json",dict(shots=[dict(start=0,end=2)]))
        reel = dict(id="cut", rev=2, auto_edit=True, plan=plan(layout="standard",opening="none"))
        p = dict(id="example",duration=2,reels=[reel])
        words = [dict(start=.1,end=.8,text="First"), dict(start=1.1,end=1.75,text="Second")]
        def aligned(*args,report,**kwargs):
            report.update(warnings=[])
            return words
        with patch.object(alignment,"align",side_effect=aligned), patch.object(shots,"analyze",wraps=shots.analyze) as scan:
            projects.encode(p,reel,words,lambda v:None)
        scan.assert_called_once_with(folder/"source.mp4",start=0,end=2)
        self.assertEqual(reel["state"],"review")
        checks = reel["checks"]
        self.assertEqual((checks["stacked_shots"],checks["frames"],checks["shown"]),(1,2*render.FPS,2))
        self.assertGreater(checks["mix_match"],.82)
        self.assertTrue((folder/"cut-2.frames.jpg").is_file())
        with av.open(str(folder/"cut-2.mp4")) as media:
            sample = {n:f.to_image() for n,f in enumerate(media.decode(video=0))
                      if n in (5,render.FPS+5)}
        stacked, single = sample[5], sample[render.FPS+5]
        self.assertEqual(stacked.size,(1080,1920))
        self.assertGreater(stacked.getpixel((540,300))[0],180)
        self.assertGreater(stacked.getpixel((100,1120))[1],85)
        self.assertGreater(single.getpixel((540,960))[0],105)
