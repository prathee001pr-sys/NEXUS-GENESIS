import json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from PIL import Image
from studio.production import ProductionStudio,digest_file
from studio.runtime import manifest
from studio.gpu_reference import reference_plan,generate
from studio.creative_attach import accept_reference

class GPUReferenceTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.s=ProductionStudio(self.root/"workspace");self.addCleanup(self.s.db.close)
        script=json.loads((Path(__file__).parents[1]/"studio/example_screenplay.json").read_text())
        self.p=self.s.import_screenplay(script)
        self.model=self.root/"model";self.model.mkdir()
        (self.model/"model_index.json").write_text('{"_class_name":"Flux2KleinPipeline"}')
        (self.model/"fixture.safetensors").write_bytes(b"synthetic fixture, not weights")
        self.m=manifest(self.model,"flux","https://example.org/fixture","synthetic model fixture")
    def plan(self,angle="front"):
        return reference_plan(self.s,self.p,"arjun",angle,self.model,self.m,self.m["sha256"],7)
    def generate(self,p):
        return generate(self.s,self.model,self.m,p,p["sha256"])
    def fake(self,root,prompt,out,seed,references,width,height):
        Image.new("RGB",(width,height),"blue" if not references else "red").save(out)
        return {"sha256":digest_file(out),"engine":"FLUX.2 Klein","seed":seed,"reference_sha256":[digest_file(p) for p in references],"model_index_sha256":digest_file(root/"model_index.json")}
    def test_no_gpu_no_generation(self):
        p=self.plan()
        with patch("studio.gpu_reference.cuda_probe",return_value={"available":False}),patch("studio.gpu_reference.flux_image") as f:
            with self.assertRaisesRegex(RuntimeError,"CUDA"):self.generate(p)
            f.assert_not_called()
    def test_wrong_review_no_generation(self):
        p=self.plan()
        with patch("studio.gpu_reference.cuda_probe") as f:
            with self.assertRaisesRegex(ValueError,"approval mismatch"):generate(self.s,self.model,self.m,p,"0"*64)
            f.assert_not_called()
    def test_modified_weights_no_generation(self):
        p=self.plan();(self.model/"fixture.safetensors").write_bytes(b"changed")
        with patch("studio.gpu_reference.cuda_probe") as f:
            with self.assertRaisesRegex(ValueError,"inventory changed"):self.generate(p)
            f.assert_not_called()
    def test_pending_front_then_approved_side(self):
        with self.assertRaisesRegex(ValueError,"reviewed front"):self.plan("left")
        p=self.plan();hw={"available":True,"compute_pass":True,"bf16":True,"name":"fixture"}
        with patch("studio.gpu_reference.cuda_probe",return_value=hw),patch("studio.gpu_reference.flux_image",side_effect=self.fake) as f:
            r=self.generate(p)
            self.assertEqual(r["state"],"pending")
            with self.assertRaisesRegex(ValueError,"already recorded"):self.generate(p)
            with self.assertRaisesRegex(ValueError,"reviewed front"):self.plan("left")
            accept_reference(self.s,r["candidate"],r["sha256"])
            side=self.plan("left");r2=self.generate(side)
            self.assertEqual(len(f.call_args.kwargs["references"]),1)
            self.assertEqual(r2["model_manifest_sha256"],self.m["sha256"])
    def test_model_change_during_generation(self):
        p=self.plan()
        def change(*args,**kwargs):
            r=self.fake(*args,**kwargs);(self.model/"fixture.safetensors").write_bytes(b"changed");return r
        with patch("studio.gpu_reference.cuda_probe",return_value={"available":True,"compute_pass":True,"bf16":True}),patch("studio.gpu_reference.flux_image",side_effect=change):
            with self.assertRaisesRegex(ValueError,"inventory changed"):self.generate(p)
        self.assertEqual(self.s.db.execute("SELECT state FROM gpu_reference_jobs").fetchone()[0],"needs_review")
        self.assertEqual(self.s.db.execute("SELECT COUNT(*) FROM reference_candidates").fetchone()[0],0)
    def test_wrong_reference_receipt_rejected(self):
        p=self.plan()
        def bad(*args,**kwargs):
            r=self.fake(*args,**kwargs);r["reference_sha256"]=["wrong"];return r
        with patch("studio.gpu_reference.cuda_probe",return_value={"available":True,"compute_pass":True,"bf16":True}),patch("studio.gpu_reference.flux_image",side_effect=bad):
            with self.assertRaisesRegex(ValueError,"provenance"):self.generate(p)
        self.assertEqual(self.s.db.execute("SELECT state FROM gpu_reference_jobs").fetchone()[0],"needs_review")
        self.assertEqual(self.s.db.execute("SELECT COUNT(*) FROM reference_candidates").fetchone()[0],0)
if __name__=="__main__":unittest.main()
