"""Bind native-engine output to existing project assets, without replacing a shot silently."""
import argparse
import json
import tempfile
from pathlib import Path
from .production import ProductionStudio
from .native_media import AceStep, normalize_audio, wan_video


def existing_slot(studio, project, number, role):
    if role not in ('visual','music','narration'): raise ValueError('invalid role')
    if not studio.db.execute('SELECT 1 FROM scenes WHERE project=? AND number=?',(project,number)).fetchone(): raise ValueError('unknown scene')
    if studio.db.execute('SELECT 1 FROM shot_media WHERE project=? AND number=? AND role=?',(project,number,role)).fetchone(): raise ValueError('slot already occupied')


def attach(studio,project,number,role,path,receipt):
    existing_slot(studio,project,number,role)
    kind='video' if role=='visual' else 'audio'
    aid=studio.import_media(path,kind)
    asset=studio.asset(aid)
    if receipt['sha256']!=asset['sha256']: raise ValueError('engine output hash mismatch')
    with studio.db:
        studio.db.execute('CREATE TABLE IF NOT EXISTS native_receipts(project TEXT, number INTEGER, role TEXT, asset TEXT NOT NULL REFERENCES media_assets(id), receipt TEXT NOT NULL, PRIMARY KEY(project,number,role), FOREIGN KEY(project,number) REFERENCES scenes(project,number))')
        # Unique slot constraint rejects competing attachment instead of overwriting.
        studio.db.execute('INSERT INTO shot_media VALUES(?,?,?,?)',(project,number,role,aid))
        safe_receipt={k:v for k,v in receipt.items() if k in ('sha256','bytes','kind','task_id','index','creative_quality','cue_plan_sha256','audio_quality')}
        studio.db.execute('INSERT INTO native_receipts VALUES(?,?,?,?,?)',(project,number,role,aid,json.dumps(safe_receipt,sort_keys=True)))
    return {'asset':aid,'sha256':asset['sha256'],'project':project,'shot':number,'role':role,'creative_quality':'not evaluated'}


def normalize_shot(studio,project,number,role,source):
    if role not in ('narration','music'): raise ValueError('audio role required')
    existing_slot(studio,project,number,role)
    with tempfile.TemporaryDirectory() as d:
        path=Path(d)/'normalized.wav'
        return attach(studio,project,number,role,path,normalize_audio(source,path))


def song_shot(studio,project,number,provider,task,index):
    existing_slot(studio,project,number,'music')
    with tempfile.TemporaryDirectory() as d:
        path=Path(d)/'music.wav'
        return attach(studio,project,number,'music',path,provider.receive(task,index,path))


def wan_shot(studio,project,number,checkout,checkpoint,reference,seed):
    existing_slot(studio,project,number,'visual')
    asset=studio.asset(reference)
    if asset['kind']!='image': raise ValueError('image reference required')
    prompt=studio.db.execute('SELECT prompt FROM scenes WHERE project=? AND number=?',(project,number)).fetchone()[0]
    with tempfile.TemporaryDirectory() as d:
        path=Path(d)/'shot.mp4'
        return attach(studio,project,number,'visual',path,wan_video(checkout,checkpoint,asset['path'],prompt,path,seed))


def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--root',default='workspace'); sub=p.add_subparsers(dest='cmd',required=True)
    def command(name):
        a=sub.add_parser(name); a.add_argument('project'); a.add_argument('number',type=int); return a
    a=command('normalize'); a.add_argument('role',choices=['music','narration']); a.add_argument('source')
    a=command('song'); a.add_argument('task'); a.add_argument('index',type=int)
    a=command('wan'); a.add_argument('checkout'); a.add_argument('checkpoint'); a.add_argument('reference'); a.add_argument('--seed',type=int,required=True)
    x=p.parse_args(); studio=ProductionStudio(x.root)
    try:
        if x.cmd=='normalize': r=normalize_shot(studio,x.project,x.number,x.role,x.source)
        elif x.cmd=='song': r=song_shot(studio,x.project,x.number,AceStep(),x.task,x.index)
        else: r=wan_shot(studio,x.project,x.number,x.checkout,x.checkpoint,x.reference,x.seed)
        print(json.dumps(r,ensure_ascii=False,indent=2))
    finally: studio.db.close()

if __name__=='__main__': main()
