"""Batch 03: reusable local engine protocols, no model execution at import time."""
import hashlib,json,re,tempfile,urllib.parse,urllib.request,uuid,os,shutil
from pathlib import Path
from .providers import ComfyUI,Ollama
from .production import ProductionStudio,canonical,digest_file
from .screenplay import parse,string

SAFE_NAME=re.compile(r'^[A-Za-z0-9_.-]{1,200}$')

def name(value):
    if not isinstance(value,str) or not SAFE_NAME.fullmatch(value) or value in ('.','..'): raise ValueError('unsafe provider filename')
    return value

def subfolder(value):
    if not isinstance(value,str) or len(value)>512: raise ValueError('invalid subfolder')
    return '/'.join(name(x) for x in value.split('/')) if value else ''

def sha(value): return hashlib.sha256(canonical(value).encode()).hexdigest()

def inspect_workflow(workflow,inventory,approved_classes):
    """Conservative structural check, not a sandbox or a full ComfyUI validator."""
    if not isinstance(workflow,dict) or not 1<=len(workflow)<=500 or len(canonical(workflow))>2_000_000: raise ValueError('invalid workflow size')
    if not isinstance(inventory,dict) or not isinstance(approved_classes,(list,tuple,set)) or any(not isinstance(x,str) for x in approved_classes): raise ValueError('invalid inventory or approval')
    allowed=set(approved_classes); graph={}; used=set(); output=False
    for key,node in workflow.items():
        if not isinstance(key,str) or not key.isascii() or not key.isdigit() or len(key)>12 or not isinstance(node,dict) or set(node)-{'class_type','inputs','_meta'}: raise ValueError('API workflow required')
        cls=node.get('class_type'); inputs=node.get('inputs')
        if not isinstance(cls,str) or cls not in allowed or cls not in inventory or not isinstance(inputs,dict): raise ValueError('unapproved or unavailable node class')
        spec=inventory[cls]
        if not isinstance(spec,dict) or spec.get('api_node') is True: raise ValueError('external API node prohibited')
        used.add(cls);output|=spec.get('output_node') is True
        in_spec=spec.get('input',{}); required=in_spec.get('required',{});optional=in_spec.get('optional',{})
        if not isinstance(required,dict) or not isinstance(optional,dict) or set(required)-set(inputs) or set(inputs)-set(required)-set(optional): raise ValueError('missing or unknown node input')
        graph[key]=[]
        for field,v in inputs.items():
            field_spec=required.get(field,optional.get(field))
            if isinstance(v,list) and len(v)==2 and isinstance(v[0],str) and type(v[1]) is int:
                if v[0] not in workflow or v[1]<0: raise ValueError('broken connection')
                src=inventory.get(workflow[v[0]].get('class_type'),{}) if isinstance(workflow[v[0]],dict) else {}
                ports=src.get('output',[])
                if not isinstance(ports,list) or v[1]>=len(ports): raise ValueError('invalid output port')
                graph[key].append(v[0])
            elif isinstance(field_spec,list) and field_spec and isinstance(field_spec[0],list):
                if v not in field_spec[0]: raise ValueError('unavailable model or enum choice')
    seen=set();active=set()
    def visit(k):
        if k in active: raise ValueError('workflow cycle')
        if k in seen:return
        active.add(k)
        for dep in graph[k]:visit(dep)
        active.remove(k);seen.add(k)
    for k in graph:visit(k)
    if not output:raise ValueError('no output node')
    return {'workflow_sha':sha(workflow),'classes':sorted(used),'nodes':len(workflow),'validation':'structural only; review node implementations and final digest'}

def instantiate(template,bindings):
    """Patch exact, declared existing input fields; never substitute node classes or keys."""
    if not isinstance(template,dict) or not isinstance(bindings,dict) or not 1<=len(bindings)<=100:raise ValueError('invalid template/bindings')
    result=json.loads(canonical(template))
    for slot,value in bindings.items():
        if not isinstance(slot,str) or slot.count('.')!=1:raise ValueError('slot must be NODE.INPUT')
        key,field=slot.split('.')
        if key not in result or not isinstance(result[key],dict) or field not in result[key].get('inputs',{}):raise ValueError('unknown binding slot')
        old=result[key]['inputs'][field]
        if isinstance(old,(list,dict)) or type(old) is not type(value) or not isinstance(value,(str,int,float,bool)):raise ValueError('only same-type scalar substitutions allowed')
        if isinstance(value,str) and (len(value)>24000 or '\x00' in value):raise ValueError('invalid binding value')
        result[key]['inputs'][field]=value
    canonical(result)
    return result

class EngineComfy(ComfyUI):
    def inventory(self):return self.request('/object_info')
    def stats(self):return self.request('/system_stats')
    def download(self,descriptor,target,limit=256*1024*1024):
        if descriptor.get('type')!='output':raise ValueError('only final output files')
        filename=name(descriptor.get('filename')); folder=subfolder(descriptor.get('subfolder',''))
        target=Path(target)
        if target.name!=filename:raise ValueError('output filename mismatch')
        query=urllib.parse.urlencode({'filename':filename,'subfolder':folder,'type':'output'})
        # Local-only inherited opener: no proxies, no redirects.
        count=0;created=False
        try:
            with self.opener.open(self.base+'/view?'+query,timeout=120) as response, target.open('xb') as f:
                created=True
                while True:
                    chunk=response.read(1024*1024)
                    if not chunk:break
                    count+=len(chunk)
                    if count>limit:raise ValueError('output exceeds byte cap')
                    f.write(chunk)
                if not count:raise ValueError('empty output')
        except BaseException:
            # Caller supplies a newly created private temp directory.
            if created:target.unlink(missing_ok=True)
            raise
        return {'bytes':count,'sha256':digest_file(target)}
    def upload_reference(self,source):
        source=Path(source); suffix=source.suffix.lower()
        if suffix not in ('.png','.jpg','.jpeg','.webp') or source.stat().st_size>32*1024*1024:raise ValueError('unsupported reference')
        data=source.read_bytes(); filename=hashlib.sha256(data).hexdigest()+suffix; boundary=uuid.uuid4().hex
        prefix=(f'--{boundary}\r\nContent-Disposition: form-data; name="image"; filename="{filename}"\r\nContent-Type: application/octet-stream\r\n\r\n').encode()
        body=prefix+data+f'\r\n--{boundary}\r\nContent-Disposition: form-data; name="overwrite"\r\n\r\nfalse\r\n--{boundary}--\r\n'.encode()
        req=urllib.request.Request(self.base+'/upload/image',data=body,headers={'Content-Type':f'multipart/form-data; boundary={boundary}'})
        with self.opener.open(req,timeout=120) as res:raw=res.read(1024*1024+1)
        if len(raw)>1024*1024:raise ValueError('upload response too large')
        reply=json.loads(raw)
        if reply.get('type')!='input':raise ValueError('unexpected upload location')
        n=name(reply.get('name'));folder=subfolder(reply.get('subfolder',''))
        return {'input':f'{folder}/{n}' if folder else n,'source_sha256':hashlib.sha256(data).hexdigest(),'verification':'provider receipt; remote bytes not independently verified'}

class IntegratedStudio(ProductionStudio):
    def __init__(self,root):
        super().__init__(root)
        self.db.execute('CREATE TABLE IF NOT EXISTS direct_receipts(job TEXT PRIMARY KEY REFERENCES jobs(id), receipt TEXT NOT NULL)')
    def checked_submit(self,j,provider,approved_classes):
        row=self.db.execute('SELECT workflow,workflow_sha FROM jobs WHERE id=?',(j,)).fetchone()
        if not row:raise ValueError('unknown job')
        workflow=json.loads(row[0]);report=inspect_workflow(workflow,provider.inventory(),approved_classes)
        if report['workflow_sha']!=row[1]:raise ValueError('digest mismatch')
        return self.submit_job(j,provider)
    def stage_reference(self,p,cid,angle,provider):
        manifest=self.character_manifest(p,cid);ref=manifest['references'].get(angle)
        if not ref:raise ValueError('missing reference')
        a=self.asset(ref['id']); result=provider.upload_reference(a['path'])
        if result['source_sha256']!=a['sha256']:raise ValueError('reference changed during upload')
        return {**result,'character':cid,'angle':angle,'asset':ref['id']}
    def receive(self,j,provider,node,index,kind,field='images'):
        job=self.job(j)
        if job['state'] not in ('submitted','remote_completed'):raise ValueError('job not receivable')
        if kind not in ('image','video') or type(index) is not int or index<0 or field not in ('images','videos','gifs'):raise ValueError('invalid output selection')
        report=self.poll_job(j,provider)
        if report['state']!='remote_completed':raise ValueError('remote completion required')
        try:descriptor=report['outputs'][node][field][index]
        except (KeyError,IndexError,TypeError) as e:raise ValueError('output not found') from e
        if not isinstance(descriptor,dict):raise ValueError('invalid output descriptor')
        filename=name(descriptor.get('filename'))
        if descriptor.get('type')!='output':raise ValueError('preview not accepted')
        with tempfile.TemporaryDirectory(prefix='studio-output-') as temp:
            path=Path(temp)/filename;transfer=provider.download(descriptor,path)
            aid=self.import_media(path,kind); a=self.asset(aid)
            if transfer['sha256']!=a['sha256']:raise ValueError('transfer digest mismatch')
        receipt={'provider':'local ComfyUI','remote_id':job['remote_id'],'node':node,'index':index,'field':field,'descriptor':descriptor,'history_sha':report['history_sha'],'asset':aid,'asset_sha':a['sha256'],'transfer':transfer,'creative_quality':'not verified'}
        with self.db:
            if self.db.execute("SELECT 1 FROM shot_media WHERE project=? AND number=? AND role='visual'",(job['project'],job['number'])).fetchone():raise ValueError('visual slot already occupied; explicit manual replacement required')
            if self.db.execute("UPDATE jobs SET state='accepted',updated=? WHERE id=? AND state='remote_completed'",(__import__('time').time(),j)).rowcount!=1:raise ValueError('job changed')
            self.db.execute('INSERT INTO job_results VALUES(?,?,?)',(j,aid,report['history_sha']))
            self.db.execute('INSERT INTO direct_receipts VALUES(?,?)',(j,canonical(receipt)))
            self.db.execute("INSERT INTO shot_media VALUES(?,?,'visual',?)",(job['project'],job['number'],aid))
            self._event(j,'accepted',{'asset':aid,'direct_receipt_sha':sha(receipt)})
        return receipt

# JSON mode reuses the LLM's own structured-generation feature. The existing strict parser
# still enforces timing, cast and schema semantics after the model responds.
def structured_draft(provider,model,idea):
    model=string(model,'model',200);idea=string(idea,'idea',12000)
    example=Path(__file__).with_name('example_screenplay.json').read_text(encoding='utf-8')
    result=provider.request('/api/chat',{'model':model,'stream':False,'format':'json','messages':[{'role':'system','content':'Return only original screenplay JSON using the fields in this example. Use valid sequential shots and dialogue times. '+example},{'role':'user','content':idea}]})
    if not isinstance(result,dict) or not isinstance(result.get('message'),dict):raise ValueError('invalid model response')
    return parse(result['message'].get('content'))
