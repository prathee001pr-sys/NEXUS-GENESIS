import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from PIL import Image
from studio.production import ProductionStudio,digest_file,probe
from studio.native_media import run
from studio.documentary import sha
from studio.editing import edit_plan,execute_edit,approve_edit,bind_variant,variant,transcript,approve_transcript,export_transcript

class EditingTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.s=ProductionStudio(self.root/"workspace");self.addCleanup(self.s.db.close)
        self.project=self.s.import_screenplay(json.loads((Path(__file__).parents[1]/"studio/example_screenplay.json").read_text()))
        self.image=self.root/"source.png"
        Image.new("RGB",(160,120),(180,60,30)).save(self.image)
        self.aid=self.s.import_media(self.image,"image")
    def options(self,**kw):
        return {"crop":[10,10,110,90],"rotate":90,"width":128,"height":192,"brightness":1.1,"contrast":1.05,"sharpness":1.2,"grayscale":True,**kw}
    def edit(self):
        o=self.options();p=edit_plan(self.s,self.aid,"image",o)
        return execute_edit(self.s,self.aid,"image",o,p["sha256"])
    def test_real_image_edit_and_original_preserved(self):
        before=digest_file(self.s.asset(self.aid)["path"])
        v=self.edit();self.assertEqual(v["state"],"pending")
        with Image.open(self.s.asset(v["asset"])["path"]) as im:
            self.assertEqual(im.size,(128,192));r,g,b=im.getpixel((64,96));self.assertEqual(r,g);self.assertEqual(g,b)
        self.assertEqual(before,digest_file(self.s.asset(self.aid)["path"]))
        self.assertNotEqual(v["output_sha256"],before)
    def test_invalid_image_options(self):
        for o in (self.options(crop=[0,0,1000,80]),self.options(rotate=1),self.options(width=9000),self.options(contrast=float("nan"))):
            with self.assertRaises(ValueError):edit_plan(self.s,self.aid,"image",o)
    def test_wrong_approval_no_edit(self):
        with patch("studio.editing.edit_image") as f:
            with self.assertRaisesRegex(ValueError,"approval mismatch"):execute_edit(self.s,self.aid,"image",self.options(),"0"*64)
            f.assert_not_called()
    def test_approval_and_explicit_attachment(self):
        v=self.edit()
        with self.assertRaises(ValueError):bind_variant(self.s,v["id"],self.project,1)
        with self.assertRaises(ValueError):approve_edit(self.s,v["id"],"0"*64,"reviewer")
        approve_edit(self.s,v["id"],v["output_sha256"],"reviewer")
        bind_variant(self.s,v["id"],self.project,1)
        self.assertEqual(self.s.shot_assets(self.project,1)["visual"]["sha256"],v["output_sha256"])
        with self.assertRaises(ValueError):bind_variant(self.s,v["id"],self.project,1)
    def test_duplicate_and_tampered_source(self):
        v=self.edit()
        with self.assertRaisesRegex(ValueError,"already recorded"):self.edit()
        self.s.asset(self.aid)["path"].write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError,"integrity"):approve_edit(self.s,v["id"],v["output_sha256"],"reviewer")
    def video(self):
        f=self.root/"source.mp4"
        run(["ffmpeg","-nostdin","-v","error","-f","lavfi","-i","testsrc2=s=160x120:r=25","-f","lavfi","-i","sine=frequency=440","-t","1.2","-threads","2","-c:v","libx264","-c:a","aac",f])
        return self.s.import_media(f,"video")
    def test_real_video_trim_reframe(self):
        aid=self.video();o={"start_ms":200,"end_ms":1000,"aspect":"vertical","fit":"cover","look":"warm","audio":"discard"}
        p=edit_plan(self.s,aid,"video",o);v=execute_edit(self.s,aid,"video",o,p["sha256"])
        meta=probe(self.s.asset(v["asset"])["path"])
        self.assertEqual((meta["streams"][0]["width"],meta["streams"][0]["height"]),(720,1280))
        self.assertAlmostEqual(float(meta["format"]["duration"]),.8,places=1)
        self.assertFalse(any(x["codec_type"]=="audio" for x in meta["streams"]))
        self.assertTrue(any(x["codec_type"]=="audio" for x in self.s.asset(aid)["metadata"]["streams"]))
    def test_invalid_video_trim(self):
        aid=self.video();o={"start_ms":0,"end_ms":800,"aspect":"square","fit":"contain","look":"mono","audio":"keep"}
        with self.assertRaisesRegex(ValueError,"discard"):edit_plan(self.s,aid,"video",o)
        o["audio"]="discard";o["end_ms"]=801
        with self.assertRaisesRegex(ValueError,"25fps"):edit_plan(self.s,aid,"video",o)
    def ocr(self):
        def fake(source,detection,recognition,out):
            out.write_text(json.dumps({"source_sha256":digest_file(source),"lines":[{"text":"नमस्ते","confidence":.98},{"text":"Example","confidence":.7}]}))
            return {"sha256":digest_file(out)}
        with patch("studio.editing.ocr_image",side_effect=fake):
            return transcript(self.s,self.aid,"fixture","fixture")
    def test_ocr_review_and_labeled_export(self):
        r=self.ocr();self.assertEqual(r["low_confidence_lines"],[2]);out=self.root/"transcript.txt"
        with self.assertRaises(ValueError):export_transcript(self.s,r["id"],out)
        corrections=["नमस्ते","Example"]
        review={"source_record":r["id"],"reviewer":"fixture","transcription":corrections}
        approve_transcript(self.s,r["id"],"fixture",corrections,sha(review))
        export_transcript(self.s,r["id"],out)
        self.assertIn("NOT THE ORIGINAL DOCUMENT",out.read_text())
        self.assertIn("नमस्ते",out.read_text())
        with self.assertRaises(FileExistsError):export_transcript(self.s,r["id"],out)
    def test_ocr_review_requires_every_line(self):
        r=self.ocr()
        with self.assertRaises(ValueError):approve_transcript(self.s,r["id"],"fixture",["only one"],"0"*64)
        with self.assertRaisesRegex(ValueError,"digest mismatch"):approve_transcript(self.s,r["id"],"fixture",["one","two"],"0"*64)
    def test_ocr_tampered_review_rejected(self):
        r=self.ocr();corrections=["नमस्ते","Example"]
        review={"source_record":r["id"],"reviewer":"fixture","transcription":corrections}
        approve_transcript(self.s,r["id"],"fixture",corrections,sha(review))
        raw=self.s.db.execute("SELECT review FROM ocr_transcripts WHERE id=?",(r["id"],)).fetchone()[0]
        envelope=json.loads(raw);envelope["body"]["transcription"][1]="changed"
        with self.s.db:self.s.db.execute("UPDATE ocr_transcripts SET review=? WHERE id=?",(json.dumps(envelope),r["id"]))
        with self.assertRaisesRegex(ValueError,"review integrity"):export_transcript(self.s,r["id"],self.root/"out.txt")
    def test_ocr_rejects_changed_source(self):
        r=self.ocr();self.s.asset(self.aid)["path"].write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError,"integrity"):approve_transcript(self.s,r["id"],"fixture",["one","two"],"0"*64)
if __name__=="__main__":unittest.main()
