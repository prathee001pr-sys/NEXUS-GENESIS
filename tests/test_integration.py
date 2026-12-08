import copy,json,tempfile,threading,unittest,shutil,subprocess,urllib.parse
from pathlib import Path
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from studio.integration import EngineComfy,IntegratedStudio,inspect_workflow,instantiate,structured_draft,sha
from studio.providers import Ollama

SAMPLE=json.loads((Path(__file__).parents[1]/'studio/example_screenplay.json').read_text())
INVENTORY={'Image':{'input':{'required':{'model':[['klein4b']], 'text':['STRING']}},'output':['IMAGE']},'Save':{'input':{'required':{'image':['IMAGE']}},'output':[],'output_node':True}}
WORKFLOW={'1':{'class_type':'Image','inputs':{'model':'klein4b','text':'original'}},'2':{'class_type':'Save','inputs':{'image':['1',0]}}}
class Validation(unittest.TestCase):
    def test_good(self):self.assertEqual(inspect_workflow(WORKFLOW,INVENTORY,['Image','Save'])['workflow_sha'],sha(WORKFLOW))
    def test_missing_class(self):
        with self.assertRaises(ValueError):inspect_workflow(WORKFLOW,INVENTORY,['Image'])
    def test_paid_node(self):
        inv=copy.deepcopy(INVENTORY);inv['Image']['api_node']=True
        with self.assertRaises(ValueError):inspect_workflow(WORKFLOW,inv,['Image','Save'])
    def test_missing_model(self):
        w=instantiate(WORKFLOW,{'1.model':'unavailable'})
        with self.assertRaises(ValueError):inspect_workflow(w,INVENTORY,['Image','Save'])
    def test_broken_link(self):
        w=copy.deepcopy(WORKFLOW);w['2']['inputs']['image']=['99',0]
        with self.assertRaises(ValueError):inspect_workflow(w,INVENTORY,['Image','Save'])
    def test_missing_required(self):
        w=copy.deepcopy(WORKFLOW);del w['1']['inputs']['model']
        with self.assertRaises(ValueError):inspect_workflow(w,INVENTORY,['Image','Save'])
    def test_bad_port(self):
        w=copy.deepcopy(WORKFLOW);w['2']['inputs']['image']=['1',2]
        with self.assertRaises(ValueError):inspect_workflow(w,INVENTORY,['Image','Save'])
    def test_cycle(self):
        w=copy.deepcopy(WORKFLOW);w['1']['inputs']['text']=['1',0]
        with self.assertRaises(ValueError):inspect_workflow(w,INVENTORY,['Image','Save'])
    def test_bind(self):
        w=instantiate(WORKFLOW,{'1.text':'new shot'});self.assertEqual(w['1']['inputs']['text'],'new shot');self.assertEqual(WORKFLOW['1']['inputs']['text'],'original')
    def test_binding_rejects_links_and_types(self):
        for slots in ({'2.image':'bad'},{'1.text':4},{'1.unknown':'x'}):
            with self.subTest(slots=slots),self.assertRaises(ValueError):instantiate(WORKFLOW,slots)
    def test_nonlocal_provider_rejected(self):
        with self.assertRaises(ValueError):EngineComfy('http://example.org')

@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),'requires FFmpeg')
class HTTPIntegration(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);self.s=IntegratedStudio(self.root/'workspace');self.p=self.s.import_screenplay(SAMPLE)
        self.image=self.root/'generated.png';subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','color=blue:s=64x64','-frames:v','1','-threads','1',str(self.image)],check=True,capture_output=True,timeout=20)
        self.data=self.image.read_bytes();self.calls=[];self.desc={'filename':'generated.png','subfolder':'episode/one','type':'output'};self.redirect=False;self.draft=SAMPLE
        t=self
        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*args):pass
            def reply(self,x):
                data=json.dumps(x).encode();self.send_response(200);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(data)));self.end_headers();self.wfile.write(data)
            def do_GET(self):
                t.calls.append(('GET',self.path)); path=urllib.parse.urlsplit(self.path)
                if path.path=='/object_info':self.reply(INVENTORY)
                elif path.path=='/system_stats':self.reply({'devices':[]})
                elif path.path=='/history/remote1':self.reply({'remote1':{'status':{'status_str':'success','completed':True},'outputs':{'2':{'images':[t.desc]}}}})
                elif path.path=='/view':
                    if t.redirect:self.send_response(302);self.send_header('Location','http://example.org/');self.end_headers();return
                    self.send_response(200);self.send_header('Content-Length',str(len(t.data)));self.end_headers();self.wfile.write(t.data)
                else:self.send_error(404)
            def do_POST(self):
                data=self.rfile.read(int(self.headers['Content-Length']));t.calls.append(('POST',self.path,data))
                if self.path=='/prompt':self.reply({'prompt_id':'remote1','node_errors':{}})
                elif self.path=='/upload/image':self.reply({'name':'input.png','subfolder':'refs','type':'input'})
                elif self.path=='/api/chat':self.reply({'message':{'content':json.dumps(t.draft)}})
                else:self.send_error(404)
        self.server=ThreadingHTTPServer(('127.0.0.1',0),Handler);self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start();self.base=f'http://127.0.0.1:{self.server.server_port}';self.c=EngineComfy(self.base)
    def tearDown(self):self.server.shutdown();self.server.server_close();self.thread.join();self.s.db.close();self.tmp.cleanup()
    def queue(self):return self.s.queue(self.p,1,WORKFLOW,sha(WORKFLOW))
    def submit(self):
        j=self.queue();self.assertEqual(self.s.checked_submit(j,self.c,['Image','Save']),'remote1');return j
    def test_full_http_to_asset(self):
        j=self.submit();r=self.s.receive(j,self.c,'2',0,'image');self.assertEqual(self.s.job(j)['state'],'accepted');self.assertEqual(self.s.shot_assets(self.p,1)['visual']['sha256'],r['asset_sha']);self.assertEqual(json.loads(self.s.db.execute('select receipt from direct_receipts where job=?',(j,)).fetchone()[0]),r)
        self.assertIn(('GET','/view?filename=generated.png&subfolder=episode%2Fone&type=output'),self.calls)
        with self.assertRaises(ValueError):self.s.receive(j,self.c,'2',0,'image')
    def test_existing_visual_preserved(self):
        aid=self.s.import_media(self.image,'image');self.s.bind(self.p,1,'visual',aid)
        j=self.submit()
        with self.assertRaisesRegex(ValueError,'occupied'):self.s.receive(j,self.c,'2',0,'image')
        self.assertEqual(self.s.job(j)['state'],'remote_completed')
        self.assertEqual(self.s.shot_assets(self.p,1)['visual']['sha256'],self.s.asset(aid)['sha256'])
        self.assertIsNone(self.s.db.execute('SELECT 1 FROM job_results WHERE job=?',(j,)).fetchone())
    def test_preflight_no_submit(self):
        j=self.queue()
        with self.assertRaises(ValueError):self.s.checked_submit(j,self.c,['Save'])
        self.assertEqual(self.s.job(j)['state'],'queued');self.assertFalse(any(c[0]=='POST' for c in self.calls))
    def test_preview_rejected(self):
        j=self.submit();self.desc['type']='temp'
        with self.assertRaises(ValueError):self.s.receive(j,self.c,'2',0,'image')
        self.assertEqual(self.s.job(j)['state'],'remote_completed')
    def test_bad_filename(self):
        j=self.submit();self.desc['filename']='../generated.png'
        with self.assertRaises(ValueError):self.s.receive(j,self.c,'2',0,'image')
    def test_bad_subfolder(self):
        j=self.submit();self.desc['subfolder']='a/../b'
        with self.assertRaises(ValueError):self.s.receive(j,self.c,'2',0,'image')
    def test_redirect_blocked(self):
        j=self.submit();self.redirect=True
        with self.assertRaises(Exception):self.s.receive(j,self.c,'2',0,'image')
        self.assertEqual(self.s.job(j)['state'],'remote_completed')
    def test_bounded_download(self):
        target=self.root/'small'/'generated.png';target.parent.mkdir()
        with self.assertRaises(ValueError):self.c.download(self.desc,target,limit=2)
        self.assertFalse(target.exists())
    def test_no_overwrite(self):
        with self.assertRaises(FileExistsError):self.c.download(self.desc,self.image)
        self.assertEqual(self.image.read_bytes(),self.data)
    def test_reference_upload(self):
        a=self.s.import_media(self.image,'image');self.s.reference(self.p,'arjun','front',a);r=self.s.stage_reference(self.p,'arjun','front',self.c);self.assertEqual(r['input'],'refs/input.png');self.assertIn(self.data,next(c[2] for c in self.calls if c[:2]==('POST','/upload/image')))
    def test_structured_script(self):
        self.assertEqual(structured_draft(Ollama(self.base),'qwen','Hindi drama')['title'],SAMPLE['title']);request=json.loads(next(c[2] for c in self.calls if c[:2]==('POST','/api/chat')));self.assertEqual(request['format'],'json')
    def test_invalid_draft(self):
        self.draft={'title':'invalid'}
        with self.assertRaises(ValueError):structured_draft(Ollama(self.base),'qwen','idea')
if __name__=='__main__':unittest.main()
