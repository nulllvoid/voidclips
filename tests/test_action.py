"""Action selection uses the original audio and synthetic test footage only."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from studio import action, projects as db, editor, source


class ActionTests(unittest.TestCase):
    def test_prioritize_requested_signals_without_repeating_the_same_moment(self):
        def moment(t, **scores):
            return dict(dict(time=t, motion=0, sound=0, scene=0, edge=0), **scores)
        rows=[moment(1, motion=1), moment(2, motion=.9), moment(35, sound=.8), moment(75,scene=.85)]
        result=action.rank(rows,"reveal and crowd reaction",80,4)
        self.assertEqual([r["time"] for a,b,r in result],[75,35,1])
        self.assertTrue(all(0<=a<=r["time"]<=b<=80 for a,b,r in result))
        self.assertEqual(action.rank(rows,"movement",80,1)[0][2]["time"],1)
        with self.assertRaises(ValueError):
            action.plans(dict(duration=10,events=[]),"",1)

    def test_local_action_render_does_not_need_transcription_or_remote_planning(self):
        root=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.multiple(db,DATA=root,JOBS=root/'jobs',INBOX=root/'inbox',
                                         EXPORTS=root/'exports',ARCHIVE=[],active={}))
        self.enterContext(patch.object(db,'enqueue'))
        for module,name in [(editor,'chatgpt_ready'),(editor,'_ask'),(source,'transcribe'),(db.instagram,'publish')]:
            self.enterContext(patch.object(module,name,side_effect=AssertionError(name)))
        db.startup()
        sample=db.DATA/'practice.mp4'
        result=source.command([source.FF,'-v','error','-f','lavfi','-i','testsrc2=size=320x180:rate=24',
            '-f','lavfi','-i','sine=frequency=440','-t','4','-c:v','libx264','-c:a','aac',sample])
        self.assertEqual(result.returncode,0,result.stderr)
        pid=db.create(dict(kind='practice',count=1,action_mode=True,share_frames=True))
        db.process(pid,lambda *_:None)
        p=db.load(pid)
        self.assertFalse(p.get('share_frames'))
        r=p['reels'][0]
        self.assertEqual(r['state'],'review',r.get('error'))
        self.assertEqual(r['checks']['words'],0)
        self.assertEqual(r['render_info']['language'],'none')
        self.assertEqual(r['render_info']['framing'],['Fit'])
        self.assertEqual(r['plan']['framing'],'fit')
        self.assertGreater(r['checks']['mix_match'],.82)
        request=dict(id=pid,rid=r['id'],rev=1,focus='reveal')
        self.assertEqual(action.find(request)['matches'],[])
        with self.assertRaises(ValueError):
            action.find(dict(request,rev=0))
        self.assertEqual(db.load(pid),p)
        self.assertFalse(list(db.EXPORTS.iterdir()))
