"""Human-reviewed documentary evidence and rights gate; not automated fact checking."""
import argparse
import hashlib
import json
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit
from .production import ProductionStudio, canonical


def sha(obj):
    return hashlib.sha256(canonical(obj).encode()).hexdigest()


def text(value, limit=2000):
    if not isinstance(value, str) or not value.strip() or len(value)>limit:
        raise ValueError('nonempty bounded text required')
    return value.strip()


def url(value):
    value=text(value, 2048)
    u=urlsplit(value)
    if u.scheme!='https' or not u.hostname or u.username or u.password:
        raise ValueError('HTTPS evidence URL required')
    return value


def review_date(value):
    if not isinstance(value,str) or date.fromisoformat(value)>date.today():
        raise ValueError('invalid review date')
    return value


def snapshot(studio, project):
    plan=studio.plan(project)
    if plan['mode']!='documentary' or not plan['scenes']:
        raise ValueError('nonempty documentary project required')
    script=studio.screenplay(project)
    assets={}
    for s in plan['scenes']:
        assets[str(s['number'])]={role:a['sha256'] for role,a in studio.shot_assets(project,s['number']).items()}
    return {'plan_sha256':sha(plan), 'script_sha256':sha(script), 'assets':assets}


def validate(studio, project, manifest):
    if not isinstance(manifest,dict) or set(manifest)!={'version','reviewer','review_date','snapshot','shots','rights'} or type(manifest['version']) is not int or manifest['version']!=1:
        raise ValueError('invalid documentary manifest')
    text(manifest['reviewer'],100); review_date(manifest['review_date'])
    current=snapshot(studio,project)
    if manifest['snapshot']!=current: raise ValueError('stale documentary snapshot')
    shots=manifest['shots']; rights=manifest['rights']
    if not isinstance(shots,dict) or set(shots)!=set(current['assets']): raise ValueError('every shot needs evidence review')
    if not isinstance(rights,dict): raise ValueError('asset rights mapping required')
    hashes={digest for assets in current['assets'].values() for digest in assets.values()}
    if set(rights)!=hashes: raise ValueError('rights required for every bound asset')
    for n,shot in shots.items():
        if not isinstance(shot,dict) or set(shot)!={'visual_type','claims','review_note'}: raise ValueError('invalid shot review')
        if shot['visual_type'] not in ('actual_footage','labeled_reconstruction','labeled_illustration'): raise ValueError('visual classification required')
        text(shot['review_note'])
        assets=studio.shot_assets(project,int(n))
        if 'visual' not in assets: raise ValueError('missing visual')
        if studio.screenplay(project)['shots'][int(n)-1]['dialogue'] and 'narration' not in assets: raise ValueError('documentary narration missing')
        if shot['visual_type']=='actual_footage' and assets['visual']['kind']!='video': raise ValueError('actual footage requires video')
        if not isinstance(shot['claims'],list) or len(shot['claims'])>100: raise ValueError('invalid claim list')
        for claim in shot['claims']:
            if not isinstance(claim,dict) or set(claim)!={'statement','sources'}: raise ValueError('invalid claim')
            text(claim['statement'])
            if not isinstance(claim['sources'],list) or not 1<=len(claim['sources'])<=10: raise ValueError('claim needs evidence')
            for source in claim['sources']:
                if not isinstance(source,dict) or set(source)!={'url','title','accessed','evidence_note'}: raise ValueError('invalid source')
                url(source['url']); text(source['title']); review_date(source['accessed']); text(source['evidence_note'])
    for digest,record in rights.items():
        if not isinstance(record,dict) or set(record)!={'basis','credit','evidence','commercial_use','review_note'}: raise ValueError('invalid rights record')
        if record['basis'] not in ('owned','permission','public_domain','licensed'): raise ValueError('unapproved rights basis')
        text(record['credit']); text(record['evidence']); text(record['review_note'])
        if record['commercial_use'] is not True: raise ValueError('commercial use not approved')
        if record['basis'] in ('licensed','public_domain'): url(record['evidence'])
    return sha(manifest)


def table(studio):
    studio.db.execute('CREATE TABLE IF NOT EXISTS documentary_reviews(project TEXT PRIMARY KEY REFERENCES projects(id), manifest TEXT NOT NULL, digest TEXT NOT NULL)')


def approve(studio,project,manifest,reviewed_sha):
    digest=validate(studio,project,manifest)
    if digest!=reviewed_sha: raise ValueError('reviewed manifest digest mismatch')
    with studio.db:
        table(studio)
        studio.db.execute('INSERT INTO documentary_reviews VALUES(?,?,?) ON CONFLICT(project) DO UPDATE SET manifest=excluded.manifest,digest=excluded.digest',(project,canonical(manifest),digest))
    return {'digest':digest,'status':'operator reviewed; factual accuracy and legal rights not independently verified'}


def require_review(studio,project):
    table(studio)
    row=studio.db.execute('SELECT manifest,digest FROM documentary_reviews WHERE project=?',(project,)).fetchone()
    if not row: raise ValueError('documentary review required before final assembly')
    m=json.loads(row[0]); digest=validate(studio,project,m)
    if digest!=row[1]: raise ValueError('documentary review integrity mismatch')
    return {'digest':digest,'manifest':m}


def credits(studio,project):
    r=require_review(studio,project); m=r['manifest']; out=['# Documentary evidence and credits','', 'Operator-reviewed manifest: '+r['digest'],'', 'Claims and rights are not independently verified.','']
    for n,shot in m['shots'].items():
        out.extend(['## Shot '+n+' — '+shot['visual_type'],shot['review_note']])
        for c in shot['claims']:
            out.append('- '+c['statement'])
            for s in c['sources']: out.append('  - '+s['title']+' — '+s['url']+' (accessed '+s['accessed']+')')
    out.append('\n## Asset credits')
    for k,v in sorted(m['rights'].items()): out.append('- '+v['credit']+' — '+v['basis']+' — '+v['evidence']+' — '+k)
    return '\n'.join(out)+'\n'


def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--root',default='workspace'); sub=p.add_subparsers(dest='cmd',required=True)
    for name in ('snapshot','verify','approve','credits'):
        a=sub.add_parser(name); a.add_argument('project')
        if name=='approve': a.add_argument('manifest'); a.add_argument('sha256')
    a=sub.add_parser('digest'); a.add_argument('manifest')
    x=p.parse_args()
    if x.cmd=='digest': print(sha(json.loads(Path(x.manifest).read_text()))); return
    s=ProductionStudio(x.root)
    try:
        if x.cmd=='snapshot': result=snapshot(s,x.project)
        elif x.cmd=='verify': result=require_review(s,x.project)
        elif x.cmd=='approve': result=approve(s,x.project,json.loads(Path(x.manifest).read_text()),x.sha256)
        else: print(credits(s,x.project)); return
        print(json.dumps(result,ensure_ascii=False,indent=2))
    finally: s.db.close()

if __name__=='__main__': main()
