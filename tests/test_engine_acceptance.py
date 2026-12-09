import json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from studio import engine_acceptance as e, runtime
from studio.production import ProductionStudio,digest_file
from studio.native_media import run

class EngineAcceptanceTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.s=ProductionStudio(self.root/"workspace");self.addCleanup(self.s.db.close)
        self.model=self.root/"model";self.model.mkdir()
        (self.model/"voice.onnx").write_bytes(b"fixture not weights")
        (self.model/"voice.onnx.json").write_text(json.dumps({"language":{"code":"hi_IN"}}))
        self.m=runtime.manifest(self.model,"piper","https://example.org/fixture","Fixture only")
    def plan(self):
        return e.piper_plan(self.model,self.m,"voice.onnx","voice.onnx.json","hi")
    def test_language_mismatch_and_missing_cli(self):
        with self.assertRaisesRegex(ValueError,"language mismatch"):
            e.piper_plan(self.model,self.m,"voice.onnx","voice.onnx.json","en")
        p=self.plan()
        with patch.object(e.shutil,"which",return_value=None),patch.object(e.audio_review,"voice_sample") as f:
            with self.assertRaisesRegex(RuntimeError,"Piper CLI"):e.piper_smoke(self.model,self.m,p,p["sha256"],self.root/"voice.wav")
            f.assert_not_called()
    def test_piper_receipt_fixture_and_changed_manifest(self):
        p=self.plan();out=self.root/"voice.wav"
        def fake(model,config,target,text):
            run(["ffmpeg","-nostdin","-v","error","-f","lavfi","-i","sine=frequency=440:duration=1","-c:a","pcm_s16le",target])
            return {"audio_sha256":digest_file(target),"metrics":e.audio_review.measure(target)}
        with patch.object(e.shutil,"which",return_value="fixture"),patch.object(e.audio_review,"voice_sample",side_effect=fake):
            r=e.piper_smoke(self.model,self.m,p,p["sha256"],out)
        self.assertEqual(r["body"]["audio_sha256"],digest_file(out))
        (self.model/"voice.onnx").write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError,"inventory changed"):e.piper_smoke(self.model,self.m,p,p["sha256"],self.root/"other.wav")
    def test_evaluation_does_not_pool_model_identities(self):
        self.s.db.execute("CREATE TABLE advice_evaluations(body TEXT)")
        for n in range(3):
            scores={role:{"baseline":50,"candidate":70} for role in e.advice_evaluation.ROLES}
            self.s.db.execute("INSERT INTO advice_evaluations VALUES(?)",(json.dumps({"baseline":str(n),"project":str(n),"scores":scores}),))
        def status(s,k):return {"body":{"identity":{"model":"fixture:"+k,"digest":k}}}
        with patch.object(e.advice_evaluation,"summary",return_value={}),patch.object(e.llm_agents,"status",side_effect=status):
            r=e.evaluation_groups(self.s)
        self.assertEqual(len(r["groups"]),3)
        self.assertFalse(any(x["eligible_for_manual_review"] for x in r["groups"]))
        self.assertFalse(r["promotion"])
    def test_empty_audit_no_false_ready(self):
        r=e.audit(self.s)
        self.assertEqual(r["evaluation"]["groups"],[])
        self.assertFalse(r["actual_neural_video_verified"])
        self.assertFalse(r["release_authorized"])
if __name__=="__main__":unittest.main()
