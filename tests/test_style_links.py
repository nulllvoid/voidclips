"""Never contact a social service during reference tests."""
import json
from types import SimpleNamespace
from unittest.mock import patch

from studio import projects as db, reference, style_links as links, styles
if __package__:
    from .test_projects import Workspace
else:
    from test_projects import Workspace


class StyleLinks(Workspace):
    def setUp(self):
        super().setUp()
        self.link='https://www.instagram.com/reel/Abc-12_/'
        self.info=dict(duration=32.0,cuts=11,pace='fast',median_shot=1.8,caption_band='lower')
        self.stream=dict(vcodec='avc1',acodec='none',url='https://scontent-xyz.cdninstagram.com/file.mp4?token=ephemeral',protocol='https',duration=32)
        self.probe=self.enterContext(patch.object(links.source,'command'))
        self.net=self.enterContext(patch.object(links.instagram,'_PublicHTTPS'))
        self.analyze=self.enterContext(patch.object(reference,'analyze',return_value=self.info))
        self.enterContext(patch('socket.create_connection',side_effect=AssertionError('Unexpected network')))
        self.reply()

    def reply(self,**changes):
        self.probe.return_value=SimpleNamespace(returncode=0, stdout=json.dumps({**self.stream,**changes}).encode())
        response=self.net.return_value.getresponse.return_value
        response.status=200
        response.getheader.side_effect=lambda key,_:{'Content-Type':'video/mp4','Content-Length':'6'}[key]
        response.read.side_effect=[b'visual',b'']
        return response

    def test_normalize_links_and_drop_tracking(self):
        for base in ('https://instagram.com/reels/', 'https://www.instagram.com/example_creator/reel/',
                     'https://m.instagram.com/reel/', 'https://www.instagram.com/p/'):
            self.assertEqual(links.canonical(base+'Abc-12_/?igsh=tracking#q'),self.link)
        for url in ('http://www.instagram.com/reel/abc','https://instagram.com.other/reel/abc/',
                    'https://name@instagram.com/reel/abc','https://instagram.com:9000/reel/abc',
                    'https://www.instagram.com/reel/%2fsecret', 'file:///video.mp4',self.link+'../a'):
            with self.assertRaises(ValueError):links.from_link(url)
        self.probe.assert_not_called()

    def test_local_record_has_priority(self):
        self.record.update(state='published',permalink=self.link.replace('/reel','/example_creator/reel'))
        db.save(self.project)
        result=links.from_link(self.link+'?igsh=secret')
        self.assertEqual(result,(self.info,'local'))
        self.analyze.assert_called_once_with(self.video)
        self.probe.assert_not_called()
        self.net.assert_not_called()

    def test_only_silent_track_analyzed_and_temporary_file_removed(self):
        checked=[]
        def analyze(path):
            self.assertEqual(path.read_bytes(),b'visual')
            checked.append(path)
            return self.info
        self.analyze.side_effect=analyze
        entry=styles.action(dict(op='reference',kind='meme',url=self.link+'?igsh=secret'))['entries'][0]
        self.assertEqual(entry['origin'],'public')
        self.assertFalse(entry['remember'])
        self.assertTrue(entry['usable'])
        self.assertEqual(entry['settings'],dict(pace='fast',caption_band='lower'))
        self.assertFalse(checked[0].exists())
        command=self.probe.call_args.args[0]
        for flag in ('--no-cookies','--no-cookies-from-browser','--no-plugin-dirs','--simulate'):
            self.assertIn(flag,command)
        self.assertIn('[acodec=none]',command[command.index('-f')+1])
        self.assertEqual(command[-1],self.link)
        self.net.return_value.request.assert_called_once_with('GET','/file.mp4?token=ephemeral')
        self.assertNotIn('ephemeral',(db.DATA/'style-library.json').read_text('utf8'))
        self.assertEqual(db.load(self.pid),self.project)
        self.enqueue.assert_not_called()

    def test_reject_audio_or_unexpected_hosts(self):
        for changes in (dict(acodec='aac'),dict(acodec=None),dict(protocol='m3u8_native'),
                        dict(duration=220),dict(url='http://a.fbcdn.net/file'),
                        dict(url='https://x.cdninstagram.com.fake.example/post.mp4'),
                        dict(url='https://user@server.fbcdn.net/post.mp4'),
                        dict(url='https://127.0.0.1/file'),dict(url='https://127.0.0.1:8731/')):
            self.reply(**changes)
            with self.assertRaisesRegex(ValueError,'public video-only'):
                links.from_link(self.link)
        self.net.assert_not_called()
        self.analyze.assert_not_called()

    def test_no_redirect_and_no_raw_response_leak(self):
        response=self.reply()
        response.status=302
        with self.assertRaisesRegex(ValueError,'public video-only'):
            links.from_link(self.link)
        response.read.assert_not_called()
        self.analyze.assert_not_called()

    def test_unavailable_can_use_note_but_no_fake_metrics(self):
        self.probe.return_value=SimpleNamespace(returncode=1,stdout=b'private')
        data=dict(op='reference',kind='podcast',url=self.link)
        entry=styles.action(data)['entries'][0]
        self.assertFalse(entry['usable'])
        self.assertEqual(entry['origin'],'link')
        self.assertIsNone(entry['metrics'])
        with self.assertRaises(ValueError):styles.request(dict(style_reference=entry['id']))
        updated=styles.action(dict(data,note='Keep both speakers visible.'))
        self.assertEqual(len(updated['entries']),1)
        self.assertTrue(updated['entries'][0]['usable'])
        self.assertIsNone(updated['entries'][0]['metrics'])
        self.assertEqual(updated['profiles']['podcast']['example_count'],0)
        self.net.assert_not_called()

    def test_share_token_never_treated_as_a_shortcode(self):
        result=styles.action(dict(op='reference',kind='meme',url='https://instagram.com/share/reel/Abc-12_/?igsh=x'))
        self.assertFalse(result['entries'][0]['usable'])
        self.probe.assert_not_called()

    def test_share_redirect_must_resolve_to_a_real_instagram_reel(self):
        share='https://www.instagram.com/share/reel/token123/'
        response=self.net.return_value.getresponse.return_value
        response.status=302
        response.getheader.side_effect=None
        response.getheader.return_value='https://thirdparty.invalid/reel/video/'
        with self.assertRaises(ValueError):links.from_link(share)
        self.probe.assert_not_called()
        response.getheader.return_value='/reel/Abc-12_/?igsh=private'
        self.record.update(state='published',permalink=self.link)
        db.save(self.project)
        result=links.from_link(share)
        self.assertEqual(result,(self.info,'local'))
        self.probe.assert_not_called()

    def test_local_upload_discarded_even_on_decode_error(self):
        tag=db.uid()
        file=db.INBOX/tag
        file.write_bytes(b'invalid')
        self.analyze.side_effect=ValueError('bad video')
        with self.assertRaisesRegex(ValueError,'bad video'):
            styles.action(dict(op='reference',kind='podcast',file=tag,authorized=True))
        self.assertFalse(file.exists())
        self.assertEqual(styles.snapshot()['entries'],[])
        self.probe.assert_not_called()
