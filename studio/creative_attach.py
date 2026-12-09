"""Character reference review and local creative output attachment."""
import argparse
import json
import tempfile
import uuid
from pathlib import Path
from .creative_engines import flux_image, musetalk_video, hyperframes_video, image_file
from .production import ProductionStudio, canonical
from .native_attach import existing_slot, attach

ANGLES = ('front','left','right','full_body','expression','wardrobe')


def candidates_table(studio):
    studio.db.execute('''CREATE TABLE IF NOT EXISTS reference_candidates(
        id TEXT PRIMARY KEY, project TEXT NOT NULL, character TEXT NOT NULL,
        angle TEXT NOT NULL, asset TEXT NOT NULL REFERENCES media_assets(id),
        provenance TEXT NOT NULL, state TEXT NOT NULL CHECK(state IN ('pending','accepted')),
        FOREIGN KEY(project,character) REFERENCES characters(project,name))''')


def candidate(studio, project, character, angle, source, receipt):
    if angle not in ANGLES: raise ValueError('unsupported reference angle')
    studio.character_manifest(project,character)
    image_file(source)
    asset_id=studio.import_media(source,'image'); asset=studio.asset(asset_id)
    if asset['sha256']!=receipt.get('sha256'): raise ValueError('candidate digest mismatch')
    provenance={k:v for k,v in receipt.items() if k in ('engine','sha256','seed','reference_sha256','model_index_sha256')}
    cid=uuid.uuid4().hex
    with studio.db:
        candidates_table(studio)
        studio.db.execute('INSERT INTO reference_candidates VALUES(?,?,?,?,?,?,?)',
            (cid,project,character,angle,asset_id,canonical(provenance),'pending'))
    return {'candidate':cid,'asset':asset_id,'sha256':asset['sha256'],'state':'pending','identity_consistency':'not measured'}


def generate_reference(studio,project,character,angle,model,seed):
    if angle not in ANGLES: raise ValueError('unsupported reference angle')
    manifest=studio.character_manifest(project,character)
    profile=manifest['profile']
    # Profile includes appearance/wardrobe, not a biometric identity guarantee.
    prompt=('Original fictional adult character reference, preserve appearance and wardrobe. '
            +canonical(profile)+'. Camera reference: '+angle+'. Natural realistic lighting, single character.')
    # A reviewed front reference is mandatory for any non-front angle.
    front=manifest['references'].get('front')
    if angle!='front' and not front: raise ValueError('approve front reference before generating additional angles')
    refs=[studio.asset(front['id'])['path']] if front else []
    with tempfile.TemporaryDirectory() as d:
        out=Path(d)/'reference.png'
        receipt=flux_image(model,prompt,out,seed,references=refs)
        return candidate(studio,project,character,angle,out,receipt)


def accept_reference(studio,cid,reviewed_sha):
    candidates_table(studio)
    with studio.db:
        row=studio.db.execute('SELECT project,character,angle,asset,state FROM reference_candidates WHERE id=?',(cid,)).fetchone()
        if not row or row[4]!='pending': raise ValueError('pending reference candidate required')
        p,c,a,aid,_=row; asset=studio.asset(aid)
        if asset['sha256']!=reviewed_sha: raise ValueError('reviewed candidate hash mismatch')
        # Inserting (rather than upserting) prevents silent reference replacement.
        studio.db.execute('INSERT INTO character_refs VALUES(?,?,?,?)',(p,c,a,aid))
        studio.db.execute("UPDATE reference_candidates SET state='accepted' WHERE id=? AND state='pending'",(cid,))
    return {'candidate':cid,'asset':aid,'state':'accepted','sha256':reviewed_sha,'identity_consistency':'operator reviewed; not quantitatively measured'}


def lip_shot(studio,project,number,checkout,video_asset,audio_asset):
    existing_slot(studio,project,number,'visual')
    video,audio=studio.asset(video_asset),studio.asset(audio_asset)
    if video['kind']!='video' or audio['kind']!='audio': raise ValueError('video and audio asset required')
    previous=studio.db.execute("SELECT asset FROM shot_media WHERE project=? AND number=? AND role='narration'",(project,number)).fetchone()
    if previous and previous[0]!=audio_asset: raise ValueError('existing narration differs from lip-sync source')
    with tempfile.TemporaryDirectory() as d:
        out=Path(d)/'lip.mp4'
        receipt=musetalk_video(checkout,video['path'],audio['path'],out)
        aid=studio.import_media(out,'video'); asset=studio.asset(aid)
        if asset['sha256']!=receipt.get('sha256'): raise ValueError('engine output hash mismatch')
        # The assembly engine uses separately bound narration, not video audio.
        # Bind both atomically and refuse conflicting existing media.
        with studio.db:
            studio.db.execute('CREATE TABLE IF NOT EXISTS native_receipts(project TEXT, number INTEGER, role TEXT, asset TEXT NOT NULL REFERENCES media_assets(id), receipt TEXT NOT NULL, PRIMARY KEY(project,number,role), FOREIGN KEY(project,number) REFERENCES scenes(project,number))')
            studio.db.execute("INSERT INTO shot_media VALUES(?,?,'visual',?)",(project,number,aid))
            studio.db.execute("INSERT OR IGNORE INTO shot_media VALUES(?,?,'narration',?)",(project,number,audio_asset))
            actual=studio.db.execute("SELECT asset FROM shot_media WHERE project=? AND number=? AND role='narration'",(project,number)).fetchone()
            if not actual or actual[0]!=audio_asset: raise ValueError('concurrent narration conflict')
            provenance={'engine':'MuseTalk','sha256':asset['sha256'],'input_video_sha256':video['sha256'],'input_audio_sha256':audio['sha256'],'lip_sync_quality':'not measured'}
            studio.db.execute("INSERT INTO native_receipts VALUES(?,?,'visual',?,?)",(project,number,aid,canonical(provenance)))
        return {'asset':aid,'narration':audio_asset,'sha256':asset['sha256'],'project':project,'shot':number,'role':'visual','lip_sync_quality':'not measured'}


def render_shot(studio,project,number,composition):
    existing_slot(studio,project,number,'visual')
    with tempfile.TemporaryDirectory() as d:
        out=Path(d)/'composition.mp4'
        return attach(studio,project,number,'visual',out,hyperframes_video(composition,out))


def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--root',default='workspace'); sub=p.add_subparsers(dest='cmd',required=True)
    a=sub.add_parser('reference'); a.add_argument('project'); a.add_argument('character'); a.add_argument('angle',choices=ANGLES); a.add_argument('model'); a.add_argument('--seed',type=int,required=True)
    a=sub.add_parser('accept'); a.add_argument('candidate'); a.add_argument('sha256')
    a=sub.add_parser('lip'); a.add_argument('project'); a.add_argument('shot',type=int); a.add_argument('checkout'); a.add_argument('video_asset'); a.add_argument('audio_asset')
    a=sub.add_parser('render'); a.add_argument('project'); a.add_argument('shot',type=int); a.add_argument('composition')
    x=p.parse_args(); s=ProductionStudio(x.root)
    try:
        if x.cmd=='reference': r=generate_reference(s,x.project,x.character,x.angle,x.model,x.seed)
        elif x.cmd=='accept': r=accept_reference(s,x.candidate,x.sha256)
        elif x.cmd=='lip': r=lip_shot(s,x.project,x.shot,x.checkout,x.video_asset,x.audio_asset)
        else: r=render_shot(s,x.project,x.shot,x.composition)
        print(json.dumps(r,ensure_ascii=False,indent=2))
    finally: s.db.close()

if __name__=='__main__': main()
