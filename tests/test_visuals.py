"""Visual treatments on synthetic native footage only."""
from copy import deepcopy
from pathlib import Path
import tempfile
from unittest import TestCase

from PIL import Image, ImageChops, ImageDraw

from studio import render, source, visuals


NAMES = ("speaker","podcast","reaction","fitness")
QUESTION = "How does strength training help?"
WORDS = [{"start":0.,"end":.45,"text":"Keep"},
         {"start":.45,"end":.8,"text":"going."}]


def compositor(name, words=(), cuts=None, **plan):
    cuts = cuts or render._timeline([dict(start=0,end=8)],8)
    settings = dict(layout=name,hook=QUESTION,opening="classic",takeaway="",embedded_ranges=[])
    settings.update(plan)
    return render.Compositor(settings,cuts,words,cuts[-1].stop)


def difference(frame,other):
    return ImageChops.difference(frame,other).getbbox()


class TreatmentTests(TestCase):
    plain = Image.new("RGB",(640,360),"#365071")

    def test_standard_is_identical_and_unknown_layout_rejected(self):
        plan = dict(hook=QUESTION,takeaway="",embedded_ranges=[])
        original = render.Compositor(plan,render._timeline([dict(start=0,end=8)],8),WORDS,192)
        frame = Image.new("RGB",(1080,1920),"olive")
        self.assertIsNone(difference(original.body(frame,False,.1),
                                     compositor("standard",WORDS).body(frame,False,.1)))
        for bad in (None,{},False,"other"):
            with self.subTest(layout=bad),self.assertRaises(ValueError):
                compositor(bad)

    def test_headlines_clear_picture_and_time_out_except_speaker(self):
        for name in NAMES:
            with self.subTest(layout=name):
                comp = compositor(name,hook_seconds=2)
                no_title = compositor(name,opening="none").body(self.plain,False,.5)
                cover = comp.cover(self.plain,False,0)
                _,top,_,bottom = difference(cover,no_title)
                picture = comp.art.pane(self.plain,0)
                edge = comp.art.top + (comp.art.h-picture.height)//2
                self.assertGreaterEqual(top,145)
                self.assertLessEqual(bottom,edge)
                self.assertIsNone(difference(cover,comp.body(self.plain,False,.55)))
                final = comp.body(self.plain,False,4)
                self.assertIsNone(difference(final, cover if name=="speaker" else no_title))
                self.assertEqual(cover.size,(1080,1920))
                self.assertEqual(comp.nframes,8*render.FPS)
                if name=="reaction":
                    self.assertEqual(cover.getpixel((60,bottom-1)),(255,249,236))
                if name=="speaker":
                    self.assertEqual(cover.getpixel((50,1590)),(0,0,0))
                    self.assertIn((255,64,70),cover.crop((0,top,1080,bottom)).get_flattened_data())

    def test_ticket_and_none_override_custom_headlines(self):
        for name in NAMES:
            with self.subTest(layout=name):
                comp = compositor(name,opening="ticket")
                base = compositor(name,opening="none")
                plain = base.cover(self.plain,False,0)
                self.assertIsNone(difference(plain,base.body(self.plain,False,.5)))
                self.assertEqual(comp.head.tobytes(),render._ticket(QUESTION).tobytes())
                self.assertIsNotNone(difference(comp.body(self.plain,False,.5),plain))
                self.assertIsNone(difference(comp.body(self.plain,False,6),plain))

    def test_highlights_are_timed_and_do_not_change_reviewed_text(self):
        for name,color in (("speaker",(255,218,41)),("podcast",(214,22,51)),
                           ("reaction",(255,218,41)),("fitness",(196,253,78))):
            with self.subTest(layout=name):
                words = deepcopy(WORDS)
                comp = compositor(name, words)
                first = comp.body(self.plain,False,.2)
                later = comp.body(self.plain,False,.6)
                left,top,right,bottom = difference(first,later)
                self.assertGreaterEqual(left,70)
                self.assertLessEqual(right,940)
                self.assertGreaterEqual(top,1130)
                self.assertLessEqual(bottom,1536)
                self.assertIn(color,first.crop((left,top,right,bottom)).get_flattened_data())
                self.assertEqual(words,WORDS)
                if name=="speaker":
                    upper = [dict(w,text=w["text"].upper()) for w in WORDS]
                    self.assertIsNone(difference(first,compositor(name,upper).body(self.plain,False,.2)))

    def test_embedded_text_takes_priority_even_with_manual_cover(self):
        for name in NAMES:
            with self.subTest(layout=name):
                opts = dict(embedded_ranges=[dict(start=0,end=.4)],cover_subtitles=True)
                comp = compositor(name,WORDS,**opts)
                no_words = compositor(name,**opts)
                self.assertIsNone(difference(comp.body(self.plain,False,.2),
                                             no_words.body(self.plain,False,.2)))
                self.assertIsNotNone(difference(comp.body(self.plain,False,.6),
                                                no_words.body(self.plain,False,.6)))

    def test_short_colored_source_caption_is_preserved(self):
        raw = Image.new("RGB",(1080,1920),"black")
        draw = ImageDraw.Draw(raw)
        font = render._font("seguibl",76)
        draw.text((360,1315),"I said",font=font,fill="white")
        draw.text((590,1315),"no.",font=font,fill="#C4FD4E")
        art = compositor("speaker",WORDS,embedded_ranges=None)
        self.assertTrue(visuals.highlighted_words(art.art.pane(raw,0)))
        self.assertIsNone(difference(art.body(raw,False,.2),
                                     compositor("speaker").body(raw,False,.2)))

    def test_centered_speaker_and_full_demos_with_per_cut_overrides(self):
        wide = Image.new("RGB",(1200,360),"green")
        wide.paste("red",(0,0,400,360))
        wide.paste("blue",(800,0,1200,360))
        for name in NAMES:
            with self.subTest(layout=name):
                art = compositor(name).art
                pane = art.pane(wide,0)
                if name in ("reaction","fitness"):
                    self.assertEqual(pane.getpixel((10,5)),(255,0,0))
                    self.assertEqual(pane.getpixel((pane.width-10,5)),(0,0,255))
                    self.assertAlmostEqual(pane.width/pane.height,wide.width/wide.height,delta=.01)
                else:
                    self.assertEqual(pane.getpixel((pane.width//2,10)),(0,128,0))
                    self.assertEqual(pane.height,art.h)
                cuts = render._timeline([dict(start=0,end=1,framing="right"),
                                         dict(start=1,end=2)],2)
                art = compositor(name,framing="left",cuts=cuts).art
                self.assertEqual(art.pane(wide,0).getpixel((art.w//2,10)),(0,0,255))
                self.assertEqual(art.pane(wide,24).getpixel((art.w//2,10)),(255,0,0))
        # Even a panel preference cannot invent a second exercise.
        fitness = compositor("fitness").art.pane(wide,0)
        panel = compositor("fitness",framing="panel").art.pane(wide,0)
        self.assertEqual(fitness.size,panel.size)
        self.assertIsNone(difference(fitness,panel))

    def test_fixed_title_does_not_jump_when_switching_to_full_frame(self):
        cuts = render._timeline([dict(start=0,end=1),dict(start=1,end=3,framing="fit")],3)
        comp = compositor("speaker",cuts=cuts)
        first,second = (comp.body(self.plain,False,t) for t in (.25,1.5))
        top = (0,0,1080,386)
        self.assertIsNone(difference(first.crop(top),second.crop(top)))
        self.assertIsNotNone(difference(first,second))

    def test_explicit_reaction_grid_uses_each_source_tile_once(self):
        comp = compositor("reaction",framing="panel",opening="none")
        raw = Image.new("RGB",(960,540))
        for i,color in enumerate(("red","green","blue","orange")):
            x,y = 480*(i%2),270*(i//2)
            raw.paste(color,(x,y,x+480,y+270))
        pane = comp.art.pane(raw,0)
        for x in range(2):
            for y in range(2):
                self.assertEqual(pane.getpixel((252+x*504,213+y*426)),
                                 raw.getpixel((240+x*480,135+y*270)))

    def test_native_footage_and_audio_reach_export_with_optional_end_card(self):
        with tempfile.TemporaryDirectory() as folder:
            src = Path(folder)/"source.mp4"
            dest = Path(folder)/"layout.mp4"
            result = source.command([render.FFMPEG,"-v","error","-f","lavfi","-i",
                "testsrc2=size=320x180:rate=24","-f","lavfi","-i","sine=frequency=331",
                "-t","2","-c:v","libx264","-c:a","aac",src])
            self.assertEqual(result.returncode,0,result.stderr)
            render.render(src,WORDS,dict(segments=[dict(start=0,end=1)],layout="fitness",
                                         hook=QUESTION,takeaway="Give it time."),dest)
            streams, duration = source.probe(dest)
            self.assertAlmostEqual(duration,3.708,delta=.002)
            self.assertEqual(streams["audio"]["codec_name"],"aac")
            self.assertAlmostEqual(float(streams["video"]["duration"]),
                                   float(streams["audio"]["duration"]),delta=.002)
            with Image.open(dest.with_suffix(".jpg")) as poster:
                self.assertEqual(poster.size,(1080,1920))
