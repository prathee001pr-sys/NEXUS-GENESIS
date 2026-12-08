import json, sqlite3, uuid, hashlib, subprocess, shutil, math
from pathlib import Path

class Studio:
    def __init__(self, root):
        self.root = Path(root).resolve(); self.root.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.root / 'studio.sqlite3')
        self.db.execute('PRAGMA foreign_keys=ON')
        self.db.executescript('''CREATE TABLE IF NOT EXISTS projects(id TEXT PRIMARY KEY, title TEXT NOT NULL, mode TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS scenes(project TEXT REFERENCES projects(id), number INTEGER, prompt TEXT NOT NULL, duration REAL NOT NULL, image TEXT, digest TEXT, PRIMARY KEY(project,number));
        CREATE TABLE IF NOT EXISTS characters(project TEXT REFERENCES projects(id), name TEXT, profile TEXT NOT NULL, PRIMARY KEY(project,name));''')
    def create(self,title,mode='drama'):
        if not title.strip() or mode not in ('drama','documentary','music'): raise ValueError('invalid project')
        p=uuid.uuid4().hex
        with self.db: self.db.execute('INSERT INTO projects VALUES(?,?,?)',(p,title,mode))
        return p
    def add_scene(self,p,number,prompt,duration):
        if type(number) is not int or number<1 or not isinstance(prompt,str) or not prompt.strip() or not math.isfinite(duration) or not 0.1<=duration<=120: raise ValueError('invalid scene')
        with self.db: self.db.execute('INSERT INTO scenes VALUES(?,?,?,?,NULL,NULL)',(p,number,prompt,duration))
    def character(self,p,name,profile):
        if not isinstance(profile,dict) or not name.strip(): raise ValueError('invalid character')
        with self.db: self.db.execute('INSERT INTO characters VALUES(?,?,?) ON CONFLICT(project,name) DO UPDATE SET profile=excluded.profile',(p,name,json.dumps(profile,ensure_ascii=False,sort_keys=True)))
    def attach(self,p,number,image):
        source=Path(image); data=source.read_bytes(); digest=hashlib.sha256(data).hexdigest()
        if not self.db.execute('SELECT 1 FROM scenes WHERE project=? AND number=?',(p,number)).fetchone(): raise ValueError('unknown scene')
        if source.suffix.lower() not in ('.png','.jpg','.jpeg','.webp'): raise ValueError('unsupported image')
        assets=self.root/'assets'; assets.mkdir(exist_ok=True); target=assets/(digest+source.suffix.lower()); target.write_bytes(data)
        with self.db: self.db.execute('UPDATE scenes SET image=?,digest=? WHERE project=? AND number=?',(target.name,digest,p,number))
    def plan(self,p):
        project=self.db.execute('SELECT title,mode FROM projects WHERE id=?',(p,)).fetchone()
        if not project: raise ValueError('unknown project')
        scenes=[dict(zip(('number','prompt','duration','image','digest'),r)) for r in self.db.execute('SELECT number,prompt,duration,image,digest FROM scenes WHERE project=? ORDER BY number',(p,))]
        chars={n:json.loads(v) for n,v in self.db.execute('SELECT name,profile FROM characters WHERE project=? ORDER BY name',(p,))}
        return {'id':p,'title':project[0],'mode':project[1],'scenes':scenes,'characters':chars}
    def render(self,p,out):
        """Real silent storyboard preview, NOT generated video or finished film."""
        plan=self.plan(p); scenes=plan['scenes']; out=Path(out).resolve()
        if not scenes: raise ValueError('no scenes')
        if out.suffix.lower()!='.mp4': raise ValueError('MP4 required')
        if out.exists(): raise FileExistsError(out)
        if not shutil.which('ffmpeg'): raise RuntimeError('ffmpeg not installed')
        args=['ffmpeg','-nostdin','-v','error','-filter_complex_threads','1']
        filters=[]
        for i,s in enumerate(scenes):
            if not s['image']: raise ValueError('scene has no image')
            path=self.root/'assets'/s['image']
            if hashlib.sha256(path.read_bytes()).hexdigest()!=s['digest']: raise ValueError('asset digest mismatch')
            args+=['-loop','1','-framerate','25','-t',str(s['duration']),'-protocol_whitelist','file,pipe','-i',str(path)]
            filters.append(f'[{i}:v]scale=720:1280:force_original_aspect_ratio=decrease,pad=720:1280:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=25,format=yuv420p,setpts=PTS-STARTPTS[v{i}]')
        filters.append(''.join(f'[v{i}]' for i in range(len(scenes)))+f'concat=n={len(scenes)}:v=1:a=0[out]')
        out.parent.mkdir(parents=True,exist_ok=True)
        tmp=out.with_name(out.stem+'.'+uuid.uuid4().hex+'.mp4')
        try:
            subprocess.run(args+['-filter_complex',';'.join(filters),'-map','[out]','-c:v','libx264','-threads','2','-preset','ultrafast','-movflags','+faststart',str(tmp)],check=True,timeout=600)
            # link atomically, do not overwrite a previously exported result
            __import__('os').link(tmp,out)
        finally: tmp.unlink(missing_ok=True)
        return out
