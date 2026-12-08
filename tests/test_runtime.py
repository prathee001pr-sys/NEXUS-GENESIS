import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from studio.runtime import manifest,verify_manifest,preflight,file_inventory,model_file,whisper_smoke,flux_smoke,check_srt
from studio.production import digest_file

class RuntimeTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.models=self.root/"models";self.models.mkdir()
        (self.models/"tiny.pt").write_bytes(b"test only, not model weights")
    def manifest(self,engine="whisper"):
        return manifest(self.models,engine,"https://example.org/model","fixture license review, not real weights")
    def test_exact_inventory_and_approval(self):
        p=self.manifest()
        self.assertEqual(p["body"]["files"]["tiny.pt"]["sha256"],digest_file(self.models/"tiny.pt"))
        self.assertEqual(verify_manifest(self.models,p,p["sha256"])["engine"],"whisper")
        with self.assertRaisesRegex(ValueError,"approval mismatch"):verify_manifest(self.models,p,"0"*64)
        with self.assertRaisesRegex(ValueError,"engine or schema"):verify_manifest(self.models,p,p["sha256"],"flux")
    def test_modified_model_rejected(self):
        p=self.manifest();(self.models/"tiny.pt").write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError,"inventory changed"):verify_manifest(self.models,p,p["sha256"])
    def test_added_file_rejected(self):
        p=self.manifest();(self.models/"extra").write_bytes(b"new")
        with self.assertRaisesRegex(ValueError,"inventory changed"):verify_manifest(self.models,p,p["sha256"])
    def test_symlink_rejected(self):
        (self.models/"link").symlink_to(self.models/"tiny.pt")
        with self.assertRaisesRegex(ValueError,"regular model"):file_inventory(self.models)
    def test_unlisted_weight_rejected(self):
        p=self.manifest()
        with self.assertRaises(ValueError):model_file(self.models,p["body"],"../secret")
    def test_preflight_reports_actual_binaries_and_cuda_separately(self):
        with patch("studio.runtime.cuda_probe",return_value={"available":False,"reason":"fixture"}):
            r=preflight(self.root)
        self.assertTrue(r["binaries"]["ffmpeg"])
        self.assertFalse(r["cuda"]["available"])
        self.assertIn("not established",r["scope"])
    def test_whisper_smoke_contract_only(self):
        p=self.manifest()
        def fake(source,weights,out,language):
            self.assertTrue(source.is_file());self.assertEqual(weights,self.models/"tiny.pt")
            out.write_text("1\n00:00:00,000 --> 00:00:01,000\nFixture speech.\n")
        with patch("studio.runtime.whisper_subtitles",side_effect=fake):
            r=whisper_smoke(self.models,p,p["sha256"],"tiny.pt",self.root/"out.srt")
        self.assertEqual(r["transcript"],"Fixture speech.")
        self.assertEqual(r["output_sha256"],digest_file(self.root/"out.srt"))
    def test_empty_transcript_rejected(self):
        p=self.root/"empty.srt";p.write_text("1\n00:00:00,000 --> 00:00:01,000\n")
        with self.assertRaisesRegex(ValueError,"empty smoke"):check_srt(p)
    def test_flux_requires_actual_cuda_probe(self):
        (self.models/"model_index.json").write_text('{"_class_name":"Flux2KleinPipeline"}')
        p=self.manifest("flux")
        with patch("studio.runtime.cuda_probe",return_value={"available":True,"compute_pass":False,"bf16":True}),patch("studio.runtime.flux_image") as model:
            with self.assertRaisesRegex(RuntimeError,"CUDA/BF16"):flux_smoke(self.models,p,p["sha256"],self.root/"out.png")
            model.assert_not_called()

if __name__=="__main__":unittest.main()
