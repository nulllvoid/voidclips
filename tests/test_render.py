import subprocess
import tempfile
import unittest
from pathlib import Path

import av
from PIL import Image

from studio.render import FFMPEG, FLAGS, FPS, Camera, Compositor, _frames, _phrases, _timeline, render
from studio import source as media_source

if __package__:
    from .media_fixtures import rotate_phone_video
else:
    from media_fixtures import rotate_phone_video

ROOT = media_source.ROOT / '.studio' / 'renderer-test'


class RenderTest(unittest.TestCase):
    def test_embedded_caption_and_manual_correction(self):
        cuts = _timeline([dict(start=10,end=14)], 20)
        plan = dict(opening="none", credit="", takeaway="",
                    embedded_ranges=[dict(start=10,end=12)],
                    subtitle_words=[dict(start=10,end=13,text="Corrected")])
        comp = Compositor(plan,cuts,[],4*FPS)
        source = Image.new("RGB",(1080,1920),"olive")
        self.assertEqual(comp.groups[0][0][2],"Corrected")
        self.assertEqual(comp.body(source,False,1).tobytes(),source.tobytes())
        self.assertNotEqual(comp.body(source,False,2.5).tobytes(),source.tobytes())

    def test_rotate_phone_input(self):
        ROOT.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=ROOT) as folder:
            src,phone = (Path(folder)/name for name in ("raw.mp4","phone.mp4"))
            args = ["-f","lavfi","-i","color=red:s=320x180:r=24,drawbox=x=160:w=160:h=180:c=blue:t=fill",
                    "-t","1","-c:v","libx264",src]
            result = media_source.command([FFMPEG,"-v","error",*args])
            self.assertEqual(result.returncode,0,result.stderr)
            rotate_phone_video(src, phone)
            with av.open(str(phone)) as media:
                frame,_ = next(_frames(media,media.streams.video[0],
                                       _timeline([dict(start=0,end=1)],1),"center"))
            self.assertGreater(frame.getpixel((540,100))[2],225)
            self.assertGreater(frame.getpixel((540,1800))[0],225)

    def test_clean_ticket_does_not_cover_the_speaker(self):
        cuts = _timeline([dict(start=0,end=4)], 5)
        plan = dict(hook="Why won’t he open the train window?", opening="ticket", credit="", takeaway="")
        comp = Compositor(plan,cuts,[],4*FPS)
        source = Image.new("RGB",(1080,1920),"olive")
        cover = comp.opening(source,.45,False)
        self.assertNotEqual(cover.crop((0,200,1080,440)).tobytes(),source.crop((0,200,1080,440)).tobytes())
        self.assertEqual(cover.crop((0,520,1080,1260)).tobytes(),source.crop((0,520,1080,1260)).tobytes())
        prev = cover.tobytes()
        comp.header(cover,1)
        self.assertEqual(prev,cover.tobytes())
        self.assertEqual(list(comp.outro(source)),[])
        plan['opening']='none'
        self.assertEqual(Compositor(plan,cuts,[],96).opening(source,.2,False).tobytes(),source.tobytes())

    def test_reaction_panel_keeps_four_views(self):
        source=Image.new("RGB",(960,540))
        for i,color in enumerate(("red","green","blue","yellow")):
            x,y=i%2*480,i//2*270
            source.paste(color,(x,y,x+480,y+270))
        frame,_=Camera('panel').project(source)
        for i in range(4):
            self.assertEqual(frame.getpixel((270+i%2*540,620+i//2*640)),
                             source.getpixel((240+i%2*480,135+i//2*270)))

    def test_reordered_words_and_decimals(self):
        cuts = _timeline([{"start": 2, "end": 3}, {"start": 0, "end": 1}], 4)
        words = [{"start": a, "end": a+.10, "text": text}
                 for a,text in [(0, "3"), (.13, ".5"), (1.5, "skip"), (2, "About")]]
        groups = _phrases(cuts, words)
        self.assertEqual([(g[0][0],g[0][2]) for g in groups], [(0,"About"),(1,"3.5")])

    def test_rejects_bad_selections(self):
        for start,end in [(-1,2), (0,55), (112,113), (2,2), (0,float("nan"))]:
            with self.subTest(start=start,end=end), self.assertRaises(ValueError):
                _timeline([{"start":start, "end":end}], 90)

    def test_auto_keeps_slides_in_frame(self):
        frame = Image.new("RGB", (320,180), "white")
        self.assertIsNone(Camera("auto").focus(frame))
        self.assertEqual(Camera("center").focus(frame), .5)

    def test_end_to_end(self):
        # Synthetic image and test tone. This test needs no network or user media.
        ROOT.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=ROOT) as folder:
            source = Path(folder) / "source.mp4"
            output = source.with_name("clip.mp4")
            subprocess.run([FFMPEG, "-loglevel", "error", "-f", "lavfi", "-i",
                            "testsrc2=size=320x180:rate=24", "-f", "lavfi", "-i",
                            "sine=frequency=415:sample_rate=48000", "-t", "2", "-c:v",
                            "libx264", "-c:a", "aac", str(source)], check=True, creationflags=FLAGS)
            plan = {"title":"Practice", "hook":"How does practice help?",
                    "takeaway":"Give it time.", "framing":"auto", "accent":"#0044BB",
                    "segments":[{"start":1, "end":1.8}, {"start":0, "end":.8}]}
            words = [{"start":0, "end":.5, "text":"time."},
                     {"start":1, "end":1.4, "text":"Give"}]
            records = []
            render(source, words, plan, output, records.append)
            self.assertEqual(records, sorted(records))
            self.assertEqual((records[0],records[-1]), (0,1))
            with Image.open(output.with_suffix(".jpg")) as poster:
                self.assertEqual(poster.size, (1080,1920))
            with av.open(str(output)) as media:
                video = media.streams.video[0]
                self.assertEqual(video.average_rate, FPS)
                self.assertEqual((video.codec_context.width, video.codec_context.height), (1080,1920))
                self.assertEqual(len(media.streams.audio), 1)
                sound = media.streams.audio[0]
                self.assertEqual(sound.codec_context.name, 'aac')
                self.assertEqual(sound.codec_context.sample_rate,48000)
                self.assertLess(abs(float(sound.duration*sound.time_base)-video.frames/FPS),.025)
                self.assertLess(sound.codec_context.bit_rate,140000)
                self.assertLess(media.duration, 60*av.time_base)
                self.assertGreater(media.duration, 4*av.time_base)


if __name__ == "__main__":
    unittest.main()
