"""Offline speech-following tests using generated grayscale patches and audio."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import av
import numpy as np
from PIL import Image

from studio import camera, projects, render, shots, source, visuals


def discussion(n=30, *, muted=False, simultaneous=False):
    # Two stationary boxes. Only their lower central patches change intensity.
    faces = [(54,33,40,48),(222,33,40,48)]
    samples = []
    for i in range(n):
        frame = np.full((180,320),96,np.uint8)
        for index,(x,y,bw,bh) in enumerate(faces):
            frame[y:y+bh,x:x+bw] = 138
            if simultaneous or index==int(i>=n/2):
                frame[y+29:y+42,x+10:x+30] = 36 if i%2 else 234
        samples.append((i/6,frame,0. if muted else 1.,faces))
    return samples


def wide(**extra):
    return dict(start=0.,end=5.,reason='wide',framing='fit',focus=None,**extra)


class SpeakerCameraTests(TestCase):
    def test_turns_respond_to_the_speaking_mouth_and_audio_together(self):
        samples = discussion()
        path = camera._trajectory(samples,wide(),'standard',True,True)
        self.assertEqual(len(path),30)
        self.assertEqual(sum(bool(p[5]) for p in path),1)
        change = next(p for p in path if p[5])
        self.assertLess(camera.box_at(path,change[0]-.001)[0],.2)
        self.assertGreater(camera.box_at(path,change[0])[0],.5)
        self.assertLess(min(p[4] for p in path),.98)
        self.assertGreaterEqual(min(p[4] for p in path),1/1.065-.00001)
        for _,x,y,w,h,_ in path:
            self.assertGreaterEqual(min(x,y),0.)
            self.assertLessEqual(max(x+w,y+h),1.000001)
        json.dumps(path,allow_nan=False)
        self.assertEqual(camera._trajectory(discussion(muted=True),wide(),'standard',True,True),[])
        self.assertEqual(camera._trajectory(discussion(simultaneous=True),wide(),'standard',True,True),[])

    def test_quick_reaction_and_constant_face_do_not_steer_the_camera(self):
        samples = discussion()
        self.assertEqual(camera._speakers([(t,samples[0][1],v,f) for t,im,v,f in samples]),[])
        scores = np.zeros((2,30))
        scores[0,:] = 10
        scores[1,13:15] = 25
        points = [np.ones((30,4))*x for x in (.25,.75)]
        result = camera._turns(scores,points)
        self.assertTrue(result)
        self.assertTrue(all(p[0]==.25 and not swap for p,swap,_ in result))

    def test_zoom_only_preserves_original_wide_composition(self):
        base = dict(shots=[wide()])
        with patch.object(camera,'_observations',return_value=discussion()):
            shot = camera.apply('example',base,'podcast',False,True)['shots'][0]
        self.assertTrue(shot['wide_zoom'])
        self.assertNotIn('camera',base['shots'][0])
        for _,x,y,w,h,switch in shot['camera']:
            self.assertAlmostEqual(x+w/2,.5,places=5)
            self.assertEqual(w,h)
            self.assertFalse(switch)
        layout = visuals.Layout('podcast','auto',render._timeline([dict(start=0,end=5)],5),[shot])
        frame = Image.new('RGB',(320,180),'red')
        self.assertEqual(layout.pane(frame,12).size,(1080,608))

    def test_protect_stacks_manual_crops_graphics_and_fallback(self):
        scan = dict(shots=[wide(split=.4),wide(split_reason='uncertain'),dict(wide(),reason='text')])
        with patch.object(camera,'_observations') as detect:
            self.assertEqual(camera.apply('example',scan,'standard',True,True),scan)
            for layout in ('fitness','reaction'):
                self.assertEqual(camera.apply('example',scan,layout,True,True),scan)
            camera.apply('example',dict(shots=[wide()]),'standard',False,False)
            detect.assert_not_called()
        with patch.object(camera,'_observations',side_effect=OSError()):
            result = camera.apply('example',dict(shots=[wide()]),'standard',True,False)
            self.assertIn('camera_warning',result)
            self.assertNotIn('camera',result['shots'][0])
        shot = wide(camera=[[0,.55,0,.3164,1,False]])
        timeline = shots.schedule(dict(shots=[shot]),[
            dict(start=0,end=2,framing='left'),dict(start=0,end=2)])
        self.assertNotIn('camera',timeline[0])
        self.assertIs(visuals.auto_shot(timeline,.5),timeline[1])
        frame = Image.new('RGB',(320,180),'blue')
        frame.paste('red',(0,0,160,180))
        self.assertEqual(render.Camera('left').project(frame,shot)[0].getpixel((540,960)),(255,0,0))
        self.assertEqual(render.Camera('auto').project(frame,shot)[0].getpixel((540,960)),(0,0,255))

    def test_detector_transport_and_boolean_validation(self):
        with patch.dict(camera.os.environ,{'SYSTEMROOT':'C:/Windows'}), \
                patch.object(source,'command') as command:
            command.return_value.returncode = 0
            command.return_value.stdout = b'7,8,23,32\r\n\r\n'
            frames = [np.zeros((50,50),np.uint8)]*2
            self.assertEqual(camera._detect(frames),[[(7,8,23,32)],[]])
            self.assertEqual(len(command.call_args.kwargs['input']),5008)
            self.assertEqual(command.call_args.args[0][-1],camera._DETECT)
        with self.assertRaises(ValueError):
            projects.clean_plan({'follow_speaker':'on'},dict(duration=5))
        self.assertEqual(camera.options({'smart_zoom':True,'id':'x'}),{'smart_zoom':True})

    def test_framing_preview_and_render_share_only_the_enabled_path(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        pid,rid = 'a'*16,'b'*16
        folder = root/pid
        folder.mkdir()
        media = folder/'source.mp4'
        media.write_bytes(b'mocked source data')
        cuts = [dict(start=0,end=5)]
        project = dict(id=pid,state='ready',duration=5.,reels=[dict(id=rid,state='review',rev=1,
                       plan=dict(segments=cuts,layout='standard'))])
        options = dict(follow_speaker=True,smart_zoom=True,layout='standard')
        with patch.object(projects,'JOBS',root), patch.object(projects,'load',return_value=project), \
                patch.object(shots,'refined',return_value=dict(shots=[wide()])), \
                patch.object(camera,'_observations',return_value=discussion()) as observations:
            preview = projects.preview_framing(dict(id=pid,rid=rid,rev=1,segments=cuts,**options))
            rendering = projects._scan(media,cuts,options)
            self.assertEqual(preview['shots'][0]['camera'],rendering['shots'][0]['camera'])
            self.assertNotIn('camera',projects._scan(media,cuts,{})['shots'][0])
            self.assertNotIn('camera',projects._scan(media,cuts,dict(options,style_kind='highlights'))['shots'][0])
            observations.assert_called_once()
        self.assertNotIn('follow_speaker',project['reels'][0]['plan'])

    def test_encoded_crop_and_detection_use_source_time(self):
        folder = Path(self.enterContext(TemporaryDirectory()))
        src,out = folder/'source.mp4',folder/'cut.mp4'
        run = source.command([source.FF,'-v','error','-f','lavfi','-i',
            'color=red:s=320x180:r=24,drawbox=x=160:w=160:h=180:c=blue:t=fill',
            '-f','lavfi','-i','sine=frequency=500','-t','3','-c:v','libx264','-c:a','aac',src])
        self.assertEqual(run.returncode,0,run.stderr)
        with patch.object(camera,'_detect',side_effect=lambda frames:[[] for _ in frames]):
            observations = camera._observations(src,[dict(start=1.,end=3.)])
        self.assertTrue(10<=len(observations)<=12)
        self.assertTrue(all(1<=t<3 and volume>0 for t,_,volume,_ in observations))
        path = [[1,0.,0.,.3164,1.,False],[2,.68,0.,.3164,1.,True]]
        plan = dict(segments=[dict(start=1.,end=3.)],hook='',opening='none',takeaway='',
                    framing='auto',_shots=[dict(start=1.,end=3.,camera=path,focus=None)])
        render.render(src,[dict(start=1.1,end=2.8,text='Test')],plan,out)
        with av.open(str(out)) as video:
            colors = [frame.to_image().getpixel((540,700)) for i,frame in enumerate(video.decode(video=0))
                      if i in (10,32)]
        self.assertGreater(colors[0][0],180)
        self.assertGreater(colors[1][2],180)
