import copy
import sqlite3
import unittest
from unittest.mock import Mock, patch

from studio import cinematic_readiness as cr


class CinematicReadinessTests(unittest.TestCase):
    def setUp(self):
        self.s = Mock()
        self.s.db = sqlite3.connect(":memory:")
        self.addCleanup(self.s.db.close)
        self.s.db.execute("CREATE TABLE reference_candidates(project,character,angle,asset,state)")
        self.s.db.execute("INSERT INTO reference_candidates VALUES('p','maya','front','ref','accepted')")
        self.s.character_manifest.return_value = {"profile": {"id":"maya"}, "references":{"front":{"id":"ref","sha256":"ref-hash"}}}
        self.s.asset.return_value = {"kind":"image","sha256":"ref-hash"}
        self.shot = {"number":1,"duration":5,"characters":["maya"],"dialogue":[{"speaker":"maya","text":"Hello","start":0,"end":4}]}
        self.s.screenplay.return_value = {"shots":[self.shot]}
        self.assets = {"visual":{"kind":"video","sha256":"video-hash"},"narration":{"kind":"audio","sha256":"audio-hash","path":"fixture.wav"}}
        self.s.shot_assets.return_value = self.assets
        self.metrics = {"seconds":5,"clipped_samples":0,"active_fraction":.2}
        self.m = patch.object(cr,"measure",return_value=self.metrics).start()
        self.addCleanup(patch.stopall)
        patch.object(cr,"digest_file",return_value="audio-hash").start()
        self.q = {"body":{"run":"run"},"sha256":"quality"}
        self.r = {"state":"preview_review","body":{"project":"p","policy":"motion"},"quality":self.q}
        patch.object(cr.agents,"current",return_value=self.r).start()
        patch.object(cr.agents,"technical_review",return_value=self.q).start()
        self.reviews = [{"number":1,"visual":dict.fromkeys(cr.VISUAL_CHECKS,"pass"),"voice":dict.fromkeys(cr.VOICE_CHECKS,"pass"),"note":"Reviewed fixture"}]
        self.profiles = {"maya":{"engine":"espeak","voice":"en","direction":"neutral"}}

    def test_review_binds_references_and_actual_shot(self):
        p = cr.snapshot(self.s,"p")
        self.assertEqual(p["body"]["cast"]["maya"]["references"]["front"]["sha256"],"ref-hash")
        self.assertEqual(p["body"]["shots"][0]["voice"]["sha256"],"audio-hash")
        self.assertEqual(cr.review_plan(self.s,"run","owner",self.reviews)["body"]["snapshot_sha256"],p["sha256"])

    def test_unreviewed_reference_rejected(self):
        self.s.db.execute("UPDATE reference_candidates SET state='pending'")
        with self.assertRaisesRegex(ValueError,"unreviewed reference"):
            cr.snapshot(self.s,"p")

    def test_still_not_cinematic_motion(self):
        self.assets["visual"]["kind"]="image"
        with self.assertRaisesRegex(ValueError,"motion required"):
            cr.snapshot(self.s,"p")

    def test_silent_or_clipping_dialogue_rejected(self):
        for metrics in (dict(self.metrics,active_fraction=0),dict(self.metrics,clipped_samples=1),dict(self.metrics,seconds=4)):
            self.m.return_value=metrics
            with self.assertRaisesRegex(ValueError,"technical gate"):
                cr.snapshot(self.s,"p")

    def test_human_veto_and_missing_review(self):
        for key in ("visual","voice"):
            reviews=copy.deepcopy(self.reviews)
            reviews[0][key][next(iter(reviews[0][key]))]="fail"
            with self.assertRaisesRegex(ValueError,"veto"):
                cr.review_plan(self.s,"run","owner",reviews)
        with self.assertRaisesRegex(ValueError,"all shots"):
            cr.review_plan(self.s,"run","owner",[])

    def test_release_rejects_changed_asset_before_call(self):
        p=cr.review_plan(self.s,"run","owner",self.reviews)
        self.assets["visual"]["sha256"]="changed"
        with patch.object(cr.agents,"release") as release:
            with self.assertRaisesRegex(ValueError,"stale"):
                cr.release(self.s,p,p["sha256"])
            release.assert_not_called()

    def test_review_is_persisted_before_release(self):
        p=cr.review_plan(self.s,"run","owner",self.reviews)
        def release(*args):
            self.assertEqual(self.s.db.execute("SELECT run FROM cinematic_final_reviews").fetchone()[0],"run")
            return "released"
        with patch.object(cr.agents,"release",side_effect=release) as call:
            self.assertEqual(cr.release(self.s,p,p["sha256"]),"released")
            call.assert_called_once_with(self.s,"run","quality","owner")

    def test_per_line_delivery_preserves_speaker_and_timing(self):
        p=cr.performance_plan(self.s,"p",1,self.profiles,[{"direction":"somber"}])
        self.assertEqual(p["body"]["performances"][0]["profile"]["voice"],"en")
        self.assertEqual(p["body"]["performances"][0]["line"],self.shot["dialogue"][0])
        with patch.object(cr.voice,"render_plan",return_value={"lines":[{"speaker":"line_0"}]}) as render:
            r=cr.render_performance(self.s,p,p["sha256"],"fixture.wav")
            self.assertEqual(r["lines"][0]["speaker"],"maya")
            self.assertEqual(render.call_args.args[0]["voices"]["line_0"]["direction"],"somber")
            self.assertEqual(r["attachment"],"not attached")

    def test_invalid_delivery_or_approval_rejected(self):
        with self.assertRaises(ValueError):
            cr.performance_plan(self.s,"p",1,self.profiles,[{"voice":"other"}])
        p=cr.performance_plan(self.s,"p",1,self.profiles,[{"direction":"calm"}])
        with patch.object(cr.voice,"render_plan") as render:
            with self.assertRaisesRegex(ValueError,"approval"):
                cr.render_performance(self.s,p,"bad","fixture.wav")
            render.assert_not_called()

    def test_no_dialogue_requires_no_voice_review(self):
        self.shot["dialogue"]=[]
        review=copy.deepcopy(self.reviews)
        review[0]["voice"]=None
        self.assertIsNone(cr.review_plan(self.s,"run","owner",review)["body"]["reviews"][0]["voice"])

if __name__ == "__main__":
    unittest.main()
