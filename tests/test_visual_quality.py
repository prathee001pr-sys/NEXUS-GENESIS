import importlib.util,shutil,subprocess,tempfile,unittest
from pathlib import Path
from studio.visual_quality import inspect_video
@unittest.skipUnless(importlib.util.find_spec('cv2') and shutil.which('ffmpeg') and shutil.which('ffprobe'),'requires OpenCV/FFmpeg')
class VisualTests(unittest.TestCase):
    def setUp(self):self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
    def tearDown(self):self.tmp.cleanup()
    def make(self,source):
        path=self.root/'test.mp4';subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i',source,'-t','2','-c:v','libx264','-threads','1',str(path)],check=True,capture_output=True,timeout=20);return path
    def test_dark_static(self):
        r=inspect_video(self.make('color=black:s=64x64:r=25'),4);self.assertEqual(r['samples_decoded'],4);self.assertEqual(len(r['review_flags']),2);self.assertIn('No face identity',r['limitations'])
    def test_motion(self):
        r=inspect_video(self.make('testsrc2=s=64x64:r=25'),4);self.assertEqual(r['samples_decoded'],4);self.assertGreater(max(f['sample_change'] or 0 for f in r['frames']),.1)
    def test_bound(self):
        with self.assertRaises(ValueError):inspect_video('unused',65)
