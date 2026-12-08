import http.server
import json
import shutil
import tempfile
import threading
import unittest
import wave
from pathlib import Path
from unittest.mock import patch
from studio.native_media import AceStep, normalize_audio, wan_command, whisper_subtitles, probe
from studio.native_attach import normalize_shot, song_shot, attach
from studio.production import ProductionStudio


def tone(path):
    with wave.open(str(path),'wb') as f:
        f.setparams((1,2,16000,0,'NONE','not compressed'))
        f.writeframes(b'\x00\x01'*16000)


class NativeTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),'FFmpeg required')
    def test_real_audio(self):
        with tempfile.TemporaryDirectory() as d:
            src=Path(d)/'source.wav'; dst=Path(d)/'out.wav'; tone(src)
            r=normalize_audio(src,dst)
            self.assertEqual(r['kind'],'audio'); self.assertEqual(len(r['sha256']),64)
            with self.assertRaises(ValueError): normalize_audio(src,dst)
            with self.assertRaises(ValueError): probe(dst,'video')
    def test_wan_args(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)
            for n in ('generate.py','hero.png','weights.bin'): (p/n).write_bytes(b'fixture')
            cmd=wan_command(p,p,p/'hero.png','same fictional hero',p/'out.mp4',7)
            self.assertEqual(cmd[cmd.index('--task')+1],'ti2v-5B')
            self.assertIn('--convert_model_dtype',cmd)
            self.assertEqual(cmd[cmd.index('--base_seed')+1],'7')
            with self.assertRaises(ValueError): wan_command(p,p,p/'hero.png','',p/'out.mp4',7)
    def test_whisper_requires_local_model(self):
        with tempfile.TemporaryDirectory() as d:
            src=Path(d)/'a.wav'; src.write_bytes(b'fixture')
            with self.assertRaises(FileNotFoundError): whisper_subtitles(src,Path(d)/'missing.pt',Path(d)/'out.srt')
    def test_ace_submit(self):
        a=AceStep()
        with patch.object(a,'request',return_value={'task_id':'abc'}) as req:
            self.assertEqual(a.submit('Original instrumental','',30),'abc')
            self.assertEqual(req.call_args.args[0],'/release_task')
            self.assertEqual(req.call_args.args[1]['audio_duration'],30)
            with self.assertRaises(ValueError): a.submit('x','',601)
            self.assertEqual(req.call_count,1)
    def test_ace_status(self):
        a=AceStep()
        for status in (0,2):
            with patch.object(a,'request',return_value=[{'task_id':'abc','status':status}]): self.assertEqual(a.poll('abc')['files'],[])
        for url,valid in [('/v1/audio?path=a.wav',True),('https://example.com/v1/audio?path=a',False)]:
            with patch.object(a,'request',return_value=[{'task_id':'abc','status':1,'result':json.dumps([{'file':url}])}]):
                if valid: self.assertEqual(a.poll('abc')['files'],[url])
                else:
                    with self.assertRaises(ValueError): a.poll('abc')
        with patch.object(a,'request',return_value=[{'task_id':'wrong','status':1}]):
            with self.assertRaises(ValueError): a.poll('abc')
    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),'FFmpeg required')
    def test_attach_real_audio_and_reopen(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'tone.wav'; tone(path); root=Path(d)/'workspace'
            s=ProductionStudio(root); p=s.create('synthetic'); s.add_scene(p,1,'scene',2)
            try:
                r=normalize_shot(s,p,1,'narration',path)
                with self.assertRaises(ValueError): normalize_shot(s,p,1,'narration',path)
                self.assertEqual(s.shot_assets(p,1)['narration']['sha256'],r['sha256'])
            finally: s.db.close()
            s=ProductionStudio(root)
            try:
                self.assertEqual(s.shot_assets(p,1)['narration']['sha256'],r['sha256'])
                receipt=json.loads(s.db.execute('SELECT receipt FROM native_receipts').fetchone()[0]); self.assertEqual(receipt['sha256'],r['sha256']); self.assertNotIn('path',receipt)
            finally: s.db.close()
    @unittest.skipUnless(shutil.which('ffprobe'),'ffprobe required')
    def test_ace_real_http_download_and_attach(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'tone.wav'; tone(path); audio=path.read_bytes()
            class Fixture(http.server.BaseHTTPRequestHandler):
                def log_message(self,*args): pass
                def do_POST(self):
                    data=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                    if self.path=='/release_task': result={'task_id':'local-test'}
                    elif self.path=='/query_result' and data['task_id_list']==['local-test']:
                        result=[{'task_id':'local-test','status':1,'result':json.dumps([{'file':'/v1/audio?path=sample.wav'}])}]
                    else: self.send_error(400); return
                    out=json.dumps({'code':200,'data':result,'error':None}).encode(); self.send_response(200); self.send_header('Content-Length',str(len(out))); self.end_headers(); self.wfile.write(out)
                def do_GET(self):
                    if self.path!='/v1/audio?path=sample.wav': self.send_error(404); return
                    self.send_response(200); self.send_header('Content-Length',str(len(audio))); self.end_headers(); self.wfile.write(audio)
            server=http.server.ThreadingHTTPServer(('127.0.0.1',0),Fixture)
            t=threading.Thread(target=server.serve_forever,daemon=True); t.start()
            s=ProductionStudio(Path(d)/'workspace')
            try:
                p=s.create('fixture'); s.add_scene(p,1,'synthetic scene',2); a=AceStep(server.server_port)
                task=a.submit('Original track','',10); result=song_shot(s,p,1,a,task,0)
                self.assertEqual(s.shot_assets(p,1)['music']['sha256'],result['sha256'])
                receipt=json.loads(s.db.execute('SELECT receipt FROM native_receipts').fetchone()[0]); self.assertEqual(receipt['task_id'],task)
            finally: s.db.close(); server.shutdown(); server.server_close(); t.join()
    @unittest.skipUnless(shutil.which('ffprobe'),'ffprobe required')
    def test_reject_wrong_digest(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'tone.wav'; tone(path); s=ProductionStudio(Path(d)/'workspace')
            try:
                p=s.create('fixture'); s.add_scene(p,1,'scene',2)
                with self.assertRaises(ValueError): attach(s,p,1,'music',path,{'sha256':'0'*64})
                self.assertEqual(s.shot_assets(p,1),{})
            finally: s.db.close()

if __name__=='__main__': unittest.main()
