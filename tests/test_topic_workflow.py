"""Exercise the full local selection-to-portrait path without a connected account."""
import json
from unittest.mock import patch
from studio import projects as db, topics, styles, source, editor, server
if __package__:
    from .test_projects import Workspace
else:
    from test_projects import Workspace


def track(*sentences):
    return [dict(start=i*2+0.05,end=i*2+1.9,text=t) for i,t in enumerate(sentences)]


class TopicWorkflow(Workspace):
    def setUp(self):
        super().setUp()
        self.enterContext(patch("socket.create_connection", side_effect=AssertionError("No network")))
        self.joke=track('The examiner asks, “What do you do on a hot train?”',
                        'His friend asks, “What happened?”', 'He keeps that window shut!')
        self.fitness=track("Can I get another rep in my workout?", "Watch my strength training.",
                           "My last set felt harder.")
        self.mindset=track("How do you build a habit?", "Start small and practice every day.")

    def resolve(self,words,**fields):
        return styles.resolve(dict(title="An interview", focus="", style_request=styles.request(fields)),words)

    def test_real_topic_cues_control_opening_and_layout(self):
        for words,topic,layout,kind in [
                (self.joke,'relatable','reaction','meme'),
                (self.fitness,'fitness','fitness','explainer'),
                (self.mindset,'mindset','speaker','podcast')]:
            with self.subTest(topic=topic):
                result=self.resolve(words)
                self.assertEqual([result[k] for k in ('topic','layout','kind')],[topic,layout,kind])
                self.assertEqual(result['opening'],'classic')
                self.assertLessEqual(result['caption_words'],4)

    def test_only_the_selected_material_contributes_to_an_angle(self):
        # The practical fitness topic cannot spill into the next story.
        words=track("We studied training and muscle strength.", "How many reps were possible?",
                    "Then they tried a memory test.", "The study had only a small sample.")
        project=dict(title="Workout",focus="",style_request=styles.request(dict(topic='fitness')))
        self.assertEqual(styles.resolve(project,words)['topic'],'fitness')
        selected=styles.resolve(project,words,cuts=[dict(start=4,end=8)])
        self.assertEqual(selected['topic'],'source')
        self.assertEqual(selected['topic_requested'],'fitness')
        self.assertEqual(selected['layout'],'standard')
        self.assertEqual(self.resolve(track('This is a study of memory.'),topic='mindset')['topic'],'source')

    def test_title_counts_sponsors_and_unrelated_cues_do_not_select_topics(self):
        lines=track('This video is sponsored by our fitness gym. Use code TRAIN.',
                    'Buy a workout plan for strength training.', 'A violin has strings.')
        result=styles.resolve(dict(title="Discipline, muscles, workout. 10M views!",focus="Mindset"),lines)
        self.assertEqual(result['topic'],'source')
        self.assertEqual(self.resolve(track('What is the goal?', 'I went to the gym yesterday.'))['topic'],'source')
        self.assertEqual(self.resolve(self.joke,topic='source',layout='standard')['layout'],'standard')
        self.assertEqual(self.resolve(self.mindset,layout='reaction')['layout'],'reaction')
        for field in ('topic','layout'):
            for bad in ([],False,42,'10M views','publish'):
                with self.assertRaises(ValueError):styles.request({field:bad})

    def test_catalog_mapping_is_read_only_and_respects_choice(self):
        entries=[]
        for name,kind,layout in [
                ('Podcast close-ups and red emphasis','podcast','podcast'),
                ('Text setup above reaction clip','meme','reaction'),
                ('Fitness study split-screen comparison','explainer','fitness'),
                ('Motivational speaker with fixed headline','podcast','speaker')]:
            entries.append(dict(id=db.uid(),kind=kind,origin='public',name=name,url='',
                note='Observed 10.3M views. Try shorter captions.',usable=True,match=True,
                remember=False,settings={'pace':'fast'},metrics={'pace':'fast','cuts':12}))
            self.assertEqual(topics.reference_layout(entries[-1]),layout)
        path=db.DATA/'style-library.json'
        db.write(path,entries)
        raw=path.read_bytes()
        # Old archive records stay selectable, but never become implicit defaults.
        self.assertTrue(all(s['example_count']==0 for s in styles.snapshot()['profiles'].values()))
        for e in entries:
            item=self.resolve(track('What color is it?', 'It is blue.'),style_reference=e['id'])
            self.assertEqual(item['layout'],topics.reference_layout(e))
            self.assertEqual(self.resolve(self.mindset,style_reference=e['id'],layout='standard')['layout'],'standard')
            prompt=editor._prompt(editor._lines(self.mindset),'Example','',1,item)
            self.assertNotIn('10.3M',prompt)
            self.assertIn('shorter captions',prompt)
        self.assertEqual(path.read_bytes(),raw)
        self.assertEqual(db.load(self.pid),self.project)
        self.enqueue.assert_not_called()

    def test_existing_explicit_preferences_override_layout_defaults(self):
        entry=dict(id=db.uid(),kind='meme',name='Text setup above reaction clip',
                note='',usable=True,match=True,remember=True,
                settings=dict(opening='none',caption_words=6),metrics={'pace':'fast'})
        db.write(db.DATA/'style-library.json',[entry])
        result=self.resolve(self.joke,style_kind='meme')
        self.assertEqual(result['opening'],'none')
        self.assertEqual(result['caption_words'],6)
        ignored=self.resolve(self.joke,style_kind='meme',use_preferences=False)
        self.assertEqual(ignored['opening'],'classic')
        self.assertEqual(ignored['example_count'],0)

    def test_three_experiments_render_offline_without_approval(self):
        # Only the transcription and model responses are fixtures. Use real
        # source normalization, cut validation, compositing, encoding and probe.
        sample=db.DATA/'mock.mp4'
        result=source.command([source.FF,'-v','error','-f','lavfi','-i','testsrc2=size=320x180:rate=24',
                '-f','lavfi','-i','sine=frequency=340:sample_rate=48000','-t','4.1',
                '-c:v','libx264','-c:a','aac',sample])
        self.assertEqual(result.returncode,0)
        self.enterContext(patch.object(editor,'chatgpt_ready',return_value=True))
        for topic,layout,question,speech in [
            ('relatable','reaction','What did the teacher ask?',track('What did the teacher ask?', 'His joke made me laugh.')),
            ('fitness','fitness','How many reps today?',track('Do you count your reps?', 'I keep a workout log.')),
            ('mindset','speaker','How do you build a habit?',self.mindset)]:
            with self.subTest(topic=topic):
                tag=db.uid()
                (db.INBOX/tag).write_bytes(sample.read_bytes())
                job=db.create(dict(kind='local',video=tag,count=1,topic=topic))
                response=dict(title='An example',score=80,hook=question,reason='Question and answer.',
                              takeaway='Keep a workout log.' if topic=='fitness' else '',
                              caption='Hear the full answer. #Example',sentences=[0,1])
                with patch.object(editor,'_ask',return_value=[response]) as ask,patch.object(source,'transcribe',return_value=speech):
                    db.process(job,lambda *_:None)
                draft=db.load(job)['reels'][0]
                self.assertEqual(draft['state'],'review',draft.get('error'))
                self.assertEqual(draft['plan']['topic'],topic)
                self.assertEqual(draft['plan']['layout'],layout)
                self.assertTrue(draft["auto_edit"])
                self.assertTrue(db.load(job)["shot_count"])
                self.assertEqual(len(draft["checks"]["keyframes"]),5)
                self.assertGreater(draft["checks"]["mix_match"],.9)
                self.assertTrue(server.asset(draft['strip']).is_file())
                self.assertEqual(db.read(server.asset(draft["track"])),speech)
                self.assertEqual(db.read(db.JOBS/job/'words.json'),speech)
                self.assertFalse(ask.call_args.kwargs["images"])
                self.assertIn('Topic preference: '+topic,ask.call_args.args[0])
                streams,duration=source.probe(db.JOBS/job/(draft['id']+'-1.mp4'))
                self.assertLess(duration,60)
                self.assertEqual((streams['video']['width'],streams['video']['height']),(1080,1920))
                self.assertEqual(streams['audio']['codec_name'],'aac')
                self.assertNotIn('approved',draft)
        self.assertEqual(list(db.EXPORTS.iterdir()),[])
        db.instagram.publish.assert_not_called()
