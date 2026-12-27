"""Verify draft to export with local test footage, without network or approval side effects."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from studio import projects as db, editor, source, handoff

enqueue = db.enqueue
publish = db.instagram.publish


class StudioWorkflow(unittest.TestCase):
    def test_optional_review_before_first_render(self):
        root=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.multiple(db,DATA=root,JOBS=root/'jobs',INBOX=root/'inbox',
                                         EXPORTS=root/'exports',ARCHIVE=[],active={}))
        jobs=self.enterContext(patch.object(db,'enqueue'))
        self.enterContext(patch.object(editor,'chatgpt_ready',return_value=True))
        self.enterContext(patch.object(db.instagram,'publish',side_effect=AssertionError('No publishing')))
        db.startup()
        sample=db.DATA/'practice.mp4'
        result=source.command([source.FF,'-v','error','-f','lavfi','-i','testsrc2=size=320x180:rate=24',
            '-f','lavfi','-i','sine=frequency=440','-t','4','-c:v','libx264','-c:a','aac',sample])
        self.assertEqual(result.returncode,0,result.stderr)
        pid=db.create(dict(kind='practice',count=1,preview_first=True))
        words=[dict(start=0,end=1.5,text='What casts a shadow?'),
               dict(start=1.6,end=3.8,text='An object blocks the light.')]
        story=dict(title='Shadows',hook='What casts a shadow?',takeaway='An object blocks the light.',score=80,
                   reason='One clear answer.',caption='Light and shade. #Light',sentences=[0,1])
        with patch.object(source,'transcribe',return_value=words), patch.object(editor,'_ask',return_value=[story]), \
                patch.object(db,'encode',side_effect=AssertionError('Preview must not render')):
            db.process(pid,lambda *_:None)
        p=db.load(pid)
        r=p['reels'][0]
        self.assertEqual(r['state'],'planned',r.get('error'))
        self.assertEqual(r['workflow']['renders'],0)
        self.assertEqual(r['story']['opening']['text'],'What casts a shadow?')
        self.assertEqual(r['story']['payoff']['text'],'An object blocks the light.')
        self.assertNotIn('video',r)
        self.assertTrue((db.JOBS/pid/(r['id']+'-1.words.json')).exists())
        key=dict(id=pid,rid=r['id'],rev=1)
        with self.assertRaises(ValueError):
            db.action(dict(key,op='approve',rights=True,publish=True))
        shots=db.preview_framing(dict(key,segments=r['plan']['segments']))['shots']
        self.assertTrue(shots)
        self.assertEqual(shots[0]['start'],r['plan']['segments'][0]['start'])
        jobs.reset_mock()
        db.action(dict(key,op='edit',plan=r['plan']))
        jobs.assert_called_once_with(pid,db.redo,r['id'])
        db.redo(pid,lambda *_:None,r['id'])
        rendered=db.load(pid)['reels'][0]
        self.assertEqual(rendered['state'],'review')
        self.assertEqual(rendered['workflow']['renders'],1)
        self.assertEqual(rendered['rev'],2)
        self.assertEqual(rendered['checks']['framing_version'],2)
        self.assertEqual(rendered['plan']['segments'],r['plan']['segments'])
        self.assertFalse(list(db.EXPORTS.iterdir()))
        db.instagram.publish.assert_not_called()

    def test_link_to_approved_export(self):
        self.enterContext(patch.object(db.instagram, "USERNAME", "example_creator"))
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.multiple(db, DATA=root, JOBS=root/'jobs', INBOX=root/'inbox',
                                           EXPORTS=root/'exports', ARCHIVE=[], active={}))
        self.enterContext(patch.object(db,'enqueue'))
        self.enterContext(patch.object(editor,'chatgpt_ready',return_value=True))
        self.enterContext(patch.object(db.instagram,'publish',side_effect=AssertionError('No publishing')))
        db.startup()

        def offline_video(key, folder):
            self.assertEqual(key,'abcdefghijk')
            path=folder/'input.mp4'
            result=source.command([source.FF, '-v', 'error', '-f', 'lavfi', '-i',
                                   'testsrc2=size=320x180:rate=24','-f','lavfi','-i',
                                   'sine=frequency=330:sample_rate=48000','-t','4',
                                   '-c:v','libx264','-c:a','aac',path])
            self.assertEqual(result.returncode,0,result.stderr)
            return path, 'Light and shade', 'Test Channel'

        words=[dict(start=0,end=1.5,text='What casts a shadow?'),
               dict(start=1.6,end=3.8,text='An object blocks the light.')]
        story=dict(title='Shadows',hook='What casts a shadow?',
                   takeaway='An object blocks the light.',score=80,reason='One clear answer.',
                   caption='Light and shade. #Light',sentences=[0,1])
        self.enterContext(patch.object(source, 'youtube',side_effect=offline_video))
        self.enterContext(patch.object(source, 'transcribe',return_value=words))
        request=self.enterContext(patch.object(editor,'_ask',return_value=[story]))
        pid=db.create(dict(kind='youtube',url='https://youtu.be/abcdefghijk?t=1',
                           authorized=True,focus='Explain shadows',count=1))
        db.process(pid,lambda *args:None)
        p=db.load(pid)
        self.assertEqual(p['state'],'ready')
        request.assert_called_once()
        self.assertIn('Explain shadows',request.call_args.args[0])
        self.assertIn('An object blocks the light.',request.call_args.args[0])
        r=p['reels'][0]
        self.assertEqual(r['state'],'review',r.get('error'))
        self.assertEqual(r['workflow']['renders'],1)
        self.assertIn('Test Channel',r['plan']['caption'])
        self.assertIn('https://www.youtube.com/watch?v=abcdefghijk',r['plan']['caption'])
        self.assertEqual(list(db.EXPORTS.iterdir()),[])
        db.action(dict(id=pid,rid=r['id'],rev=r['rev'],op='approve',rights=True))
        verified=handoff.verify(db.load(pid)['reels'][0]['export'])
        streams,duration=source.probe(verified/'Reel.mp4')
        self.assertLess(duration,60)
        self.assertEqual(streams['audio']['codec_name'],'aac')
        self.assertEqual(streams['video']['height'],1920)
        self.assertTrue((verified/'Cover.jpg').is_file())
        db.instagram.publish.assert_not_called()

        # A later connection alone must not dispatch an earlier, local approval.
        ig=db.instagram
        self.enterContext(patch.object(ig,'_RECEIPTS',root/'publish-receipts'))
        self.enterContext(patch.object(ig,'_config',return_value=('facebook','42','mock','v27.0')))
        self.enterContext(patch('socket.create_connection',side_effect=AssertionError('Offline only')))
        db.startup()
        self.assertEqual(db.load(pid)['reels'][0]['state'],'approved')
        db.instagram.publish.assert_not_called()
        # Make a fresh public approval against a mock destination using this
        # exact generated file. Keep real dispatch, journal, receipt and lookup.
        db.action(dict(id=pid,rid=r['id'],rev=1,op='revoke'))
        queue=[]
        self.enterContext(patch.object(db.posts,'submit',side_effect=queue.append))
        db.enqueue.side_effect=enqueue
        ig.publish.side_effect=publish
        link='https://www.instagram.com/reel/mock123/'
        calls=[]
        def request(host,path,token,**params):
            calls.append(path)
            if 'video' in params:
                self.assertEqual(params['video'].read(),(verified/'Reel.mp4').read_bytes())
                return dict(success=True)
            if path.endswith('/42'):return dict(id='42',username=ig.USERNAME)
            if path.endswith('/media'):
                if 'form' not in params:return dict(data=[])
                self.assertEqual(params['form']['caption'].encode(),(verified/'Caption.txt').read_bytes())
                return dict(id='43')
            if path.endswith('/43'):return dict(status_code='FINISHED')
            if path.endswith('/media_publish'):return dict(id='44')
            if path.endswith('/44'):return dict(id='44',username=ig.USERNAME,permalink=link)
            self.fail('Unexpected delivery operation')
        self.enterContext(patch.object(ig,'_request',side_effect=request))
        data=dict(id=pid,rid=r['id'],rev=2,op='approve',rights=True,publish=True,
                  target=ig.USERNAME,digest=r['digest'])
        db.action(data)
        self.assertEqual(len(queue),1)
        queue.pop()()
        final=db.load(pid)['reels'][0]
        self.assertEqual(final['state'],'published',final.get('error'))
        self.assertEqual(final['permalink'],link)
        with self.assertRaises(ValueError):
            db.action(data)
        self.assertEqual(sum(url.endswith('/media_publish') for url in calls),1)
