import copy,hashlib,json,sqlite3,subprocess,tempfile,unittest,shutil
from pathlib import Path
from unittest.mock import Mock
from studio.production import ProductionStudio,canonical,probe
from studio.screenplay import validate,parse
from studio.assembly import render

SAMPLE=json.loads((Path(__file__).parents[1]/'studio/example_screenplay.json').read_text())
class ProductionTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.root=Path(self.tmp.name); self.s=ProductionStudio(self.root);self.p=self.s.import_screenplay(SAMPLE)
    def tearDown(self): self.s.db.close();self.tmp.cleanup()
    def test_script_restart(self):
        other=ProductionStudio(self.root)
        try:
            self.assertEqual(other.screenplay(self.p),validate(SAMPLE));self.assertIn('Character arjun:',other.plan(self.p)['scenes'][0]['prompt'])
        finally: other.db.close()
    def test_invalid_script_atomic(self):
        a=copy.deepcopy(SAMPLE);a['shots'][0]['dialogue'][0]['end']=5
        with self.assertRaises(ValueError): self.s.import_screenplay(a)
        self.assertEqual(self.s.db.execute('select count(*) from projects').fetchone()[0],1)
    def test_invalid_cast(self):
        a=copy.deepcopy(SAMPLE);a['shots'][0]['characters']=['alien']
        with self.assertRaises(ValueError): validate(a)
    def test_duplicate_json(self):
        with self.assertRaises(ValueError): parse('{"version":1,"version":1}')
    def test_bool_duration(self):
        a=copy.deepcopy(SAMPLE);a['shots'][0]['duration']=True
        with self.assertRaises(ValueError): validate(a)
    def test_nonconsecutive(self):
        a=copy.deepcopy(SAMPLE);a['shots'][1]['number']=3
        with self.assertRaises(ValueError): validate(a)
    def test_subtitle_offsets(self):
        a=copy.deepcopy(SAMPLE);a['shots'][1]['dialogue']=[dict(speaker='arjun',text='hello',start=.5,end=1.5)];p=self.s.import_screenplay(a);self.assertIn('00:00:03,500 --> 00:00:04,500',self.s.export_srt(p))
    def test_screenplay_digest(self):
        with self.s.db: self.s.db.execute("UPDATE screenplays SET body='{}' WHERE project=?",(self.p,))
        with self.assertRaises(ValueError): self.s.screenplay(self.p)
    def queue(self):
        w={'1':{'class_type':'ReviewedTestNode'}};return self.s.queue(self.p,1,w,hashlib.sha256(canonical(w).encode()).hexdigest())
    def test_review_hash(self):
        with self.assertRaises(ValueError): self.s.queue(self.p,1,{'a':1},'bad')
    def test_job_state(self):
        j=self.queue();provider=Mock();provider.submit.return_value='remote';provider.history.return_value={};self.assertEqual(self.s.submit_job(j,provider),'remote');self.assertEqual(self.s.poll_job(j,provider)['state'],'submitted')
        provider.history.return_value={'remote':{'status':{'completed':True,'status_str':'success'},'outputs':{}}};self.assertEqual(self.s.poll_job(j,provider)['state'],'remote_completed')
        with self.assertRaises(ValueError): self.s.submit_job(j,provider)
        self.assertEqual(provider.submit.call_count,1)
    def test_ambiguous_recovery(self):
        j=self.queue();provider=Mock();provider.submit.side_effect=TimeoutError()
        with self.assertRaises(TimeoutError): self.s.submit_job(j,provider)
        self.assertEqual(self.s.job(j)['state'],'unknown')
        with self.assertRaises(ValueError): self.s.submit_job(j,provider)
        self.s.recover_submission(j,'operator-confirmed');self.assertEqual(self.s.job(j)['remote_id'],'operator-confirmed')
    def test_crash_before_receipt(self):
        j=self.queue()
        with self.s.db: self.s.db.execute("UPDATE jobs SET state='submitting' WHERE id=?",(j,))
        other=ProductionStudio(self.root)
        try:
            provider=Mock()
            with self.assertRaises(ValueError): other.submit_job(j,provider)
            provider.submit.assert_not_called();other.recover_submission(j,'confirmed');self.assertEqual(other.job(j)['state'],'submitted')
        finally: other.db.close()
    def test_remote_failure(self):
        j=self.queue();pr=Mock();pr.submit.return_value='r';self.s.submit_job(j,pr);pr.history.return_value={'r':{'status':{'status_str':'error'}}};self.assertEqual(self.s.poll_job(j,pr)['state'],'failed')
    def test_quality_blocks_missing_media(self): self.assertFalse(self.s.quality(self.p)['ready_to_assemble'])
    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),'requires ffmpeg')
    def test_real_mixed_assembly_and_media(self):
        def ff(*args): subprocess.run(['ffmpeg','-v','error','-y','-threads','1',*args],check=True,capture_output=True,timeout=30)
        img=self.root/'hero.png';vid=self.root/'motion.mp4';wav=self.root/'tone.wav'
        ff('-f','lavfi','-i','color=red:s=64x64','-frames:v','1','-threads','1',str(img))
        ff('-f','lavfi','-i','testsrc2=s=64x64:r=25','-t','3','-c:v','libx264','-threads','1',str(vid))
        ff('-f','lavfi','-i','sine=frequency=440:duration=2','-c:a','pcm_s16le',str(wav))
        i=self.s.import_media(img,'image');v=self.s.import_media(vid,'video');a=self.s.import_media(wav,'audio');self.assertEqual(i,self.s.import_media(img,'image'))
        self.s.reference(self.p,'arjun','front',i);self.s.bind(self.p,1,'visual',i);self.s.bind(self.p,2,'visual',v);self.s.bind(self.p,1,'narration',a);self.s.bind(self.p,1,'music',a)
        self.assertTrue(self.s.quality(self.p)['ready_to_assemble']);out=self.root/'test.mp4';r=render(self.s,self.p,out,'square');self.assertAlmostEqual(r['duration'],6,delta=.15);self.assertEqual(r['width'],720);self.assertEqual({x['codec_type'] for x in probe(out)['streams']},{'video','audio'})
        # Actual output receipt is based on a mock history and local file, not AI-generated.
        j=self.queue();pr=Mock();pr.submit.return_value='r';self.s.submit_job(j,pr);pr.history.return_value={'r':{'status':{'status_str':'success','completed':True},'outputs':{'1':{'images':[{'filename':'hero.png'}]}}}};self.s.poll_job(j,pr)
        with self.assertRaises(ValueError): self.s.accept_output(j,pr,vid,'video')
        with self.assertRaisesRegex(ValueError,'occupied'):self.s.accept_output(j,pr,img,'image')
        self.assertEqual(self.s.job(j)['state'],'remote_completed')
        self.assertEqual(self.s.shot_assets(self.p,1)['visual']['sha256'],self.s.asset(i)['sha256'])
        with self.s.db:self.s.db.execute("DELETE FROM shot_media WHERE project=? AND number=1 AND role='visual'",(self.p,))
        self.assertEqual(self.s.accept_output(j,pr,img,'image'),i);self.assertEqual(self.s.job(j)['state'],'accepted')
        self.s.asset(i)['path'].write_bytes(b'tampered');self.assertFalse(self.s.quality(self.p)['ready_to_assemble'])
    def test_incompatible_media_type(self):
        f=self.root/'bad.txt';f.write_text('not media')
        with self.assertRaises(ValueError):self.s.import_media(f,'image')
    def test_script_version(self):
        a=copy.deepcopy(SAMPLE);a['version']=2
        with self.assertRaises(ValueError): validate(a)
    def test_divergent_plan(self):
        self.s.character(self.p,'arjun',{'appearance':'changed'})
        self.assertTrue(any('diverge' in x['issue'] for x in self.s.quality(self.p)['findings']))
    def test_old_database_migration(self):
        from studio.core import Studio
        old=Studio(self.root/'old');p=old.create('Legacy');old.add_scene(p,1,'old scene',1);old.db.close()
        new=ProductionStudio(self.root/'old')
        try: self.assertEqual(new.plan(p)['title'],'Legacy');self.assertFalse(new.quality(p)['ready_to_assemble'])
        finally: new.db.close()
    def test_character_manifest(self):
        m=self.s.character_manifest(self.p,'arjun');self.assertEqual(m['profile']['name'],'Arjun');self.assertEqual(m['references'],{});self.assertEqual(m['identity_consistency'],'not measured')
if __name__=='__main__': unittest.main()
