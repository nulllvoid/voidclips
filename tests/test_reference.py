"""Synthetic, silent reference videos. No browser, network or model needed."""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image, ImageDraw, ImageFont

from studio import reference, source


class ReferenceTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.video = Path(tmp.name) / "silent reference.mp4"

    def fixture(self, shots, y=None, headline=False):
        # 10 fps. Each tuple is a frame count and a colour.
        font = ImageFont.load_default(size=13)
        raw = bytearray()
        for count,color in shots:
            for i in range(count):
                frame = Image.new("RGB",(160,256),color)
                if headline:
                    ImageDraw.Draw(frame).text((80,30),"Static heading",font=font,fill="white",anchor="mm")
                if y and (not headline or i%20<16):
                    line = "Words change" if i//8 % 2 else "Look at this"
                    ImageDraw.Draw(frame).text((80,y),line,font=font,fill="white",anchor="mm",
                                               stroke_width=1,stroke_fill="black")
                raw.extend(frame.tobytes())
        proc = source.command([source.FF,"-v","error","-y","-f","rawvideo","-s","160x256",
                               "-pix_fmt","rgb24","-r","10","-i","-","-an","-c:v","libx264",
                               "-preset","ultrafast","-pix_fmt","yuv420p",self.video],
                              input=bytes(raw),timeout=10)
        self.assertEqual(proc.returncode,0,proc.stderr)

    def test_timing_colour_changes_and_caption_bands(self):
        for y,expected in [(43,"upper"),(122,"middle"),(185,"lower")]:
            with self.subTest(band=expected):
                self.fixture([(10,"navy"),(10,"maroon"),(10,"green"),(10,"black")],y)
                result = reference.analyze(self.video)
                self.assertEqual(result["orientation"], "portrait")
                self.assertEqual(result["duration"], 4.)
                self.assertEqual(result["cuts"], 3)
                self.assertAlmostEqual(result["median_shot"], 1.)
                self.assertEqual(result["pace"], "fast")
                self.assertEqual(result["caption_band"],expected)
                self.assertGreater(result["caption_coverage"],.8)
                json.dumps(result,allow_nan=False)

    def test_no_text_and_isolated_flash(self):
        self.fixture([(30,"navy"),(2,"white"),(28,"navy")])
        result = reference.analyze(self.video)
        self.assertEqual(result["caption_band"], "unknown")
        self.assertEqual(result["caption_coverage"], 0.)
        self.assertEqual(result["cuts"], 0)
        self.assertEqual(result["median_shot"], 6.)
        self.assertEqual(result["pace"], "relaxed")

    def test_changing_words_beat_a_fixed_headline(self):
        self.fixture([(60,"black")],y=188,headline=True)
        result = reference.analyze(self.video)
        self.assertEqual(result["caption_band"], "lower")
        self.assertAlmostEqual(result["caption_coverage"],.8,delta=.08)
        self.assertEqual(result["cuts"],0)

    def test_fast_short_shots(self):
        self.fixture([(4,"blue"),(4,"yellow")]*4)
        result = reference.analyze(self.video)
        self.assertEqual(result["cuts"],7)
        self.assertEqual(result["median_shot"],.4)
        self.assertEqual(result["pace"],"fast")

    def test_balanced_pace_local_only_and_decode_limits(self):
        self.fixture([(30,"red"),(30,"blue")])
        with patch.object(source,"command",wraps=source.command) as calls:
            result = reference.analyze(self.video)
        self.assertEqual(result["pace"],"balanced")
        self.assertEqual(result["median_shot"],3.)
        self.assertEqual(len(calls.call_args_list),2)
        for args,kwargs in calls.call_args_list:
            command = args[0]
            self.assertEqual(command[command.index("-protocol_whitelist")+1],"file,pipe")
            self.assertEqual(command[command.index("-f")+1],"mov")
            self.assertEqual(command[command.index("-enable_drefs")+1],"0")
            self.assertIn("-max_pixels",command)
            self.assertLessEqual(kwargs["timeout"],40)
        cmd = calls.call_args.args[0]
        self.assertIn("-an",cmd)
        self.assertEqual(cmd[cmd.index("-map")+1],"0:V:0")
        self.assertLessEqual(int(cmd[cmd.index("-frames:v")+1]),31)

    def test_reject_playlists_and_oversize_upload_before_probe(self):
        self.video.write_bytes(b"#EXTM3U\n#EXTINF:30,\nfile:///ignored\n")
        with patch.object(source,"command") as command:
            with self.assertRaises(ValueError):
                reference.analyze(self.video)
            with patch.object(reference,"MAX_BYTES",20),self.assertRaisesRegex(ValueError,"MiB"):
                reference.analyze(self.video)
            with self.assertRaises(ValueError):
                reference.analyze(self.video.with_name("absent.mp4"))
            command.assert_not_called()

    def test_invalid_metadata_and_timeout(self):
        self.video.write_bytes(b"\0\0\0\014ftypisom")
        with self.assertRaises(ValueError):
            reference.analyze(self.video)
        for duration in ("0","nan","Infinity","181"):
            data = {"streams":[{"duration":duration,"codec_name":"h264","width":180,"height":320}]}
            p = subprocess.CompletedProcess([],0,stdout=json.dumps(data).encode())
            with patch.object(source,"command",return_value=p) as run,self.assertRaises(ValueError):
                reference.analyze(self.video)
            self.assertEqual(run.call_count,1)
        with patch.object(source,"command",side_effect=subprocess.TimeoutExpired("probe",8)):
            with self.assertRaisesRegex(ValueError,"timed out"):
                reference.analyze(self.video)
