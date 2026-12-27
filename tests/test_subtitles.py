"""Local-only regression cases for timing, reviewed translations and approval isolation."""
from copy import deepcopy

from studio import projects as db, server, subtitles
from studio.render import _phrases, _timeline

if __package__:
    from .test_projects import Workspace
else:
    from test_projects import Workspace


class SubtitleReview(Workspace):
    def test_authoritative_correction_retains_timing_and_other_cuts(self):
        words=[dict(start=i,end=i+1,text=t) for i,t in enumerate(
            'what to show and what to show today'.split())]
        original=deepcopy(words)
        edits=[dict(start=4,end=7,text='what NOT to show')]
        self.act('edit',plan=dict(self.plan,subtitle_edits=edits))
        self.assertEqual(self.draft()['state'],'rendering')
        updated=subtitles.apply(words,self.draft()['plan'])
        track=updated['subtitle_words']
        self.assertEqual(words,original)
        self.assertEqual(' '.join(w['text'] for w in track),'what to show and what NOT to show today')
        self.assertEqual(track[4]['start'],4)
        self.assertEqual(track[-2]['end'],7)
        self.assertEqual(track[-1],words[-1])
        cuts=_timeline([dict(start=4,end=8),dict(start=0,end=4)],8)
        groups=_phrases(cuts,track)
        self.assertEqual(' '.join(w[2] for g in groups for w in g),
                         'what NOT to show today what to show and')
        self.assertLess(groups[0][0][0],.01)
        self.assertTrue(all(0<=w[0]<w[1]<=8 for g in groups for w in g))

    def test_missing_translation_can_be_inserted_inside_a_timing_gap(self):
        before=dict(text='Why?',start=36.62,end=36.86)
        after=dict(text='I',start=37.97,end=38.2)
        edits=[dict(start=37.10,end=37.95,text="I'd had enough.")]
        result=subtitles.apply([before,after],dict(subtitle_edits=edits))['subtitle_words']
        self.assertEqual([w['text'] for w in result],['Why?', "I'd",'had','enough.','I'])
        self.assertEqual(result[1]['start'],37.10)
        self.assertEqual(result[-2]['end'],37.95)

    def test_corroborate_a_title_before_expanding_a_name(self):
        words=[dict(start=i,end=i+1,text=t) for i,t in enumerate('Shark Tank then shaktang.'.split())]
        self.assertEqual(subtitles.normalize(words,'Something else'),words)
        self.assertEqual(subtitles.normalize(words[2:],'Shark Tank'),words[2:])
        track=subtitles.normalize(words,"Shark Tank India")
        self.assertEqual([w['text'] for w in track[-2:]],['Shark','Tank.'])
        self.assertEqual(track[-1]['start'],track[-2]['end'])
        self.assertTrue(track[-1]['corrected'])
        self.assertEqual(words[-1]['text'],'shaktang.')

    def test_validation_is_atomic(self):
        span=dict(start=2,end=3,text="test")
        for change in (dict(subtitle_edits=[span,span]),dict(embedded_ranges=[dict(start=-1,end=1)]),
                       dict(subtitle_edits=[dict(span,text='  ')]),dict(cover_subtitles='false'),
                       dict(subtitle_edits=[dict(span,end=float('nan'))])):
            with self.assertRaises(ValueError):
                self.act('edit',plan=dict(self.plan,**change))
            self.assertEqual(self.draft(),self.record)

    def test_caption_only_edit_and_explicit_rerender(self):
        plan=dict(self.plan,caption="A fresh caption",embedded_ranges=None,subtitle_edits=[],
                  cover_subtitles=False)
        self.act('edit',plan=plan)
        self.assertEqual(self.draft()['state'],'review')
        self.enqueue.assert_not_called()
        self.act('edit',rev=2,plan=plan,rerender=True)
        self.assertEqual(self.draft()['state'],'rendering')
        self.enqueue.assert_called_once_with(self.pid,db.redo,self.rid)

    def test_second_server_cannot_recover_an_active_queue(self):
        with server.studio_instance():
            with self.assertRaises(RuntimeError),server.studio_instance():
                self.fail('Second instance entered.')
        with server.studio_instance():
            self.assertFalse(db.active)

    def test_new_project_language_selection(self):
        data=dict(kind='youtube',url='https://youtu.be/abcdefghijk',authorized=True)
        with self.assertRaises(ValueError):
            db.create(dict(data,language='invalid'))
        pid=db.create(dict(data,language='hi'))
        self.assertEqual(db.load(pid)['language'],'hi')
        self.assertEqual(db.load(db.create(data))['language'],'auto')
