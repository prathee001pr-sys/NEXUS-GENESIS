import tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from PIL import Image
from studio import target_acceptance as t,runtime
from studio.production import digest_file
from studio.native_media import run

class TargetAcceptanceTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.weights=self.root/"weights";self.weights.mkdir()
        (self.weights/"model_index.json").write_text('{"_class_name":"Flux2KleinPipeline"}')
        self.m=runtime.manifest(self.weights,"flux","https://example.org/fixture","Fixture only")
        self.hw={"available":True,"compute_pass":True,"bf16":True}
    def test_gpu_refuses_missing_compute(self):
        p=t.stage_plan("flux",self.weights,self.m)
        with patch.object(runtime,"cuda_probe",return_value={"available":False}),patch.object(runtime,"flux_smoke") as f:
            with self.assertRaisesRegex(RuntimeError,"CUDA BF16"):t.execute("flux",self.weights,self.m,p,p["sha256"],self.root/"out.png")
            f.assert_not_called()
    def test_flux_smoke_checks_actual_output_dimensions(self):
        p=t.stage_plan("flux",self.weights,self.m)
        def fake(root,m,key,out,seed):
            Image.new("RGB",(64,64),"blue").save(out)
            return {"output_sha256":digest_file(out)}
        with patch.object(runtime,"cuda_probe",return_value=self.hw),patch.object(runtime,"flux_smoke",side_effect=fake):
            with self.assertRaisesRegex(ValueError,"dimensions mismatch"):t.execute("flux",self.weights,self.m,p,p["sha256"],self.root/"out.png")
        self.assertFalse((self.root/"out.png").exists())
    def test_flux_smoke_fixture_digest_and_changed_manifest(self):
        p=t.stage_plan("flux",self.weights,self.m)
        def fake(root,m,key,out,seed):
            Image.new("RGB",(256,256),"blue").save(out)
            return {"output_sha256":digest_file(out)}
        with patch.object(runtime,"cuda_probe",return_value=self.hw),patch.object(runtime,"flux_smoke",side_effect=fake):
            out=self.root/"out.png";r=t.execute("flux",self.weights,self.m,p,p["sha256"],out)
            self.assertEqual(r["body"]["output_sha256"],digest_file(out))
            (self.weights/"model_index.json").write_text("{}")
            with self.assertRaisesRegex(ValueError,"inventory changed"):t.execute("flux",self.weights,self.m,p,p["sha256"],self.root/"other.png")
    def test_wan_motion_fixture_with_bound_input(self):
        m=runtime.manifest(self.weights,"wan","https://example.org/fixture","Fixture only")
        image=self.root/"still.png";Image.new("RGB",(64,64),"blue").save(image)
        def fake(checkout,root,img,prompt,out,seed):
            run(["ffmpeg","-nostdin","-v","error","-f","lavfi","-i","testsrc2=size=160x160:rate=25","-t","1.2","-an","-c:v","libx264","-threads","2",out])
            return {"sha256":digest_file(out)}
        with patch.object(t.motion_review,"source_identity",return_value={"engine":"wan","commit":"fixture"}),patch.object(runtime,"cuda_probe",return_value=self.hw),patch.object(t.native_media,"wan_video",side_effect=fake):
            p=t.stage_plan("wan",self.weights,m,self.root,image)
            out=self.root/"motion.mp4";r=t.execute("wan",self.weights,m,p,p["sha256"],out,self.root,image)
            self.assertEqual(r["body"]["metrics"]["seconds"],1.2)
            Image.new("RGB",(64,64),"red").save(image)
            with self.assertRaisesRegex(ValueError,"plan changed"):t.execute("wan",self.weights,m,p,p["sha256"],self.root/"new.mp4",self.root,image)
    def test_muse_rejects_mismatched_timing(self):
        models=self.root/"models";models.mkdir();(models/"fixture").write_text("model fixture")
        m=runtime.manifest(models,"musetalk","https://example.org/fixture","Fixture only")
        video=self.root/"v.mp4";audio=self.root/"a.wav"
        run(["ffmpeg","-nostdin","-v","error","-f","lavfi","-i","testsrc2=size=64x64:rate=25","-t","1","-an","-c:v","libx264","-threads","2",video])
        run(["ffmpeg","-nostdin","-v","error","-f","lavfi","-i","sine=frequency=440:duration=2",audio])
        with patch.object(t.motion_review,"source_identity",return_value={"engine":"musetalk","commit":"fixture"}):
            with self.assertRaisesRegex(ValueError,"duration must match"):t.stage_plan("musetalk",models,m,self.root,None,video,audio)
if __name__=="__main__":unittest.main()
