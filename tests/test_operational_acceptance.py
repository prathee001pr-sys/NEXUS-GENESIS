import json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from PIL import Image
from studio import operational_acceptance as op, cinematic_readiness as cr, agents, soundtrack
from studio.production import ProductionStudio, digest_file
from studio.creative_attach import candidate,accept_reference
from studio.native_media import run
from studio.movie import verify_movie
from studio.backup import backup,restore

class OperationalTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.s=ProductionStudio(self.root/"workspace");self.addCleanup(self.s.db.close)
        self.script=json.loads((Path(__file__).parents[1]/"studio/example_screenplay.json").read_text(encoding="utf-8"))
        self.script["shots"][0]["duration"]=5
        self.script["shots"][0]["dialogue"][0].update(text="नमस्ते।",start=.5,end=4)
        self.p=self.s.import_screenplay(self.script)
    def voice(self):
        p=cr.performance_plan(self.s,self.p,1,{"arjun":{"engine":"espeak","voice":"hi","direction":"neutral"}},[{"direction":"calm"}])
        return op.voice_draft(self.s,p,p["sha256"],self.root/"dialogue.wav")
    def review(self,d):
        return op.voice_review(self.s,d["sha256"],"synthetic fixture",dict.fromkeys(cr.VOICE_CHECKS,"pass"),"Fixture only, not artistic or rights certification")
    def test_real_hindi_delivery_review_and_attachment(self):
        d=self.voice()
        self.assertNotIn("narration",self.s.shot_assets(self.p,1))
        with self.assertRaisesRegex(ValueError,"checks"):op.voice_review(self.s,d["sha256"],"fixture",{},"note")
        r=self.review(d);result=op.attach_voice(self.s,r,r["sha256"])
        self.assertEqual(self.s.shot_assets(self.p,1)["narration"]["sha256"],result["sha256"])
        with self.assertRaisesRegex(ValueError,"occupied"):op.attach_voice(self.s,r,r["sha256"])
    def test_real_motion_fixture_strict_release_restore(self):
        d=self.voice();r=self.review(d);op.attach_voice(self.s,r,r["sha256"])
        im=self.root/"reference.png";Image.new("RGB",(64,64),"blue").save(im)
        c=candidate(self.s,self.p,"arjun","front",im,{"sha256":digest_file(im),"engine":"synthetic fixture"})
        accept_reference(self.s,c["candidate"],c["sha256"])
        for n,duration in ((1,5),(2,3)):
            out=self.root/f"shot{n}.mp4"
            run(["ffmpeg","-nostdin","-v","error","-f","lavfi","-i","testsrc2=size=160x160:rate=25","-t",str(duration),"-an","-c:v","libx264","-threads","2","-pix_fmt","yuv420p",out])
            self.s.bind(self.p,n,"visual",self.s.import_media(out,"video"))
        tone=self.root/"tone.wav"
        run(["ffmpeg","-nostdin","-v","error","-f","lavfi","-i","sine=frequency=440:duration=1","-c:a","pcm_s16le",tone])
        aid=self.s.import_media(tone,"audio")
        cues=[{"asset":aid,"kind":"effect","start_ms":100,"length_ms":800,"source_ms":0,"gain_db":-12,"fade_ms":50}]
        cp=soundtrack.cue_plan(self.s,self.p,1,cues);soundtrack.attach_mix(self.s,self.p,1,cues,cp["sha256"])
        a=agents.register(self.s,self.p,"motion","square")
        preview=agents.produce(self.s,a["id"],a["id"])
        self.assertEqual(preview["state"],"preview_review")
        checks=[{"number":n,"visual":dict.fromkeys(cr.VISUAL_CHECKS,"pass"),
                 "voice":dict.fromkeys(cr.VOICE_CHECKS,"pass") if n==1 else None,
                 "note":"Synthetic test patterns only, not actual AI creative quality"} for n in (1,2)]
        q=cr.review_plan(self.s,a["id"],"synthetic fixture",checks)
        released=cr.release(self.s,q,q["sha256"])
        self.assertEqual(released["state"],"released")
        self.assertEqual(verify_movie(self.s,agents.package_path(self.s,a["id"]))["status"],"approved_package_verified")
        b=backup(self.s.root,self.root/"backup")
        restore(self.root/"backup",self.root/"restored",b["sha256"])
        restored=ProductionStudio(self.root/"restored")
        try:
            self.assertEqual(verify_movie(restored,agents.package_path(restored,a["id"]))["status"],"approved_package_verified")
            self.assertEqual(restored.db.execute("SELECT COUNT(*) FROM performance_reviews").fetchone()[0],1)
        finally:restored.db.close()
        from studio.release_candidate import final_audit
        audit=final_audit(self.s,a["id"],self.root/"backup",b["sha256"])["body"]
        self.assertTrue(audit["restore_verified"])
        self.assertTrue(audit["strict_cinematic_review"])
    def song(self):
        p=soundtrack.song_plan(self.s,self.p,1,"Original fixture music")
        with patch("studio.soundtrack.AceStep") as ace:
            ace.return_value.submit.side_effect=TimeoutError("ambiguous submit")
            with self.assertRaises(TimeoutError):soundtrack.submit_song(self.s,p,p["sha256"])
        return p["sha256"]
    def test_song_recovery_no_resubmission(self):
        key=self.song();p=op.song_recovery_plan(self.s,key,"confirmed-task","owner","Matched provider history")
        with patch.object(op,"AceStep") as ace:
            ace.return_value.poll.return_value={"task_id":"confirmed-task","status":1,"files":["fixture"]}
            r=op.recover_song(self.s,p,p["sha256"])
            self.assertEqual(r["state"],"ready");ace.return_value.submit.assert_not_called()
            with self.assertRaises(ValueError):op.recover_song(self.s,p,p["sha256"])
    def test_song_recovery_refuses_mismatched_task(self):
        key=self.song();p=op.song_recovery_plan(self.s,key,"confirmed-task","owner","Matched provider history")
        with patch.object(op,"AceStep") as ace:
            ace.return_value.poll.return_value={"task_id":"different","status":1}
            with self.assertRaisesRegex(ValueError,"unconfirmed"):op.recover_song(self.s,p,p["sha256"])
        self.assertEqual(soundtrack.song_status(self.s,key)["state"],"needs_review")
    def test_evolve_no_evidence_no_promotion(self):
        self.assertFalse(op.evolve_gate(self.s)["eligible_for_manual_review"])
        self.assertFalse(op.evolve_gate(self.s)["promotion"])
    def test_evolve_project_balancing_and_veto(self):
        self.s.db.execute("CREATE TABLE advice_evaluations(body TEXT)")
        for i,gain in [(1,20)]*10+[(2,10),(3,-1)]:
            scores={role:{"baseline":50,"candidate":50+gain} for role in op.advice_evaluation.ROLES}
            self.s.db.execute("INSERT INTO advice_evaluations VALUES(?)",(json.dumps({"project":i,"scores":scores}),))
        with patch.object(op.advice_evaluation,"summary",return_value={}):
            result=op.evolve_gate(self.s)
        self.assertEqual(result["projects"],3)
        self.assertAlmostEqual(result["roles"]["director"]["mean_project_gain"],9.667)
        self.assertFalse(result["eligible_for_manual_review"])

    def test_voice_binding_requires_review_and_matches_actual_asset(self):
        from studio import production_upgrade as u
        with self.assertRaisesRegex(ValueError,"reviewed narration"):u.voice_binding(self.s,self.p,1)
        d=self.voice();r=self.review(d);op.attach_voice(self.s,r,r["sha256"])
        self.assertEqual(u.voice_binding(self.s,self.p,1)["review_sha256"],r["sha256"])
        with self.s.db:self.s.db.execute("UPDATE performance_reviews SET body='{}'")
        with self.assertRaisesRegex(ValueError,"integrity"):u.voice_binding(self.s,self.p,1)
    def test_project_readiness_is_not_release_authority(self):
        from studio import production_upgrade as u
        r=u.project_readiness(self.s,self.p)
        self.assertFalse(r["inputs_reviewed"])
        self.assertFalse(r["release_authorized"])
        self.assertEqual(r["shots"][0]["voice"],"missing_or_unverified")
    def test_evolve_threshold_uses_unrounded_scores(self):
        self.s.db.execute("CREATE TABLE advice_evaluations(body TEXT)")
        # Three projects with 4.9999 gain each: display rounds to 5, gate must not.
        for project in (1,2,3):
            scores={role:{"baseline":50,"candidate":54.9999} for role in op.advice_evaluation.ROLES}
            self.s.db.execute("INSERT INTO advice_evaluations VALUES(?)",(json.dumps({"project":project,"scores":scores}),))
        with patch.object(op.advice_evaluation,"summary",return_value={}):
            r=op.evolve_gate(self.s)
        self.assertEqual(r["roles"]["director"]["mean_project_gain"],5)
        self.assertFalse(r["eligible_for_manual_review"])
if __name__=="__main__":unittest.main()
