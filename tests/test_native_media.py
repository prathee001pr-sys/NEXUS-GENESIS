import json
import shutil
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch
from studio.native_media import AceStep, normalize_audio, wan_command, whisper_subtitles, probe

class NativeTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg required")
    def test_real_audio(self):
        with tempfile.TemporaryDirectory() as d:
            src = Path(d) / "source.wav"
            dst = Path(d) / "out.wav"
            with wave.open(str(src), "wb") as f:
                f.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
                f.writeframes(b"\x00\x01" * 16000)
            r = normalize_audio(src, dst)
            self.assertEqual(r["kind"], "audio")
            self.assertEqual(len(r["sha256"]), 64)
            self.assertTrue(dst.exists())
            with self.assertRaises(ValueError):
                normalize_audio(src, dst)
            with self.assertRaises(ValueError):
                probe(dst, "video")

    def test_wan_args(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)
            for n in ("generate.py", "hero.png", "weights.bin"):
                (p/n).write_bytes(b"fixture")
            cmd = wan_command(p, p, p/"hero.png", "same fictional hero", p/"out.mp4", 7)
            self.assertEqual(cmd[cmd.index("--task")+1], "ti2v-5B")
            self.assertEqual(cmd[cmd.index("--base_seed")+1], "7")
            with self.assertRaises(ValueError):
                wan_command(p, p, p/"hero.png", "", p/"out.mp4", 7)

    def test_whisper_requires_local_model(self):
        with tempfile.TemporaryDirectory() as d:
            src = Path(d)/"a.wav"
            src.write_bytes(b"fixture")
            with self.assertRaises(FileNotFoundError):
                whisper_subtitles(src, Path(d)/"missing.pt", Path(d)/"out.srt")

    def test_ace_submit(self):
        a = AceStep()
        with patch.object(a, "request", return_value={"task_id":"abc"}) as req:
            self.assertEqual(a.submit("Original instrumental", "", 30), "abc")
            self.assertEqual(req.call_args.args[0], "/release_task")
            self.assertEqual(req.call_args.args[1]["audio_duration"], 30)
            with self.assertRaises(ValueError):
                a.submit("x", "", 601)
            self.assertEqual(req.call_count, 1)

    def test_ace_status(self):
        a = AceStep()
        for status in (0, 2):
            with patch.object(a, "request", return_value=[{"task_id":"abc","status":status}]):
                self.assertEqual(a.poll("abc")["files"], [])
        with patch.object(a, "request", return_value=[{"task_id":"abc","status":1,
                "result":json.dumps([{"file":"/v1/audio?path=fixture.wav"}])}]):
            self.assertEqual(a.poll("abc")["files"], ["/v1/audio?path=fixture.wav"])
        with patch.object(a, "request", return_value=[{"task_id":"abc","status":1,
                "result":json.dumps([{"file":"https://example.com/v1/audio?path=a"}])}]):
            with self.assertRaises(ValueError):
                a.poll("abc")
        with patch.object(a, "request", return_value=[{"task_id":"wrong","status":1}]):
            with self.assertRaises(ValueError):
                a.poll("abc")

if __name__ == "__main__":
    unittest.main()
