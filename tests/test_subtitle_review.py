import tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from studio.production import ProductionStudio
from studio.runtime import manifest
from studio.native_media import run
from studio import subtitle_review as m

class SubtitleReviewTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.s=ProductionStudio(self.root/"workspace");self.addCleanup(self.s.db.close)
        audio=self.root/"audio.wav"
        run(["ffmpeg","-nostdin","-v","error","-f","lavfi","-i","sine=frequency=440:duration=3","-c:a","pcm_s16le",audio])
        self.asset=self.s.import_media(audio,"audio")
        self.model=self.root/"weights";self.model.mkdir();(self.model/"fixture.pt").write_bytes(b"not actual weights")
        self.manifest=manifest(self.model,"whisper","https://example.org/fixture","test fixture only")
        self.raw="1\n00:00:00,000 --> 00:00:01,000\nनमस्त\n\n2\n00:00:01,000 --> 00:00:03,000\nआज मोसम साफ है\n"
    def plan(self):
        return m.plan(self.s,self.asset,self.model,self.manifest,self.manifest["sha256"],"fixture.pt","hi")
    def fake(self,source,model,out,lang):
        out.write_text(self.raw,encoding="utf-8")
    def transcribe(self,p):
        return m.transcribe(self.s,self.model,self.manifest,p,p["sha256"])
    def pending(self):
        with patch("studio.subtitle_review.whisper_subtitles",side_effect=self.fake):return self.transcribe(self.plan())
    def test_corrected_srt_preserves_timing_and_original(self):
        r=self.pending();key=r["id"]
        with self.assertRaisesRegex(ValueError,"reviewed subtitles"):m.export(self.s,key,self.root/"out.srt")
        review=m.review_plan(self.s,key,"fixture",["नमस्ते","आज मौसम साफ है"])
        with self.assertRaisesRegex(ValueError,"approval mismatch"):m.approve(self.s,review,"0"*64)
        accepted=m.approve(self.s,review,review["sha256"])
        self.assertEqual(accepted["draft"]["raw"],self.raw)
        out=self.root/"out.srt";m.export(self.s,key,out)
        cues=m.parse_srt(out.read_text(),3000)
        self.assertEqual([x["text"] for x in cues],["नमस्ते","आज मौसम साफ है"])
        self.assertEqual([(x["start_ms"],x["end_ms"]) for x in cues],[(0,1000),(1000,3000)])
        with self.assertRaises(ValueError):m.export(self.s,key,out)
    def test_reject_invalid_timing_and_markup(self):
        for raw in [self.raw.replace("00:00:03,000","00:00:05,000"),self.raw.replace("2\n00:00:01,000","2\n00:00:00,500"),self.raw.replace("नमस्त","<b>नमस्त</b>"),self.raw.replace("\n2\n","\n3\n")]:
            with self.assertRaises(ValueError):m.parse_srt(raw,3000)
    def test_require_all_corrections(self):
        r=self.pending()
        for corrections in [["only one"],["hello\nbad","okay"],["<i>hi</i>","okay"]]:
            with self.assertRaises(ValueError):m.review_plan(self.s,r["id"],"fixture",corrections)
    def test_changed_weights_block_inference(self):
        p=self.plan();(self.model/"fixture.pt").write_bytes(b"changed")
        with patch("studio.subtitle_review.whisper_subtitles") as f:
            with self.assertRaisesRegex(ValueError,"inventory changed"):self.transcribe(p)
            f.assert_not_called()
    def test_duplicate_and_failed_run_not_retried(self):
        p=self.plan()
        with patch("studio.subtitle_review.whisper_subtitles",side_effect=RuntimeError("fixture")):
            with self.assertRaises(RuntimeError):self.transcribe(p)
        self.assertEqual(m.status(self.s,p["sha256"])["state"],"needs_review")
        with self.assertRaisesRegex(ValueError,"already recorded"):self.transcribe(p)
    def test_changed_source_blocks_export(self):
        r=self.pending();review=m.review_plan(self.s,r["id"],"fixture",["नमस्ते","आज मौसम साफ है"])
        m.approve(self.s,review,review["sha256"])
        self.s.asset(self.asset)["path"].write_bytes(b"tampered")
        with self.assertRaisesRegex(ValueError,"asset integrity"):m.export(self.s,r["id"],self.root/"out.srt")
    def test_changed_draft_detected(self):
        r=self.pending()
        with self.s.db:self.s.db.execute("UPDATE subtitle_reviews SET body=replace(body,'नमस्त','changed') WHERE id=?",(r["id"],))
        with self.assertRaisesRegex(ValueError,"evidence integrity"):m.status(self.s,r["id"])
if __name__=="__main__":unittest.main()
