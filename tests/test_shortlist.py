"""Offline shortlist, timing guard and workflow accounting checks."""
from copy import deepcopy
from unittest.mock import patch
import unittest

if __package__:
    from .test_projects import Workspace
else:
    from test_projects import Workspace

from studio import editor, projects as db, server


def transcript(text):
    return [dict(start=i, end=i+1, text=word) for i,word in enumerate(text.split())]


def cut(a,b):
    return dict(start=a,end=b)


class StoryDecisions(unittest.TestCase):
    def test_quotes_use_edit_order_and_true_source_neighbors(self):
        words=transcript("Before. First answer. Between. Second answer. After.")
        story=editor.story_preview(words,[cut(4,5),cut(5,6),cut(1,3)])
        self.assertEqual(story["seconds"],4)
        self.assertEqual(story["opening"],dict(start=4,end=6,text="Second answer."))
        self.assertEqual(story["payoff"],dict(start=1,end=3,text="First answer."))
        self.assertEqual(story["before"]["text"],"Between.")
        self.assertEqual(story["after"]["text"],"Between.")
        story=editor.story_preview(words,[cut(0,7)])
        self.assertIsNone(story["before"])
        self.assertIsNone(story["after"])
        self.assertEqual(story["opening"]["text"],"Before.")
        self.assertEqual(story["payoff"]["text"],"After.")

    def test_hindi_sentences_and_negatives_survive_word_trimming(self):
        words=transcript("कल। आज।")
        s=editor.story_preview(words,[cut(0,2)])
        self.assertEqual((s['opening']['text'],s['payoff']['text']),("कल।","आज।"))
        for text in ("नहीं यह सही है।","Nahi ye sahi hai."):
            with self.assertRaisesRegex(ValueError,'qualification'):
                editor.check_story_edit(transcript(text),[cut(1,4)],[],[])

    def test_follow_up_and_negation_are_preserved(self):
        cases=[
            ("A surprising result. That's not true.",[cut(0,3)],"correction"),
            ("A surprising result. That's not true.",[cut(0,4)],"correction"),
            ("This is not accurate.",[cut(3,4)],"qualification"),
            ("Could it work? It could.",[cut(0,3)],"complete ending"),
            ("First line. The pilot worked.",[cut(0,4)],"complete ending"),
            ("Our goal... ...a new home.",[cut(2,5)],"thought"),
            ("Okay. Please subscribe.",[cut(1,3)],"eligible"),
            ("A single thought.",[cut(.5,3)],"spoken word"),
            ("A much longer answer.",[cut(0,1),cut(2,4)],"together"),
        ]
        for text,parts,why in cases:
            with self.subTest(text=text,parts=parts), self.assertRaisesRegex(ValueError,why):
                editor.check_story_edit(transcript(text),parts,[],[])
        # Camera changes may still land within a word, since the audio is continuous.
        editor.check_story_edit(transcript("One complete thought."),[cut(0,.45),cut(.45,3)],[cut(0,3)],[])
        editor.check_story_edit(transcript("Actually we arrived."),[cut(1,3)],[cut(0,3)],[])
        with self.assertRaisesRegex(ValueError,"order"):
            editor.check_story_edit(transcript("Setup. Payoff."),[cut(1,2),cut(0,1)],[],[],chronological=True)


class Shortlist(Workspace):
    def setUp(self):
        super().setUp()
        self.project.update(preview_first=True,workflow_version=1)
        self.record.update(state='planned',workflow=dict(renders=0,rejections=0))
        self.record.pop('video')
        self.plan['segments']=[cut(1,7)]
        self.second=db.uid()
        self.project['reels'].append(dict(id=self.second,state='planned',rev=1,
            plan=dict(self.plan,segments=[cut(8,10)])))
        self.words=transcript("Earlier. Actually we arrived. We went home. Afterwards. Another story.")
        db.write(db.JOBS/self.pid/'words.json',self.words)
        db.save(self.project)

    def render(self,selected):
        db.action(dict(id=self.pid,op='render_selected',selected=selected))

    def test_save_without_render_preserves_metadata_and_checks_overlaps(self):
        self.assertTrue(server.asset('/shortlist.js').is_file())
        self.assertTrue(server.asset('/shortlist.css').is_file())
        original=deepcopy(self.project)
        for op in ('save_story','edit'):
            for parts in ([cut(1,9)],[cut(1,5),cut(3,7)]):
                with self.assertRaisesRegex(ValueError,'overlaps'):
                    self.act(op,plan=dict(self.plan,segments=parts))
                self.assertEqual(db.load(self.pid),original)
        self.act('save_story',plan=dict(self.plan,segments=[cut(2,7)],hook='Where did we go?'))
        draft=self.draft()
        self.assertEqual((draft['rev'],draft['state']),(2,'planned'))
        self.assertEqual(draft['story']['opening']['text'],'we arrived.')
        self.assertEqual(draft['story']['payoff']['text'],'We went home.')
        self.assertEqual(draft['plan']['hook'],'Where did we go?')
        self.assertEqual(db.read(db.JOBS/self.pid/'words.json'),self.words)
        self.enqueue.assert_not_called()

    def test_language_switch_and_trim_use_preview_word_times(self):
        folder=db.JOBS/self.pid
        original=[dict(start=1,end=1.5,text="कल।"),dict(start=1.5,end=3,text="आज।")]
        db.write(folder/'original.json',original)
        # 1.5s is a valid boundary only in the original language.
        self.act('save_story',plan=dict(self.plan,caption_language='hi',
                                        follow_speaker=True,smart_zoom=True,segments=[cut(1.5,3)]))
        draft=self.draft()
        self.assertEqual(draft['story']['opening']['text'],'आज।')
        self.assertTrue(draft['plan']['follow_speaker'] and draft['plan']['smart_zoom'])
        self.assertEqual(db.read(folder/draft['track'].split('/')[-1])[1]['text'],'आज।')
        self.assertEqual(db.read(folder/'words.json'),self.words)
        self.enqueue.assert_not_called()

    def test_skip_and_restore_are_revision_checked_without_render_or_approval(self):
        for reason in ('',False,'invalid'):
            with self.assertRaises(ValueError):
                self.act('skip',reason=reason)
        self.act('skip',reason='opening')
        self.assertEqual(self.draft()['state'],'skipped')
        with self.assertRaises(ValueError):
            self.act('restore')
        with self.assertRaises(ValueError):
            self.act('approve',rev=2,rights=True)
        with self.assertRaises(ValueError):
            self.render([dict(rid=self.rid,rev=2)])
        self.act('restore',rev=2)
        self.assertEqual((self.draft()['state'],self.draft()['rev']),('planned',3))
        self.assertEqual(self.draft()['workflow'],dict(renders=0,rejections=1,rejection_reason='opening'))
        self.enqueue.assert_not_called()
        self.assertFalse(list(db.EXPORTS.iterdir()))

    def test_atomic_selection_and_rollback(self):
        valid=dict(rid=self.rid,rev=1)
        for rows in (None,[],[valid,valid],[valid,dict(rid=self.second,rev=2)],
                     [dict(valid,rev=True)],[valid,dict(rid=db.uid(),rev=1)]):
            with self.assertRaises(ValueError):
                self.render(rows)
            self.assertEqual(db.load(self.pid),self.project)
        self.enqueue.assert_not_called()
        self.enqueue.side_effect=RuntimeError('queue stopped')
        with self.assertRaisesRegex(ValueError,'Could not start'):
            self.render([valid])
        self.assertEqual(self.draft()['state'],'planned')
        self.assertEqual(self.draft()['rev'],1)

    def test_only_selected_stories_render_even_with_prior_failed_draft(self):
        third=dict(id=db.uid(),plan=deepcopy(self.plan),state='failed',rev=1)
        self.project['reels'].append(third)
        db.save(self.project)
        self.render([dict(rid=self.rid,rev=1)])
        self.enqueue.assert_called_once_with(self.pid,db.render_selected)
        def fake(p,r,words,step):
            self.assertEqual(r['id'],self.rid)
            self.assertEqual(r['rev'],2)
            self.assertEqual(r['plan']['segments'],self.plan['segments'])
            self.assertEqual(words,self.words)
            r.update(state='review')
            step(1)
        with patch.object(db,'encode',side_effect=fake) as encode:
            db.render_selected(self.pid,lambda *_:None)
            encode.assert_called_once()
        self.assertEqual([r['state'] for r in db.load(self.pid)['reels']],['review','planned','failed'])
        db.instagram.publish.assert_not_called()

    def test_action_mode_needs_no_speech_or_track(self):
        self.project['action_mode']=True
        db.save(self.project)
        (db.JOBS/self.pid/'words.json').unlink()
        self.act('save_story',plan=dict(self.plan,segments=[cut(.5,6)]))
        self.assertIsNone(self.draft()['story']['opening'])
        with self.assertRaisesRegex(ValueError,'overlaps'):
            self.act('save_story',rev=2,plan=dict(self.plan,segments=[cut(.5,9)]))
        self.render([dict(rid=self.rid,rev=2),dict(rid=self.second,rev=1)])
        def fake(p,r,words,step):
            self.assertEqual(words,[])
            if r['id']==self.rid:
                raise ValueError('video failure')
            r.update(state='review')
        with patch.object(db,'encode',side_effect=fake),patch.object(db.traceback,'print_exc'):
            db.render_selected(self.pid,lambda *_:None)
        self.assertEqual([r['state'] for r in db.load(self.pid)['reels']],['failed','review'])

    def test_approval_time_survives_reapproval(self):
        self.record.update(state='review',video=self.url)
        db.save(self.project)
        self.act('skip',reason='captions')
        self.act('restore',rev=2)
        self.assertEqual(self.draft()['state'],'review')
        self.act('approve',rev=3,rights=True)
        first=self.draft()['approved']
        self.assertEqual(self.draft()['workflow']['first_approved'],first)
        self.act('revoke',rev=3)
        self.act('approve',rev=4,rights=True)
        self.assertEqual(self.draft()['workflow']['first_approved'],first)
        self.enqueue.assert_not_called()
