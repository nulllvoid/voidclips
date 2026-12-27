"""Offline checks for local caption tracks, correction history and Hindi shaping."""
from copy import deepcopy
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from studio import indic, languages, projects as db, render, server, source, subtitles

if __package__:
    from .test_projects import Workspace
else:
    from test_projects import Workspace


def words(text):
    return [dict(start=i*.4,end=(i+1)*.4,text=token) for i,token in enumerate(text.split())]


class LanguageTests(Workspace):
    def test_original_source_decode_and_english_plan_keep_separate_clocks(self):
        original=[]
        def response(line):
            tokens=[SimpleNamespace(start=t['start'],end=t['end'],probability=.95,word=t['text'])
                    for t in words(line)]
            return [SimpleNamespace(words=tokens,end=tokens[-1].end)], SimpleNamespace(language='hi')
        def extract(args):
            Path(args[-1]).write_bytes(b'\x00'*800)
            return SimpleNamespace(returncode=0)
        with patch.object(source,'command',side_effect=extract),patch('faster_whisper.WhisperModel') as model:
            decode=model.return_value.transcribe
            decode.side_effect=[response('I will not pay five hundred rupees today.'),
                                response('मैं आज ₹५०० नहीं दूंगा।')]
            ticks=[]
            english=source.transcribe(self.video,5,ticks.append,original=original)
            self.assertEqual([c.kwargs['task'] for c in decode.call_args_list],['translate','transcribe'])
            self.assertEqual(decode.call_args.kwargs['language'],'hi')
            self.assertTrue(model.call_args.kwargs['local_files_only'])
            self.assertEqual(ticks,sorted(ticks))
            self.assertEqual(ticks[-1],1.)
            self.assertEqual(english[2]['text'],'not')
            self.assertEqual(original[2]['text'],'₹५००')
            self.assertNotEqual(english[-1]['end'],original[-1]['end'])

    def test_roman_spellings_in_mixed_speech_preserve_negatives_and_amounts(self):
        self.assertEqual(languages.roman('शिवम ने ₹५०० नहीं दिए।'),
                         'shivam ne ₹500 nahi diye.')
        self.assertEqual(languages.roman('आपने Shark टैंक के लिए क्या किया?'),
                         'aapne Shark Tank ke liye kya kiya?')

    def test_names_do_not_change_numbers_or_negatives(self):
        for bad in ['no = yes','नहीं = जी','nahi = hai','Two = One','लाख = चीज',
                    'Apple = ३','Shivam = 100','a = b\nA = c','a=b=c','a =  ']:
            with self.subTest(bad=bad),self.assertRaises(ValueError):languages.glossary(bad)
        self.assertEqual(languages.roman('मैं शिवम हूँ। ₹५,००० नहीं, 42% discount!'),
                         'main shivam hoon. ₹5,000 nahi, 42% discount!')
        track=words('Shivum Shaw, वो २० रुपये नहीं है।')
        before=deepcopy(track)
        plan=dict(caption_language='roman',glossary='Shivum = Shivam\nShivum Shaw = Shivam Shah')
        shown=languages.display(track,plan)
        self.assertEqual(' '.join(w['text'] for w in shown),'Shivam Shah, woh 20 rupaye nahi hai.')
        self.assertEqual(shown[3]['review_reason'],'Check number')
        self.assertEqual(shown[5]['review_reason'],'Check negative')
        self.assertEqual([(w['start'],w['end']) for w in shown],[(w['start'],w['end']) for w in track])
        self.assertEqual(track,before)
        # A timed correction takes precedence, even when a name was substituted.
        plan.update(subtitle_edits=[dict(start=0,end=.8,text='Shiva')])
        corrected=subtitles.apply(shown,plan)['subtitle_words']
        self.assertEqual(corrected[0]['text'],'Shiva')
        self.assertAlmostEqual(corrected[0]['end'],.8)
        self.assertEqual(shown[0]['text'],'Shivam')

    def test_language_switch_uses_local_artifacts_and_never_saves_or_posts(self):
        base=words('I will not pay 500 dollars for this.')
        hindi=words('मैं इसके लिए ५०० नहीं दूंगा।')
        folder=self.video.parent
        db.write(folder/'words.json',base)
        db.write(folder/'original.json',hindi)
        self.plan.update(caption_language='roman')
        displayed=db._display_track(self.project,self.record,base)
        self.assertEqual(displayed[0]['text'],'main')
        self.assertEqual(db.read(folder/Path(self.record['track']).name),displayed)
        db.save(self.project)
        query=dict(id=self.pid,rid=self.rid,rev=1)
        with patch.object(source,'transcribe',side_effect=AssertionError('Cache should be used')):
            self.assertEqual(db.preview_captions(dict(query,caption_language='en'))['words'],base)
            self.assertEqual(db.preview_captions(dict(query,caption_language='hi'))['words'][0]['text'],'मैं')
        with self.assertRaises(ValueError):db.preview_captions(dict(query,rev=2))
        with self.assertRaises(ValueError):db.preview_captions(dict(query,caption_language='invalid'))
        with self.assertRaises(FileNotFoundError):server.asset('/media/'+self.pid+'/original.json')
        self.assertEqual(db.load(self.pid),self.project)
        self.assertEqual(db.read(folder/'words.json'),base)
        self.enqueue.assert_not_called()

    def test_older_clip_backfills_original_only_once(self):
        db.write(self.video.parent/'words.json',words('I cannot do it.'))
        body=dict(id=self.pid,rid=self.rid,rev=1,caption_language='roman')
        with patch.object(source,'transcribe',return_value=words('मैं नहीं कर सकता।')) as transcribe:
            for _ in range(2):
                self.assertEqual(db.preview_captions(body)['words'][1]['text'],'nahi')
            transcribe.assert_called_once()
            self.assertTrue(transcribe.call_args.kwargs['original_only'])

    def test_missing_negative_or_amount_is_flagged_without_changing_a_translation(self):
        english=words('I would pay 500 rupees')
        for token,warning in [('नहीं','negative'),('₹५०','number')]:
            checked=languages.check_translation(english,words(token))
            self.assertEqual(checked[0]['review_reason'],'Check translated '+warning)
            self.assertEqual(checked[0]['text'],'I')
            self.assertNotIn('review_reason',english[0])

    def test_corrections_stay_with_their_language_across_rerenders(self):
        change=[dict(start=1,end=2,text='I am not sure')]
        self.plan['subtitle_edits']=change
        db.save(self.project)
        self.act('edit',plan=dict(self.plan,caption_language='hi',subtitle_edits=[]))
        draft=self.draft()
        self.assertEqual(draft['state'],'rendering')
        self.assertEqual(draft['plan']['subtitle_edits'],[])
        self.assertEqual(draft['plan']['subtitle_versions']['en'],change)
        draft.update(state='review')
        db.save(dict(self.project,reels=[draft]))
        data=dict(self.plan,caption_language='en')
        data.pop('subtitle_edits')
        self.act('edit',rev=2,plan=data)
        self.assertEqual(self.draft()['plan']['subtitle_edits'],change)

    @unittest.skipUnless(os.name=='nt','Windows fonts and shaping')
    def test_complex_clusters_are_visible_in_mixed_caption(self):
        group=[(i,i+1,w) for i,w in enumerate('मैं नहीं जानता ₹५,००० की value.'.split())]
        partial=render._subtitle(group,0,'lime',reveal=True)
        full=render._subtitle(group,5,'lime',reveal=True)
        self.assertIsNotNone(partial.getbbox())
        self.assertLess(partial.getbbox()[2],full.getbbox()[2])
        self.assertLessEqual(full.height,242)
        self.assertGreater(full.getbbox()[0],0)
        self.assertLess(full.getbbox()[2],900)
        self.assertNotEqual(indic._glyph('कि',68).tobytes(),indic._glyph('की',68).tobytes())
