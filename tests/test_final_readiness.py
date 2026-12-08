import tempfile,unittest
from pathlib import Path
from studio.dashboard_ops import byte_range,Worker
from scripts.assembly_benchmark import benchmark

class FinalReadinessTests(unittest.TestCase):
    def test_empty_and_invalid_range(self):
        self.assertEqual(byte_range(None,0),(0,-1,False))
        for header in ("bytes=0-","bytes=-5","bytes=0-3"):
            with self.assertRaises(ValueError):byte_range(header,0)
        for header in ("bytes=1-0","bytes=20-","bytes=-0","bytes=0-1,3-5","bytes="+"1"*200+"-"):
            with self.assertRaises(ValueError):byte_range(header,20)
        self.assertEqual(byte_range("bytes=-5",20),(15,19,True))
        self.assertEqual(byte_range("bytes=10-99",20),(10,19,True))
    def test_synthetic_benchmark_and_restore(self):
        with tempfile.TemporaryDirectory() as d:
            r=benchmark(Path(d)/"run",6,1)
            self.assertEqual(r["video_frames"],150)
            self.assertEqual(r["cache_hits"],4)
            self.assertTrue(r["restore_verified"])
    def test_worker_failure_record(self):
        with tempfile.TemporaryDirectory() as d:
            w=Worker(Path(d)/"workspace")
            def fail(s):raise RuntimeError("fixture failure")
            w.start("fixture","a"*64,fail);w.thread.join(10)
            self.assertFalse(w.busy());self.assertEqual(w.state()["state"],"needs_review")
if __name__=="__main__":unittest.main()
