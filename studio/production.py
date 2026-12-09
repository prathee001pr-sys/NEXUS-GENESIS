"""Batch 02: durable production plans, verified media assets and reviewed local jobs."""
import hashlib,json,os,shutil,subprocess,time,uuid
from pathlib import Path
from .core import Studio
from .screenplay import validate,prompt_for,subtitles,identifier,string

def canonical(x): return json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False)
def digest_file(path):
    h=hashlib.sha256()
    with open(path,'rb') as f:
        for chunk in iter(lambda:f.read(1024*1024),b''): h.update(chunk)
    return h.hexdigest()
def probe(path):
    result=subprocess.run(['ffprobe','-v','error','-protocol_whitelist','file,pipe','-show_streams','-show_format','-of','json',str(path)],capture_output=True,check=True,timeout=30)
    return json.loads(result.stdout)

class ProductionStudio(Studio):
    def __init__(self,root):
        super().__init__(root)
        self.db.execute('PRAGMA busy_timeout=5000')
        self.db.executescript('''
        CREATE TABLE IF NOT EXISTS screenplays(project TEXT PRIMARY KEY REFERENCES projects(id), body TEXT NOT NULL, digest TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS media_assets(id TEXT PRIMARY KEY, filename TEXT NOT NULL, sha256 TEXT NOT NULL, kind TEXT NOT NULL, metadata TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS character_refs(project TEXT, character TEXT, angle TEXT, asset TEXT NOT NULL REFERENCES media_assets(id), PRIMARY KEY(project,character,angle), FOREIGN KEY(project,character) REFERENCES characters(project,name));
        CREATE TABLE IF NOT EXISTS shot_media(project TEXT, number INTEGER, role TEXT, asset TEXT NOT NULL REFERENCES media_assets(id), PRIMARY KEY(project,number,role), FOREIGN KEY(project,number) REFERENCES scenes(project,number));
        CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY, project TEXT NOT NULL, number INTEGER NOT NULL, workflow TEXT NOT NULL, workflow_sha TEXT NOT NULL, state TEXT NOT NULL, remote_id TEXT, error TEXT, created REAL NOT NULL, updated REAL NOT NULL, FOREIGN KEY(project,number) REFERENCES scenes(project,number));
        CREATE TABLE IF NOT EXISTS job_events(seq INTEGER PRIMARY KEY AUTOINCREMENT, job TEXT NOT NULL REFERENCES jobs(id), state TEXT NOT NULL, details TEXT NOT NULL, ts REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS job_results(job TEXT PRIMARY KEY REFERENCES jobs(id), asset TEXT NOT NULL REFERENCES media_assets(id), history_sha TEXT NOT NULL);
        ''')
    def _insert_screenplay(self,raw,mode='drama'):
        # Caller owns transaction; allows atomic import with linked provenance.
        body=validate(raw)
        if mode not in ('drama','documentary','music'): raise ValueError('invalid mode')
        p=uuid.uuid4().hex; serialized=canonical(body)
        self.db.execute('INSERT INTO projects VALUES(?,?,?)',(p,body['title'],mode))
        self.db.execute('INSERT INTO screenplays VALUES(?,?,?)',(p,serialized,hashlib.sha256(serialized.encode()).hexdigest()))
        for c in body['characters']:
            self.db.execute('INSERT INTO characters VALUES(?,?,?)',(p,c['id'],canonical(c)))
        for s in body['shots']:
            self.db.execute('INSERT INTO scenes VALUES(?,?,?,?,NULL,NULL)',(p,s['number'],prompt_for(s,body['characters'],body.get('style','')),s['duration']))
        return p
    def import_screenplay(self,raw,mode='drama'):
        with self.db: return self._insert_screenplay(raw,mode)
    def screenplay(self,p):
        row=self.db.execute('SELECT body,digest FROM screenplays WHERE project=?',(p,)).fetchone()
        if not row: raise ValueError('no structured screenplay')
        if hashlib.sha256(row[0].encode()).hexdigest()!=row[1]: raise ValueError('screenplay digest mismatch')
        return validate(json.loads(row[0]))
    def export_srt(self,p): return subtitles(self.screenplay(p)['shots'])
    def import_media(self,source,kind):
        allowed={'image':{'.png','.jpg','.jpeg','.webp'},'video':{'.mp4','.mov','.mkv','.webm'},'audio':{'.wav','.mp3','.flac','.m4a','.ogg'}}
        source=Path(source); ext=source.suffix.lower()
        if kind not in allowed or ext not in allowed[kind] or not source.is_file() or source.stat().st_size>2*1024**3: raise ValueError('invalid media file')
        dest=self.root/'media';dest.mkdir(exist_ok=True)
        if dest.is_symlink():raise ValueError('invalid media directory')
        tmp=dest/(uuid.uuid4().hex+ext)
        try:
            shutil.copyfile(source,tmp)
            if kind=='image':
                from PIL import Image
                formats={'.png':'PNG','.jpg':'JPEG','.jpeg':'JPEG','.webp':'WEBP'}
                try:
                    with Image.open(tmp) as image:
                        if image.format!=formats[ext] or image.width*image.height>40000000 or getattr(image,'n_frames',1)!=1:
                            raise ValueError('unsupported image format, size or animation')
                        image.verify()
                    with Image.open(tmp) as image:image.load()
                except (OSError,Image.DecompressionBombError) as exc:
                    raise ValueError('invalid image data') from exc
            sha=digest_file(tmp); meta=probe(tmp)
            streams=meta.get('streams',[]); vids=[s for s in streams if s.get('codec_type')=='video']; auds=[s for s in streams if s.get('codec_type')=='audio']
            if kind=='image' and (not vids or auds or vids[0].get('codec_name') not in ('png','mjpeg','webp')): raise ValueError('not supported image media')
            if kind=='video' and not vids: raise ValueError('no video stream')
            if kind=='audio' and not auds: raise ValueError('no audio stream')
            if kind!='image':
                duration=float(meta.get('format',{}).get('duration',0));
                if not 0<duration<=10800: raise ValueError('invalid media duration')
            aid=kind+'-'+sha; name=sha+ext; target=dest/name
            # stable filename even if duplicate asset imported with another extension
            row=self.db.execute('SELECT filename FROM media_assets WHERE id=?',(aid,)).fetchone()
            if row: self.asset(aid); return aid
            try: os.link(tmp,target)
            except FileExistsError:
                if target.is_symlink() or digest_file(target)!=sha: raise ValueError('asset collision')
            # Avoid persisting source path in probe metadata.
            meta.get('format',{}).pop('filename',None)
            with self.db: self.db.execute('INSERT OR IGNORE INTO media_assets VALUES(?,?,?,?,?)',(aid,name,sha,kind,canonical(meta)))
            return aid
        finally: tmp.unlink(missing_ok=True)
    def asset(self,aid):
        row=self.db.execute('SELECT filename,sha256,kind,metadata FROM media_assets WHERE id=?',(aid,)).fetchone()
        if not row: raise ValueError('unknown asset')
        if Path(row[0]).name!=row[0]: raise ValueError('invalid asset path')
        p=self.root/'media'/row[0]
        if p.parent.is_symlink() or p.is_symlink() or not p.is_file() or digest_file(p)!=row[1]: raise ValueError('asset integrity mismatch')
        return {'path':p,'sha256':row[1],'kind':row[2],'metadata':json.loads(row[3])}
    def reference(self,p,cid,angle,aid):
        if angle not in ('front','left','right','full_body','expression','wardrobe'): raise ValueError('invalid reference angle')
        if self.asset(aid)['kind']!='image': raise ValueError('reference must be image')
        with self.db: self.db.execute('INSERT INTO character_refs VALUES(?,?,?,?) ON CONFLICT(project,character,angle) DO UPDATE SET asset=excluded.asset',(p,cid,angle,aid))
    def character_manifest(self,p,cid):
        plan=self.plan(p)
        if cid not in plan['characters']: raise ValueError('unknown character')
        refs={}
        for angle,aid in self.db.execute('SELECT angle,asset FROM character_refs WHERE project=? AND character=? ORDER BY angle',(p,cid)):
            asset=self.asset(aid)
            refs[angle]={'id':aid,'sha256':asset['sha256'],'filename':asset['path'].name}
        return {'project':p,'character':cid,'profile':plan['characters'][cid],'references':refs,'identity_consistency':'not measured'}
    def bind(self,p,n,role,aid):
        kinds={'visual':('image','video'),'narration':('audio',),'music':('audio',)}
        if role not in kinds or self.asset(aid)['kind'] not in kinds[role]: raise ValueError('invalid media role')
        with self.db: self.db.execute('INSERT INTO shot_media VALUES(?,?,?,?) ON CONFLICT(project,number,role) DO UPDATE SET asset=excluded.asset',(p,n,role,aid))
    def shot_assets(self,p,n):
        return {r:self.asset(a) for r,a in self.db.execute('SELECT role,asset FROM shot_media WHERE project=? AND number=?',(p,n))}
    def quality(self,p):
        plan=self.plan(p); findings=[]; shot_assets=[]; script=None
        if self.db.execute('SELECT 1 FROM screenplays WHERE project=?',(p,)).fetchone():
            try:
                script=self.screenplay(p)
                expected=[(s['number'],s['duration'],prompt_for(s,script['characters'],script.get('style',''))) for s in script['shots']]
                actual=[(s['number'],s['duration'],s['prompt']) for s in plan['scenes']]
                if actual!=expected or plan['characters']!={c['id']:c for c in script['characters']}:
                    findings.append({'severity':'block','issue':'screenplay and stored production plan diverge'})
            except (ValueError,KeyError) as e: findings.append({'severity':'block','issue':str(e)})
        for name in plan['characters']:
            refs=set()
            for angle,aid in self.db.execute('SELECT angle,asset FROM character_refs WHERE project=? AND character=?',(p,name)):
                try: self.asset(aid); refs.add(angle)
                except (OSError,ValueError) as e: findings.append({'severity':'block','character':name,'issue':str(e)})
            missing=sorted({'front','left','right','full_body'}-refs)
            if missing: findings.append({'severity':'review','character':name,'issue':'missing references','missing':missing})
        for s in plan['scenes']:
            n=s['number']
            try:
                assets=self.shot_assets(p,n)
                if 'visual' not in assets: findings.append({'severity':'block','shot':n,'issue':'missing visual'});continue
                v=assets['visual']; shot_assets.append(n)
                if script is not None and n<=len(script['shots']) and script['shots'][n-1]['dialogue'] and 'narration' not in assets:
                    findings.append({'severity':'review','shot':n,'issue':'dialogue scripted but no narration attached'})
                if v['kind']=='video' and float(v['metadata']['format']['duration'])+.04<s['duration']: findings.append({'severity':'review','shot':n,'issue':'short video will freeze final frame'})
                if 'narration' in assets and float(assets['narration']['metadata']['format']['duration'])>s['duration']+.04: findings.append({'severity':'block','shot':n,'issue':'narration longer than shot'})
            except (OSError,ValueError,KeyError) as e: findings.append({'severity':'block','shot':n,'issue':str(e)})
        if not plan['scenes']: findings.append({'severity':'block','issue':'no scenes'})
        return {'project':p,'ready_to_assemble':not any(f['severity']=='block' for f in findings),'shots':len(plan['scenes']),'visuals_verified':len(shot_assets),'findings':findings,'creative_quality':'unverified; human review required'}
    def queue(self,p,n,workflow,approved_sha):
        if not isinstance(workflow,dict) or not workflow: raise ValueError('invalid workflow')
        serialized=canonical(workflow)
        if len(serialized)>2_000_000: raise ValueError('workflow too large')
        sha=hashlib.sha256(serialized.encode()).hexdigest()
        if sha!=approved_sha: raise ValueError('review digest mismatch')
        j=uuid.uuid4().hex; now=time.time()
        with self.db:
            self.db.execute('INSERT INTO jobs VALUES(?,?,?,?,?,?,?,?,?,?)',(j,p,n,serialized,sha,'queued',None,None,now,now))
            self._event(j,'queued',{'workflow_sha':sha})
        return j
    def _event(self,j,state,details): self.db.execute('INSERT INTO job_events(job,state,details,ts) VALUES(?,?,?,?)',(j,state,canonical(details),time.time()))
    def job(self,j):
        row=self.db.execute('SELECT id,project,number,workflow_sha,state,remote_id,error,created,updated FROM jobs WHERE id=?',(j,)).fetchone()
        if not row: raise ValueError('unknown job')
        return dict(zip(('id','project','number','workflow_sha','state','remote_id','error','created','updated'),row))
    def submit_job(self,j,provider):
        # Commit intent BEFORE network call. Ambiguous submission is NEVER automatically retried.
        with self.db:
            row=self.db.execute('SELECT workflow,workflow_sha FROM jobs WHERE id=? AND state=?',(j,'queued')).fetchone()
            if not row: raise ValueError('job not queued; reconcile before retry')
            if hashlib.sha256(row[0].encode()).hexdigest()!=row[1]: raise ValueError('workflow digest mismatch')
            cur=self.db.execute("UPDATE jobs SET state='submitting',updated=? WHERE id=? AND state='queued'",(time.time(),j))
            if cur.rowcount!=1: raise ValueError('job already claimed')
            self._event(j,'submitting',{})
        try:
            remote=provider.submit(json.loads(row[0]))
            if not isinstance(remote,str) or not remote.strip() or len(remote)>256: raise ValueError('invalid remote id')
        except Exception as e:
            with self.db:
                self.db.execute("UPDATE jobs SET state='unknown',error=?,updated=? WHERE id=? AND state='submitting'",(type(e).__name__,time.time(),j));self._event(j,'unknown',{'reason':type(e).__name__})
            raise
        with self.db:
            cur=self.db.execute("UPDATE jobs SET state='submitted',remote_id=?,updated=? WHERE id=? AND state='submitting'",(remote,time.time(),j))
            if cur.rowcount!=1: raise RuntimeError('submission needs reconciliation')
            self._event(j,'submitted',{'remote_id':remote})
        return remote
    def poll_job(self,j,provider):
        job=self.job(j)
        if job['state'] not in ('submitted','remote_completed'): raise ValueError('job not pollable')
        history=provider.history(job['remote_id']); entry=history.get(job['remote_id'],{})
        status=entry.get('status',{}); state='submitted'
        if status.get('status_str')=='error': state='failed'
        elif status.get('completed') is True and status.get('status_str')=='success': state='remote_completed'
        with self.db:
            if self.db.execute('UPDATE jobs SET state=?,updated=? WHERE id=? AND state=?',(state,time.time(),j,job['state'])).rowcount!=1: raise ValueError('job changed while polling')
            self._event(j,state,{'history_sha':hashlib.sha256(canonical(entry).encode()).hexdigest()})
        return {'state':state,'outputs':entry.get('outputs',{}),'history_sha':hashlib.sha256(canonical(entry).encode()).hexdigest()}
    def recover_submission(self,j,remote_id):
        # Explicit operator reconciliation, not a claim of verified remote identity.
        remote_id=string(remote_id,'remote id',256)
        with self.db:
            if self.db.execute("UPDATE jobs SET state='submitted',remote_id=?,updated=? WHERE id=? AND state IN ('unknown','submitting')",(remote_id,time.time(),j)).rowcount!=1: raise ValueError('job not ambiguous')
            self._event(j,'submitted',{'operator_reconciled':True,'remote_id':remote_id})
    def accept_output(self,j,provider,source,kind):
        job=self.job(j)
        if job['state']!='remote_completed': raise ValueError('remote completion required')
        if kind not in ('image','video'): raise ValueError('visual media required')
        report=self.poll_job(j,provider)
        if report['state']!='remote_completed': raise ValueError('remote completion no longer confirmed')
        # Operator explicitly supplies local output file; history filename alone does not authenticate bytes.
        source=Path(source); names=set()
        for node in report['outputs'].values():
            if not isinstance(node,dict): continue
            for items in node.values():
                if isinstance(items,list):
                    names.update(x['filename'] for x in items if isinstance(x,dict) and isinstance(x.get('filename'),str))
        if source.name not in names: raise ValueError('filename missing from history')
        aid=self.import_media(source,kind)
        with self.db:
            if self.db.execute("SELECT 1 FROM shot_media WHERE project=? AND number=? AND role='visual'",(job['project'],job['number'])).fetchone():raise ValueError('visual slot already occupied; explicit manual replacement required')
            if self.db.execute("UPDATE jobs SET state='accepted',updated=? WHERE id=? AND state='remote_completed'",(time.time(),j)).rowcount!=1: raise ValueError('job changed')
            self.db.execute('INSERT INTO job_results VALUES(?,?,?)',(j,aid,report['history_sha']))
            self.db.execute("INSERT INTO shot_media VALUES(?,?,'visual',?)",(job['project'],job['number'],aid))
            self._event(j,'accepted',{'asset':aid,'operator_supplied':True})
        return aid
