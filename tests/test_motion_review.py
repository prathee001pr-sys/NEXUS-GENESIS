import json,tempfile,unittest,subprocess
from pathlib import Path
from unittest.mock import patch
from PIL import Image
from studio.production import ProductionStudio,digest_file,probe as media_probe
from studio.creative_attach import candidate,accept_reference
from studio.cinematic import shot_plan,keyframe,accept as legacy_accept,get_take
from studio.native_media import run,probe
from studio.runtime import manifest
from studio import motion_review as m

class MotionReviewTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.s=ProductionStudio(self.root/"workspace");self.addCleanup(self.s.db.close)
        self.p=self.s.import_screenplay(json.loads((Path(__file__).parents[1]/"studio/example_screenplay.json").read_text()))
        self.img=self.root/"ref.png";Image.new("RGB",(64,64),"blue").save(self.img)
        r=candidate(self.s,self.p,"arjun","front",self.img,{"sha256":digest_file(self.img)})
        accept_reference(self.s,r["candidate"],r["sha256"])
        self.weights=self.root/"weights";self.weights.mkdir();(self.weights/"fixture").write_bytes(b"not neural weights")
        self.manifest=manifest(self.weights,"wan","https://example.org/fixture","fixture")
        self.model=self.root/"flux";self.model.mkdir();(self.model/"model_index.json").write_text("{}")
        p=shot_plan(self.s,self.p,1)
        def flux(model,prompt,out,seed,references,width,height):
            Image.new("RGB",(width,height),"red").save(out)
            return {"sha256":digest_file(out),"reference_sha256":[digest_file(x) for x in references],"model_index_sha256":digest_file(self.model/"model_index.json")}
        with patch("studio.cinematic.flux_image",side_effect=flux):
            k=keyframe(self.s,self.p,1,self.model,7,p["sha256"])
        self.key=legacy_accept(self.s,k["id"],k["receipt"]["sha256"])["id"]
        self.checkout=self.root/"wan";self.checkout.mkdir()
        def git(*args):
            return subprocess.run(["git","-C",str(self.checkout),*args],check=True,capture_output=True,text=True).stdout.strip()
        git("init");git("config","user.email","fixture@example.org");git("config","user.name","fixture")
        (self.checkout/"generate.py").write_text("# synthetic source fixture")
        git("add",".");git("commit","-m","fixture");git("remote","add","origin","https://example.org/fixture.git")
        self.pin=patch.dict(m.PINS,{"wan":("https://example.org/fixture.git",git("rev-parse","HEAD"))});self.pin.start();self.addCleanup(self.pin.stop)
        self.hw=patch("studio.motion_review.cuda_probe",return_value={"available":True,"compute_pass":True,"bf16":True});self.hw.start();self.addCleanup(self.hw.stop)
    def plan(self):
        return m.plan(self.s,self.key,self.checkout,self.weights,self.manifest,7)
    def generate(self,p):
        return m.generate(self.s,p,p["sha256"],self.checkout,self.weights,self.manifest)
    def video(self,out,seconds=3.2):
        run(["ffmpeg","-nostdin","-v","error","-f","lavfi","-i","testsrc2=s=128x128:r=25","-t",str(seconds),"-threads","2","-c:v","libx264",out])
        return probe(out,"video")
    def fake_wan(self,checkout,weights,img,prompt,out,seed):
        return self.video(out)
    def pending(self):
        with patch("studio.cinematic.wan_video",side_effect=self.fake_wan):
            return self.generate(self.plan())
    def checks(self):
        return {"identity":"pass","continuity":"pass","acting":"pass","camera":"pass","timing":"pass","lip_sync":"not_applicable"}
    def test_exact_source_and_dirty_checkout(self):
        self.assertEqual(m.source_identity(self.checkout,"wan")["commit"],m.PINS["wan"][1])
        (self.checkout/"generate.py").write_text("changed")
        with self.assertRaisesRegex(ValueError,"exact clean"):self.plan()
    def test_changed_weights_before_execution(self):
        p=self.plan();(self.weights/"fixture").write_bytes(b"changed")
        with patch("studio.cinematic.wan_video") as f:
            with self.assertRaisesRegex(ValueError,"inventory changed"):self.generate(p)
            f.assert_not_called()
    def test_gpu_gate(self):
        p=self.plan()
        with patch("studio.motion_review.cuda_probe",return_value={"available":False}),patch("studio.cinematic.wan_video") as f:
            with self.assertRaisesRegex(RuntimeError,"CUDA"):self.generate(p)
            f.assert_not_called()
    def test_actual_frame_fit_and_review(self):
        t=self.pending();a=self.s.asset(t["asset"])
        v=next(x for x in media_probe(a["path"])["streams"] if x["codec_type"]=="video")
        self.assertEqual(int(v["nb_frames"]),75);self.assertEqual(v["avg_frame_rate"],"25/1")
        self.assertEqual(t["state"],"pending")
        sheet=self.root/"sheet.png";r=m.contact_sheet(self.s,t["id"],sheet)
        self.assertEqual(len(r["times"]),8)
        with Image.open(sheet) as im:self.assertEqual(im.size,(900,680))
        with self.assertRaisesRegex(ValueError,"operator motion review"):legacy_accept(self.s,t["id"],a["sha256"])
        review=m.review_plan(self.s,t["id"],"fixture",self.checks(),"Fixture-only operator review")
        with self.assertRaisesRegex(ValueError,"approval mismatch"):m.accept(self.s,t["id"],review,"0"*64)
        accepted=m.accept(self.s,t["id"],review,review["sha256"])
        self.assertEqual(accepted["state"],"accepted")
        self.assertEqual(accepted["receipt"]["operator_review"],review)
    def test_operator_veto(self):
        t=self.pending();checks=self.checks();checks["acting"]="fail"
        with self.assertRaisesRegex(ValueError,"quality veto"):m.review_plan(self.s,t["id"],"fixture",checks,"reject")
        self.assertNotIn("visual",self.s.shot_assets(self.p,1))
    def test_short_output_no_padding(self):
        p=self.plan()
        with patch("studio.cinematic.wan_video",side_effect=lambda a,b,c,d,out,e:self.video(out,.4)):
            with self.assertRaisesRegex(ValueError,"insufficient frames"):self.generate(p)
        self.assertEqual(self.s.db.execute("SELECT state FROM cinematic_takes WHERE kind='motion'").fetchone()[0],"needs_review")
    def test_lip_sync_review_requires_timed_narration_and_manifest(self):
        from unittest.mock import Mock
        import shutil
        muse=self.root/"muse";models=muse/"models";models.mkdir(parents=True)
        (models/"fixture").write_bytes(b"not weights")
        mm=manifest(models,"musetalk","https://example.org/muse","fixture")
        real=m.source_identity
        def identity(root,engine):
            if engine=="musetalk":return {"engine":engine,"origin":"fixture","commit":"fixture"}
            return real(root,engine)
        with patch("studio.motion_review.source_identity",side_effect=identity):
            with self.assertRaisesRegex(ValueError,"bound narration"):
                m.plan(self.s,self.key,self.checkout,self.weights,self.manifest,7,muse=muse,muse_manifest=mm)
            audio=self.root/"narration.wav"
            run(["ffmpeg","-nostdin","-v","error","-f","lavfi","-i","sine=frequency=440:duration=3","-c:a","pcm_s16le",audio])
            self.s.bind(self.p,1,"narration",self.s.import_media(audio,"audio"))
            with self.assertRaisesRegex(ValueError,"manifest required"):
                m.plan(self.s,self.key,self.checkout,self.weights,self.manifest,7,muse=muse)
            p=m.plan(self.s,self.key,self.checkout,self.weights,self.manifest,7,muse=muse,muse_manifest=mm)
            def lip(checkout,video,audio,out):
                shutil.copyfile(video,out);return probe(out,"video")
            with patch("studio.cinematic.wan_video",side_effect=self.fake_wan),patch("studio.cinematic.musetalk_video",side_effect=lip):
                t=m.generate(self.s,p,p["sha256"],self.checkout,self.weights,self.manifest,muse,mm)
            checks=self.checks()
            with self.assertRaisesRegex(ValueError,"lip_sync"):m.review_plan(self.s,t["id"],"fixture",checks,"review")
            checks["lip_sync"]="pass"
            review=m.review_plan(self.s,t["id"],"fixture",checks,"fixture only")
            self.assertEqual(m.accept(self.s,t["id"],review,review["sha256"])["state"],"accepted")
    def test_changed_weights_during_generation(self):
        p=self.plan()
        def changed(*args):
            result=self.fake_wan(*args);(self.weights/"fixture").write_bytes(b"changed");return result
        with patch("studio.cinematic.wan_video",side_effect=changed):
            with self.assertRaisesRegex(ValueError,"inventory changed"):self.generate(p)
        self.assertEqual(self.s.db.execute("SELECT state FROM cinematic_takes WHERE kind='motion'").fetchone()[0],"needs_review")
        self.assertNotIn("visual",self.s.shot_assets(self.p,1))
if __name__=="__main__":unittest.main()
