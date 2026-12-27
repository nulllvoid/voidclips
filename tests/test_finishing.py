"""Post-plan editorial checks. All generated media is confined to a test workspace."""
from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch

from PIL import Image
import numpy as np

from studio import editor, finishing, render, source, projects as db, server


def shot(a,b,motion=.45,framing='fit'):
    return dict(start=a,end=b,keyframe=(a+b)/2,motion=motion,visibility=.84,
                score=80,framing=framing,focus=None if framing=='fit' else .48)


def word(a,b,text):
    return dict(start=a,end=b,text=text,probability=.95)


class Finishing(TestCase):
    def test_shifted_final_word_and_next_sentence(self):
        raw=[word(2,2.25,'How'),word(2.25,3,'far'),word(5,5.28,'home.'),
             word(6,6.25,'Tell')]
        heard=[*raw[:2],word(5.22,5.63,'home.'),raw[-1]]
        cuts=[dict(start=1.96,end=5.18)]
        result, warnings=finishing.boundaries(cuts,raw,heard,8,dict(shots=[shot(1.7,3)]))
        self.assertEqual(result,[dict(start=1.7,end=6)])
        self.assertFalse(warnings)
        self.assertEqual(cuts[0]['end'],5.18)
        result,_=finishing.boundaries(cuts,raw,heard,8,dict(shots=[]),
                                       reserved=[dict(start=5.85,end=8)])
        self.assertEqual(result[0]['end'],5.85)

    def test_handles_do_not_expand_past_budget_or_join_a_phantom(self):
        old=[word(2,2.1,'Here'),word(55.7,55.8,'now.'),word(55.84,55.95,"We're")]
        part=[dict(start=2,end=56)]
        chosen,_=finishing.boundaries(part,old,old[:-1],70,dict(shots=[]))
        self.assertEqual(chosen,part)
        with self.assertRaises(ValueError):
            finishing.boundaries(part,old,[],70,dict(shots=[]))

    def test_reordered_picture_windows_use_source_clock(self):
        scan=dict(duration=14,shots=[shot(1,3),shot(3,6),shot(9,14,.75,"center")])
        plan=dict(segments=[dict(start=9,end=14),dict(start=1,end=6)])
        original=deepcopy(plan)
        result=finishing.decisions(plan,scan)
        self.assertEqual(plan,original)
        self.assertEqual(len(result["keys"]),5)
        self.assertEqual(len(result["schedule"]),3)
        for key in result["keys"]:
            self.assertAlmostEqual(key["source"],key["time"]+(9 if key["time"]<5 else -4))
        self.assertLess(result["cover"],7)

    def test_new_scene_in_the_audio_tail_is_held_only_after_release(self):
        scan=dict(shots=[shot(1,6),shot(6,8)])
        cuts=dict(segments=[dict(start=1,end=6.31)])
        done=finishing.decisions(cuts,scan,[word(5,5.8,"finished")])
        self.assertGreater(done['hold'],5.8)
        self.assertLess(done['hold'],6)
        self.assertEqual(len(done['schedule']),1)
        self.assertEqual(done['schedule'][0]['end'],6.31)
        speaking=finishing.decisions(cuts,scan,[word(5,6.15,"still")])
        self.assertIsNone(speaking['hold'])

    def test_timing_never_anticipates_audio_or_combines_an_ellipsis(self):
        plan=dict(opening="none",takeaway="",_reveal=True,embedded_ranges=[])
        data=[word(1.02,1.3,"Are"),word(1.5,1.85,"...ready?")]
        cuts=render._timeline([dict(start=5,end=6.02),dict(start=1,end=2)],10)
        comp=render.Compositor(plan,cuts,data,cuts[-1].stop)
        self.assertAlmostEqual(comp.groups[0][0][0],1.04)
        self.assertEqual(comp.groups[0][-1][2],"ready?")
        image=Image.new('RGB',(1080,1920),"blue")
        comp.body(image,False,1.025)
        self.assertFalse(comp.shown)
        comp.body(image,False,1.05)
        self.assertEqual(set(comp.shown),{(0,0)})
        comp.body(image,False,1.53)
        self.assertEqual(set(comp.shown),{(0,0),(0,1)})
        first=render._subtitle(comp.groups[0],0,"lime",reveal=True)
        both=render._subtitle(comp.groups[0],0,"lime",reveal=False)
        self.assertLess(np.asarray(first)[:,:,3].sum(),np.asarray(both)[:,:,3].sum())

    def test_shared_frames_are_explicit_and_temporary(self):
        scan=dict(duration=3,shots=[shot(0,3)])
        for enabled in [False,"true",True]:
            with patch.object(finishing,"_sheet") as sheet:
                with finishing.evidence("source",scan,dict(title="Film trailer",share_frames=enabled)) as v:
                    self.assertEqual(bool(v["images"]),enabled is True)
                    self.assertTrue(v["trailer"])
                    if v['images']:
                        self.assertTrue(v['images'][0].parent.is_dir())
                if v['images']:
                    self.assertFalse(v['images'][0].parent.exists())
                self.assertEqual(sheet.call_count,int(enabled is True))

    def test_compare_before_render_prioritizes_clear_active_story(self):
        track=[word(i*10+.1,i*10+9.5,f"The {who} finished.") for i,who in
               enumerate(["crew","driver","guide","engineer"])]
        track[2]['probability']=.18
        scan=[shot(i*10,i*10+10,motion) for i,motion in enumerate([.01,.65,.82,.29])]
        proposed=[dict(score=97-i*2,title="The journey",hook=f"Why did the {who} stop?",
                 takeaway="",caption="The team finishes. #Crew",reason="The team arrives.",
                 spans=[dict(first=i,last=i,start=i*10,end=i*10+9.7)])
                 for i,who in enumerate(["crew","driver","guide"])]
        with patch.object(editor,"_ask",return_value=proposed) as ask:
            plans,_=editor.plan_reels(track,"Trailer",1,style=dict(kind="highlights",ending="natural"),
                                      visual=dict(duration=40,trailer=True,shots=scan))
        self.assertEqual(len(plans),1)
        self.assertIn("driver",plans[0]["hook"])
        self.assertIn("motion_by_line",ask.call_args.args[0])
        self.assertIn('"uncertain_lines":[2]',ask.call_args.args[0])

    def test_sparse_pass_requires_agreement(self):
        old=[word(i,i+.3,str(i)) for i in range(10)]
        self.assertTrue(source._prefer_continuous(old,old+[word(12,12.3,"again")]))
        self.assertFalse(source._prefer_continuous(old,[word(i,i+.4,'other') for i in range(11)]))
        self.assertFalse(source._prefer_continuous(old,[{**w,"probability":.1} for w in old]))

    def test_audio_shift_detected_after_mux(self):
        samples=np.random.default_rng(1).standard_normal((48000,2)).astype("<f4")*.05
        with patch.object(render,"command") as cmd:
            cmd.return_value.returncode=0
            cmd.return_value.stdout=samples.tobytes()
            self.assertEqual(render._verify_mix("out",samples,24),1.)
            cmd.return_value.stdout=np.roll(samples,4800,axis=0).tobytes()
            with self.assertRaisesRegex(ValueError,"edit clock"):
                render._verify_mix("out",samples,24)

    def test_local_assets_keep_analysis_files_private(self):
        base='/media/'+db.uid()+'/'
        for name in [db.uid()+'-1.words.json',db.uid()+'-1.frames.jpg']:
            self.assertEqual(server.asset(base+name).name,name)
        for name in ["shots.json","project.json","../../words.json"]:
            with self.assertRaises(FileNotFoundError):
                server.asset(base+name)
