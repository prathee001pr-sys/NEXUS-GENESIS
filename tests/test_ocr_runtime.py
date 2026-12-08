import json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from PIL import Image
from studio.production import ProductionStudio,digest_file
from studio.runtime import manifest
from studio.ocr_runtime import plan,execute,NAMES
from studio.editing import get_transcript,approve_transcript,export_transcript
from studio.documentary import sha

class OCRRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.s=ProductionStudio(self.root/"workspace");self.addCleanup(self.s.db.close)
        img=self.root/"image.png";Image.new("RGB",(64,64),"white").save(img);self.a=self.s.import_media(img,"image")
        self.det=self.root/"det";self.rec=self.root/"rec"
        self.manifests=[]
        for path,name in zip((self.det,self.rec),NAMES):
            path.mkdir()
            for f in ("inference.json","inference.yml","inference.pdiparams"):(path/f).write_bytes(b"fixture, not weights")
            self.manifests.append(manifest(path,"paddleocr","https://huggingface.co/PaddlePaddle/"+name+"/tree/fixture","test"))
        self.v=patch("studio.ocr_runtime.version",return_value="fixture");self.v.start();self.addCleanup(self.v.stop)
    def plan(self):return plan(self.s,self.a,self.det,self.rec,*self.manifests)
    def execute(self,p):return execute(self.s,self.det,self.rec,*self.manifests,p,p["sha256"])
    def fake(self,source,det,rec,out,**kwargs):
        self.assertEqual(kwargs["model_names"],NAMES)
        out.write_text(json.dumps({"source_sha256":digest_file(source),"lines":[{"text":"नमस्ते","confidence":.95}]}),encoding="utf-8")
        return {"sha256":digest_file(out)}
    def test_runtime_bound_readonly_transcript(self):
        p=self.plan()
        with patch("studio.editing.ocr_image",side_effect=self.fake):
            r=self.execute(p)
        self.assertEqual(r["body"]["runtime"],p)
        self.assertEqual(r["body"]["source_sha256"],self.s.asset(self.a)["sha256"])
        body={"source_record":r["id"],"reviewer":"fixture","transcription":["नमस्ते"]}
        approve_transcript(self.s,r["id"],"fixture",body["transcription"],sha(body))
        out=self.root/"reviewed.txt";export_transcript(self.s,r["id"],out)
        self.assertIn("NOT THE ORIGINAL DOCUMENT",out.read_text())
    def test_approval_before_inference(self):
        p=self.plan()
        with patch("studio.editing.ocr_image") as f:
            with self.assertRaisesRegex(ValueError,"approval mismatch"):
                execute(self.s,self.det,self.rec,*self.manifests,p,"0"*64)
            f.assert_not_called()
    def test_model_mutation_before_inference(self):
        p=self.plan();(self.rec/"inference.pdiparams").write_bytes(b"changed")
        with patch("studio.editing.ocr_image") as f:
            with self.assertRaisesRegex(ValueError,"inventory changed"):self.execute(p)
            f.assert_not_called()
    def test_model_mutation_during_inference(self):
        p=self.plan()
        def changed(*args,**kwargs):
            r=self.fake(*args,**kwargs);(self.det/"inference.yml").write_bytes(b"changed");return r
        with patch("studio.editing.ocr_image",side_effect=changed):
            with self.assertRaisesRegex(ValueError,"inventory changed"):self.execute(p)
        exists=self.s.db.execute("SELECT 1 FROM sqlite_master WHERE name='ocr_transcripts'").fetchone()
        if exists:self.assertEqual(self.s.db.execute("SELECT COUNT(*) FROM ocr_transcripts").fetchone()[0],0)
    def test_missing_runtime_rejected(self):
        with patch("studio.ocr_runtime.version",return_value=None):
            p=self.plan()
            with patch("studio.editing.ocr_image") as f:
                with self.assertRaisesRegex(RuntimeError,"runtime missing"):self.execute(p)
                f.assert_not_called()
    def test_incomplete_model_rejected(self):
        (self.det/"inference.yml").unlink()
        self.manifests[0]=manifest(self.det,"paddleocr","https://huggingface.co/PaddlePaddle/"+NAMES[0]+"/tree/fixture","test")
        with self.assertRaisesRegex(ValueError,"incomplete"):self.plan()
if __name__=="__main__":unittest.main()
