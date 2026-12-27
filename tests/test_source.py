"""Offline checks for source parsing and local media processing."""
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from studio import source


ROOT = source.ROOT / '.studio' / 'renderer-test'
ID = 'Test_ID-123'


class LinkTests(unittest.TestCase):
    def test_video_urls(self):
        for address in (
            f'https://www.youtube.com/watch?v={ID}&t=24s',
            f'https://m.youtube.com/watch?list=one&v={ID}',
            f'https://youtu.be/{ID}?si=example',
            f'https://www.youtube.com/shorts/{ID}/',
            f'https://youtube.com/live/{ID}',
            f'https://youtube.com/embed/{ID}',
        ):
            with self.subTest(address=address):
                self.assertEqual(source.youtube_id(address), ID)

    def test_unrecognized_and_ambiguous(self):
        for address in (
            f'https://youtu.be/{ID}/extra', f'http://youtu.be/{ID}',
            f'https://youtube.com/watch?v={ID}&v={ID}',
            f'https://example.com/watch?v={ID}', 'https://youtube.com/watch?v=bad',
            'https://www.youtube.com/playlist?list=x', 'file:///tmp/file.mp4',
        ):
            with self.subTest(address=address), self.assertRaises(ValueError):
                source.youtube_id(address)

    def test_downloader_options_offline(self):
        # Run the installed yt-dlp against a local fixture in simulation mode.
        # No browser cookies or remote connections needed.
        ROOT.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
            folder = Path(tmp)
            meta = dict(id=ID, title='Élan 🧠', channel='Renée', duration=3, ext='mp4',
                        url='https://example.invalid/file.mp4', extractor='generic',
                        height=720, acodec='aac', vcodec='avc1')
            fixture = folder/'metadata.json'
            fixture.write_text(json.dumps(meta),encoding='utf-8')
            run = source.command

            def simulate(args,**kwargs):
                self.assertEqual(args[-1],f'https://www.youtube.com/watch?v={ID}')
                self.assertIn('--no-plugin-dirs',args)
                args = args[:-2]
                args[args.index('--no-simulate')] = '--simulate'
                i = args.index('--print')+1
                args[i] = args[i].removeprefix('after_move:')
                (folder/'input.mp4').touch()
                return run(args+['--load-info-json',fixture],timeout=20,**kwargs)

            with patch.object(source,'command',simulate):
                _, title, credit = source.youtube(ID,folder)
                self.assertEqual((title,credit),(meta['title'],meta['channel']))


class MediaTests(unittest.TestCase):
    def setUp(self):
        ROOT.mkdir(parents=True,exist_ok=True)
        tmp = tempfile.TemporaryDirectory(dir=ROOT)
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)

    def ffmpeg(self,*args):
        result = source.command([source.FF,'-v','error',*args])
        self.assertEqual(result.returncode,0,result.stderr)
        return result.stdout

    def test_no_ffreport_or_secrets_passed_to_tools(self):
        with patch.dict(os.environ, {'FFREPORT':'file=example.txt','VOIDCLIPS_IG_TOKEN':'example',
                                     'OPENAI_API_KEY':'example','CUSTOM_API_TOKEN':'example'}):
            env = source.media_environment()
            for key in ('FFREPORT','VOIDCLIPS_IG_TOKEN','OPENAI_API_KEY','CUSTOM_API_TOKEN'):
                self.assertNotIn(key, env)

    def test_preserve_matching_stereo_aac_packets(self):
        original = self.folder/'original.mp4'
        dest = self.folder/'full.mp4'
        self.ffmpeg('-f','lavfi','-i','testsrc2=size=160x90:rate=24',
                    '-f','lavfi','-i','sine=frequency=350','-t','4','-ac','2',
                    '-c:a','aac','-b:a','112k','-c:v','libx264',original)
        def packets(path):
            return self.ffmpeg('-i',path,'-map','0:a','-c','copy','-f','adts','-')
        data = packets(original)
        self.assertGreater(len(data),1000)
        for companion in (None,original):
            with self.subTest(split=bool(companion)):
                self.assertAlmostEqual(source.normalize(original,companion,dest),4.)
                self.assertEqual(data,packets(dest))

    def test_offset_tracks_share_the_picture_clock(self):
        import numpy as np
        raw = self.folder/'raw.mp4'
        original = self.folder/'offset.mp4'
        dest = self.folder/'normalized.mp4'
        self.ffmpeg('-f','lavfi','-i','testsrc2=size=160x90:rate=24',
                    '-f','lavfi','-i','sine=frequency=430:sample_rate=48000','-t','4',
                    '-ac','2','-c:a','aac','-c:v','libx264',raw)
        for delay_picture in (True,False):
            with self.subTest(delay_picture=delay_picture):
                self.ffmpeg('-y','-itsoffset','0.4','-i',raw,'-i',raw,
                            '-map','0:v' if delay_picture else '1:v',
                            '-map','1:a' if delay_picture else '0:a','-c','copy',original)
                self.assertAlmostEqual(source.normalize(original,None,dest),4.,delta=.002)
                streams,_ = source.probe(dest)
                for track in streams.values():
                    self.assertAlmostEqual(float(track['start_time']),0,delta=.002)
                    self.assertAlmostEqual(float(track['duration']),4.,delta=.002)
                sound = self.ffmpeg('-i',dest,'-vn','-ac','1','-ar','48000','-f','f32le','-')
                samples = np.frombuffer(sound,'<f4')
                head,tail = np.max(np.abs(samples[:9600])),np.max(np.abs(samples[-9600:]))
                active,quiet = (head,tail) if delay_picture else (tail,head)
                self.assertGreater(active,.04)
                self.assertLess(quiet,.001)

    def test_translation_options_and_timing(self):
        audio = self.folder/'sample.m4a'
        self.ffmpeg('-f','lavfi','-i','sine=frequency=331','-t','3','-c:a','aac',audio)
        words = [SimpleNamespace(start=x,end=x+.4,word="hello")
                 for x in (-.1,.3,.5,.4,.9,1.4,1.8,2.1,2.9,3.1)]
        words[0].probability = .75
        words[1].probability = float('nan')
        words[2].probability = 1.001
        words[3].probability = -.05
        segments = [SimpleNamespace(end=0,words=None),SimpleNamespace(end=3.1,words=words)]
        with patch('faster_whisper.WhisperModel') as model:
            backend = model.return_value.transcribe
            backend.return_value = (segments,None)
            for code,language,task in [('auto',None,'translate'),('hi','hi','translate'),
                                       ('en','en','transcribe')]:
                with self.subTest(language=code):
                    result = source.transcribe(audio,3,lambda _:None,language=code)
                    self.assertEqual(backend.call_args.kwargs['task'],task)
                    self.assertEqual(backend.call_args.kwargs['language'],language)
                    self.assertTrue(all(0<=w['start']<=w['end']<=3 for w in result))
                    self.assertEqual(result,sorted(result,key=lambda w:w['start']))
                    self.assertEqual([w['probability'] for w in result[:5]],[.75,None,1.,0.,None])
                    json.dumps(result,allow_nan=False)
            backend.return_value = ([],None)
            with self.assertRaisesRegex(ValueError,'speech'):
                source.transcribe(audio,3,lambda _:None)

    def test_split_normalization(self):
        video = self.folder/'silent video.mp4'
        audio = self.folder/'audio.m4a'
        dest = self.folder/'full.mp4'
        self.ffmpeg('-f','lavfi','-i','testsrc2=size=160x90:rate=24','-t','5','-c:v','libx264',video)
        with self.assertRaisesRegex(ValueError,'no audio'):
            source.normalize(video,None,dest)
        for seconds in ('4','6','8'):
            with self.subTest(seconds=seconds):
                self.ffmpeg('-y','-f','lavfi','-i','sine=frequency=331','-t',seconds,'-c:a','aac',audio)
                if seconds == '8':
                    with self.assertRaisesRegex(ValueError,'two seconds'):
                        source.normalize(video,audio,dest)
                else:
                    self.assertAlmostEqual(source.normalize(video,audio,dest),5,delta=.08)
                    streams,_ = source.probe(dest)
                    self.assertEqual(streams['video']['codec_name'],'h264')
                    self.assertEqual(streams['audio']['channels'],2)
                    self.assertAlmostEqual(float(streams['audio']['duration']),5,delta=.08)

    @unittest.skipUnless((ROOT/'src.mp4').exists(), 'Optional local speech sample absent')
    def test_local_english_transcription(self):
        sample = self.folder/'speech.mp4'
        self.ffmpeg('-ss','190.55','-i',ROOT/'src.mp4','-t','6','-c','copy',sample)
        ticks=[]
        words = source.transcribe(sample,6,ticks.append)
        self.assertGreaterEqual(len(words),8)
        self.assertIn('rep',' '.join(w['text'] for w in words).lower())
        self.assertTrue(all(0 <= w['start'] <= w['end'] <= 6 for w in words))
        self.assertTrue(ticks and ticks==sorted(ticks))
        json.dumps(words)
