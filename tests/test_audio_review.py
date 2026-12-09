import json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from studio.audio_review import measure,master,song_review,approve_song
from studio.native_media import run
from studio.production import ProductionStudio,digest_file
from studio.soundtrack import song_plan,song_table,song_status
from studio.voice import synthesize
from studio.documentary import sha

class AudioReviewTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.s=ProductionStudio(self.root/"workspace");self.addCleanup(self.s.db.close)
        self.p=self.s.import_screenplay(json.loads((Path(__file__).parents[1]/"studio/example_screenplay.json").read_text()))
    def tone(self,name="tone",seconds=2,silent=False):
        f=self.root/(name+".wav")
        run(["ffmpeg","-nostdin","-v","error","-f","lavfi","-i",
             "anullsrc=r=48000:cl=mono" if silent else "sine=frequency=440:sample_rate=48000",
             "-t",str(seconds),"-c:a","pcm_s16le",f])
        return f
    def test_real_master_and_metrics(self):
        f=self.tone();before=digest_file(f);out=self.root/"master.wav";r=master(f,out)
        self.assertEqual(r["before"]["frames"],96000)
        self.assertEqual(r["after"]["clipped_samples"],0)
        self.assertEqual(r["output_sha256"],digest_file(out))
        self.assertEqual(before,digest_file(f))
        self.assertLessEqual(abs(r["after"]["seconds"]-2),.05)
        with self.assertRaises(ValueError):master(f,out)
    def test_silent_master_rejected(self):
        f=self.tone(silent=True);self.assertEqual(measure(f)["active_fraction"],0)
        with self.assertRaisesRegex(ValueError,"silent"):master(f,self.root/"master.wav")
    def pending(self,seconds=10,silent=False):
        f=self.tone(seconds=seconds,silent=silent);aid=self.s.import_media(f,"audio")
        p=song_plan(self.s,self.p,1,"Original fixture instrumental","",10)
        with self.s.db:
            song_table(self.s)
            self.s.db.execute("INSERT INTO soundtrack_jobs VALUES(?,?,'pending','fixture',8001,?)",(p["sha256"],json.dumps(p["body"],ensure_ascii=False,sort_keys=True),aid))
        return p["sha256"]
    def checks(self):
        return {x:"pass" for x in ("lyrics","pronunciation","music","originality","rights")}
    def test_song_review_technical_and_operator(self):
        key=self.pending();r=song_review(self.s,key,"fixture",self.checks(),"Synthetic tone fixture only")
        self.assertEqual(r["body"]["metrics"]["seconds"],10)
        with self.assertRaisesRegex(ValueError,"digest mismatch"):approve_song(self.s,r,"0"*64)
        self.assertEqual(approve_song(self.s,r,r["sha256"])["state"],"accepted")
        self.assertEqual(self.s.db.execute("SELECT COUNT(*) FROM audio_reviews").fetchone()[0],1)
    def test_song_too_short_rejected(self):
        key=self.pending(2)
        with self.assertRaisesRegex(ValueError,"technical gate"):song_review(self.s,key,"fixture",self.checks(),"Reject")
        self.assertEqual(song_status(self.s,key)["state"],"pending")
    def test_song_failed_rights(self):
        key=self.pending();c=self.checks();c["rights"]="fail"
        with self.assertRaisesRegex(ValueError,"operator song checks"):song_review(self.s,key,"fixture",c,"Reject")
    def test_piper_nonadjacent_config_rejected(self):
        model=self.root/"model.onnx";config=self.root/"other.json";model.write_bytes(b"fixture");config.write_text("{}")
        v={"engine":"piper","model":str(model),"config":str(config),"model_sha256":digest_file(model),"config_sha256":digest_file(config),"speaker":0,"length_scale":1}
        with patch("studio.voice.subprocess.run") as exe:
            with self.assertRaisesRegex(ValueError,"adjacent"):synthesize("नमस्ते",v,self.root/"out.wav")
            exe.assert_not_called()
    def test_atomic_song_review_rollback(self):
        key=self.pending();r=song_review(self.s,key,"fixture",self.checks(),"Fixture only")
        with self.s.db:
            self.s.db.execute("CREATE TABLE audio_reviews(id TEXT PRIMARY KEY,job TEXT NOT NULL,record TEXT NOT NULL)")
            self.s.db.execute("CREATE TRIGGER reject_accept BEFORE UPDATE ON soundtrack_jobs BEGIN SELECT RAISE(ABORT,'fixture'); END")
        import sqlite3
        with self.assertRaises(sqlite3.IntegrityError):approve_song(self.s,r,r["sha256"])
        self.assertEqual(self.s.db.execute("SELECT COUNT(*) FROM audio_reviews").fetchone()[0],0)
        self.assertEqual(song_status(self.s,key)["state"],"pending")
    def test_strict_song_mix_requires_review_record(self):
        from studio import engine_acceptance as e
        from studio.soundtrack import accept_song
        key=self.pending();a=song_status(self.s,key)["asset"]
        accept_song(self.s,key,self.s.asset(a)["sha256"])
        cues=[{"asset":a,"kind":"music","start_ms":0,"length_ms":1000,"source_ms":0,"gain_db":-6,"fade_ms":50}]
        with self.assertRaisesRegex(ValueError,"review evidence"):e.soundtrack_plan(self.s,self.p,1,cues)
    def test_reviewed_song_mix_real_audio(self):
        from studio import engine_acceptance as e
        key=self.pending();r=song_review(self.s,key,"fixture",self.checks(),"Synthetic tone only")
        approve_song(self.s,r,r["sha256"])
        a=song_status(self.s,key)["asset"]
        cues=[{"asset":a,"kind":"music","start_ms":0,"length_ms":1000,"source_ms":0,"gain_db":-6,"fade_ms":50}]
        p=e.soundtrack_plan(self.s,self.p,1,cues)
        self.assertEqual(p["body"]["songs"][a]["review_sha256"],r["sha256"])
        out=e.attach_soundtrack(self.s,p,p["sha256"])
        self.assertEqual(out["sha256"],self.s.shot_assets(self.p,1)["music"]["sha256"])
if __name__=="__main__":unittest.main()
