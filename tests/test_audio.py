"""Offline audio tests. No external media, model, or accounts required."""
from pathlib import Path
import tempfile
import unittest

import numpy as np

from studio import render, source


class AudioTests(unittest.TestCase):
    def setUp(self):
        root = source.ROOT / '.studio' / 'renderer-test'
        root.mkdir(parents=True, exist_ok=True)
        tmp = tempfile.TemporaryDirectory(dir=root)
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.sr = render.SR
        self.t = np.arange(4*self.sr)/self.sr
        self.src = self.folder/'stereo.wav'

    def track(self, data):
        p = source.command([render.FFMPEG, '-v','error',*render._PCM,'-c:a','pcm_f32le',self.src],
                           input=data.astype('<f4').tobytes())
        self.assertEqual(p.returncode,0,p.stderr)

    def test_framing_changes_are_sample_continuous(self):
        tone = .07*np.sin(2*np.pi*441*self.t)
        data = np.array([tone,tone*.5],dtype='<f4').T
        self.track(data)
        cuts = render._timeline([dict(start=0,end=1.02),
                                 dict(start=1.02,end=2,framing='panel')],4)
        mixed = render._mix(self.src,cuts,3*render.FPS)
        self.assertTrue(np.array_equal(mixed[1000:90000],data[1000:90000]))
        self.assertFalse(mixed[2*self.sr:].any())
        self.assertEqual(mixed[0,0],0.)
        self.assertEqual(mixed[2*self.sr-1,0],0.)

    def test_cuts_do_not_insert_frame_rounding_silence(self):
        self.track(np.full((4*self.sr,2),.1))
        cuts = render._timeline([dict(start=2,end=3.03),dict(start=0,end=1.)],4)
        mixed = render._mix(self.src,cuts,cuts[-1].stop)
        boundary = round(1.03*self.sr)
        self.assertEqual(mixed[boundary,0],0.)
        self.assertGreater(mixed[boundary+25,0],0.)
        self.assertGreater(mixed[boundary-25,0],0.)

    def test_loudness_peak_and_sync_after_aac(self):
        # An isolated left-channel transient must not clip or change stereo timing.
        t = self.t
        a = .06*np.sin(2*np.pi*(330+t*55)*t)
        b = .06*np.sin(2*np.pi*(510+t*85)*t)
        data = np.column_stack([a,b])
        data[2*self.sr,0] = .99
        self.track(data)
        dest = self.folder/'mix.m4a'
        cuts = render._timeline([dict(start=0,end=4)],4)
        render._audio(self.src,cuts,cuts[-1].stop,dest)
        loudness,peak,_ = render._meter(['-i',dest])
        self.assertLessEqual(peak,-1.)
        self.assertAlmostEqual(loudness,-16.,delta=1.2)
        raw = source.command([render.FFMPEG,'-v','error','-i',dest,'-f','f32le','-'])
        sound = np.frombuffer(raw.stdout,'<f4').reshape(-1,2)
        self.assertLess(np.abs(sound).max(),1.)
        for offset in (self.sr,3*self.sr):
            span = slice(offset,offset+self.sr//2)
            for channel in range(2):
                self.assertGreater(np.corrcoef(data[span,channel],sound[span,channel])[0,1],.99)

    def test_reject_silence(self):
        self.track(np.zeros((4*self.sr,2)))
        with self.assertRaisesRegex(ValueError,'audible'):
            render._mix(self.src,render._timeline([dict(start=0,end=4)],4),4*render.FPS)
