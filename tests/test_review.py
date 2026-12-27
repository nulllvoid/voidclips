"""Review positions and report times follow reordered source cuts."""
from unittest import TestCase

from studio.render import Cut
from studio.review import Review, positions


class ReviewTests(TestCase):
    def setUp(self):
        self.cuts = [Cut(13, 14, 0, 30), Cut(1, 2, 30, 60)]
        self.review = Review(self.cuts, 30, {"caption_positions": [
            dict(start=1.5, end=1.8, band="raise")]})

    def test_capture_actual_changes_and_distinguish_manual_overrides(self):
        for i in range(60):
            self.review.observe(i/30, "Fit" if i<30 else "Stack", i>=45, False, False)
        self.assertEqual(self.review.changes, [
            dict(time=1.,layout="Stack",manual=False,uncertain=False),
            dict(time=1.5,layout="Stack",manual=True,uncertain=False)])

    def test_protection_on_full_frame_explains_delay(self):
        self.review.observe(1., "Fit", False, True, True)
        groups = [[(.2,.6,"good")],[(1.,1.15,"late"),(1.3,1.4,"missing")]]
        issues = self.review.issues(groups,{(0,0):.2,(1,0):1.1})
        self.assertEqual(len(issues),2)
        self.assertEqual(issues[0]["source"],1.)
        self.assertTrue(issues[0]["protected"])
        self.assertEqual(issues[0]["delay"],100)
        self.assertFalse(issues[1]["protected"])
        self.assertEqual(issues[1]["reason"],"No highlight frame")
        self.assertEqual(self.review.changes[0]["uncertain"],True)

    def test_positions_split_generated_phrases_without_mutating_track(self):
        track = [dict(start=t, end=t+.1) for t in [1.3,1.5,1.7,1.8]]
        rows = self.review.separate(track)
        self.assertEqual([bool(w.get("phrase_start")) for w in rows],[False,True,False,True])
        self.assertEqual(self.review.band(self.review.source(1.6)), "raise")
        self.assertIsNone(self.review.band(self.review.source(.6)))
        self.assertNotIn("phrase_start",track[1])

    def test_repeated_source_range_reports_the_automatic_zoom(self):
        from studio.render import Compositor
        comp=Compositor.__new__(Compositor)
        comp.cuts,comp.cut_starts=self.cuts,[0.,1.]
        comp.default,comp.layout,comp.follow_speaker='auto','standard',False
        comp.schedule=[dict(start=13,end=14),dict(start=13,end=14,camera=[[13,.1,0,.4,1,False]])]
        self.assertEqual(comp._layout(0,None,False),'Zoom')
        comp.follow_speaker=True
        self.assertEqual(comp._layout(0,None,False),'Follow')
        comp.layout,comp.default='fitness','panel'
        self.assertEqual(comp._layout(0,None,False),'Fit')

    def test_short_storyboard_stops_at_a_real_frame(self):
        from studio import finishing,render
        keys=finishing.decisions(dict(segments=[dict(start=3,end=3.22)]),dict(shots=[]))['keys']
        self.assertLessEqual(keys[-1]['time'],round((round(.22*render.FPS)-1)/render.FPS,3))

    def test_marks_repeated_and_uncertain_transcripts_for_review(self):
        from studio import source
        from types import SimpleNamespace as Row
        for text,score in [('Here we go here we go',-.4),('Not sure',-1.5)]:
            words=[Row(start=i,end=i+1,word=w) for i,w in enumerate(text.split())]
            result=source._collect([Row(words=words,end=6,avg_logprob=score)],6,lambda _:None)
            self.assertTrue(all(w['needs_review'] for w in result))
            self.assertEqual([w['text'] for w in result],text.split())

    def test_positions_are_strict(self):
        ok=dict(start=1,end=2,band="lower")
        self.assertEqual(positions([ok],2),[ok])
        for rows in ([ok,ok], [None], [dict(ok,start=-1)], [dict(ok,end=float("nan"))],
                     [dict(ok,band="bottom")], [dict(ok,end=22)]):
            with self.assertRaises(ValueError):
                positions(rows,2)
