"""Reviewed cinematic takes, local generation coordination, and deterministic VFX."""
import argparse
import json
import math
import tempfile
from pathlib import Path

from .creative_engines import flux_image, musetalk_video, image_file
from .native_media import wan_video, run, probe, new_output, publish
from .native_attach import existing_slot
from .production import ProductionStudio, digest_file
from .documentary import sha
from .visual_quality import inspect_video

# Fixed filters only: screenplay text never becomes FFmpeg filter syntax.
LOOKS = {
    "neutral": "null",
    "warm": "eq=contrast=1.07:saturation=1.1,colorbalance=rs=.045:bs=-.035",
    "dream": "eq=contrast=0.94:saturation=1.12,vignette=PI/5",
    "noir": "hue=s=0,eq=contrast=1.15,vignette=PI/4",
}

def shot_plan(studio, project, number):
    script = studio.screenplay(project)
    if type(number) is not int or not 1 <= number <= len(script["shots"]):
        raise ValueError("unknown shot")
    shot = script["shots"][number-1]
    if len(shot["characters"]) > 4:
        raise ValueError("at most four cast references per take; split crowded shots")
    refs = []
    for character in shot["characters"]:
        manifest = studio.character_manifest(project, character)
        ref = manifest["references"].get("front")
        # Require an explicitly reviewed reference, not just an arbitrary bound image.
        exists = studio.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='reference_candidates'").fetchone()
        if not ref or not exists or not studio.db.execute(
            "SELECT 1 FROM reference_candidates WHERE project=? AND character=? AND angle='front' AND asset=? AND state='accepted'",
            (project, character, ref["id"])).fetchone():
            raise ValueError("reviewed front reference required: " + character)
        asset = studio.asset(ref["id"])
        if asset["kind"] != "image" or asset["sha256"] != ref["sha256"]:
            raise ValueError("invalid reference")
        refs.append({"character": character, "asset": ref["id"], "sha256": ref["sha256"],
                     "profile": manifest["profile"]})
    previous = None
    if number > 1:
        prev = script["shots"][number-2]
        previous = {k: prev[k] for k in ("number","location","visual","lighting","characters")}
    prompt = studio.db.execute("SELECT prompt FROM scenes WHERE project=? AND number=?", (project, number)).fetchone()[0]
    if previous is not None:
        prompt += "\nPrevious shot continuity context (current shot instructions take priority): " + json.dumps(previous,ensure_ascii=False,sort_keys=True)
    if len(prompt)>8000:
        raise ValueError("shot prompt exceeds engine limit; shorten screenplay directions")
    body = {"project":project, "number":number, "screenplay_sha":sha(script),
            "shot":shot, "references":refs, "previous":previous, "prompt":prompt,
            "identity_quality":"not measured"}
    return {"body":body,"sha256":sha(body)}

def review_plan(studio, project, number, reviewed_sha):
    plan = shot_plan(studio, project, number)
    if plan["sha256"] != reviewed_sha:
        raise ValueError("shot plan approval mismatch")
    return plan["body"]

def table(studio):
    studio.db.execute("""CREATE TABLE IF NOT EXISTS cinematic_takes(
        id TEXT PRIMARY KEY, project TEXT NOT NULL, number INTEGER NOT NULL,
        kind TEXT NOT NULL, plan_sha TEXT NOT NULL, state TEXT NOT NULL,
        asset TEXT REFERENCES media_assets(id), request TEXT NOT NULL, receipt TEXT,
        FOREIGN KEY(project,number) REFERENCES scenes(project,number))""")

def reserve(studio, plan, kind, request):
    body = plan["body"]
    identity = sha({"plan":plan["sha256"],"kind":kind,"request":request})
    with studio.db:
        table(studio)
        if studio.db.execute("SELECT 1 FROM cinematic_takes WHERE id=?", (identity,)).fetchone():
            raise ValueError("take already recorded; inspect status, do not blindly retry")
        studio.db.execute("INSERT INTO cinematic_takes VALUES(?,?,?,?,?,'running',NULL,?,NULL)",
                          (identity,body["project"],body["number"],kind,plan["sha256"],json.dumps(request,sort_keys=True)))
    return identity

def get_take(studio, take):
    table(studio)
    row = studio.db.execute("SELECT project,number,kind,plan_sha,state,asset,request,receipt FROM cinematic_takes WHERE id=?", (take,)).fetchone()
    if not row:
        raise ValueError("unknown cinematic take")
    p,n,kind,plan,state,asset,request,receipt = row
    return {"id":take,"project":p,"number":n,"kind":kind,"plan_sha":plan,
            "state":state,"asset":asset,"request":json.loads(request),
            "receipt":json.loads(receipt) if receipt else None}

def finish(studio, take, path, kind, receipt):
    aid = studio.import_media(path, kind)
    asset = studio.asset(aid)
    if asset["sha256"] != receipt["sha256"]:
        raise ValueError("take output digest mismatch")
    row = get_take(studio, take)
    review_plan(studio, row["project"], row["number"], row["plan_sha"])
    with studio.db:
        changed = studio.db.execute("UPDATE cinematic_takes SET state='pending',asset=?,receipt=? WHERE id=? AND state='running'",
                                    (aid,json.dumps(receipt,sort_keys=True,default=str),take)).rowcount
        if changed != 1:
            raise ValueError("take state conflict")
    return get_take(studio,take)

def fail(studio, take):
    with studio.db:
        studio.db.execute("UPDATE cinematic_takes SET state='needs_review' WHERE id=? AND state='running'", (take,))

def keyframe(studio, project, number, model, seed, reviewed_sha, *, model_guard=None):
    body = review_plan(studio, project, number, reviewed_sha)
    if type(seed) is not int or not 0<=seed<2**31:
        raise ValueError("invalid seed")
    root = Path(model).resolve(strict=True)
    model_index = digest_file(root/"model_index.json")
    # No private filesystem paths stored in take receipts.
    binding = model_guard() if model_guard else None
    request = {"seed":seed,"model_index_sha":model_index}
    if binding is not None:request["model_binding"]=binding
    take = reserve(studio, {"body":body,"sha256":reviewed_sha},"keyframe",request)
    try:
        refs = [studio.asset(r["asset"])["path"] for r in body["references"]]
        with tempfile.TemporaryDirectory() as d:
            out = Path(d)/"keyframe.png"
            r = flux_image(root,body["prompt"],out,seed,references=refs,width=704,height=1280)
            image_file(out)
            expected = [x["sha256"] for x in body["references"]]
            if r.get("reference_sha256") != expected or r.get("model_index_sha256") != model_index:
                raise ValueError("generation input provenance mismatch")
            if model_guard and model_guard()!=binding:
                raise ValueError("model binding changed during generation")
            receipt={"sha256":r["sha256"],"engine":"FLUX.2 Klein",
                "references":expected,"model_index_sha256":model_index,"identity_quality":"not measured"}
            if binding is not None:receipt["model_binding"]=binding
            return finish(studio,take,out,"image",receipt)
    except Exception:
        fail(studio,take)
        raise

def grade(source, output, look):
    if look not in LOOKS:
        raise ValueError("unknown fixed look")
    dest = new_output(output,".mp4")
    probe(source,"video")
    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d)/"graded.mp4"
        run(["ffmpeg","-nostdin","-v","error","-protocol_whitelist","file,pipe","-i",Path(source).resolve(),
             "-map","0:v:0","-an","-vf",LOOKS[look],"-c:v","libx264","-threads","2","-pix_fmt","yuv420p",tmp])
        probe(tmp,"video")
        publish(tmp,dest)
    return {**probe(dest,"video"),"look":look,"note":"fixed color effect, not generated fantasy VFX"}

def bound_narration(studio, project, number):
    row = studio.db.execute("SELECT asset FROM shot_media WHERE project=? AND number=? AND role='narration'",(project,number)).fetchone()
    return row[0] if row else None

def motion(studio, take_id, reviewed_sha, checkout, checkpoint, seed, look="neutral", muse=None, *, runtime_guard=None, frame_fit=None):
    key = get_take(studio,take_id)
    if key["kind"]!="keyframe" or key["state"]!="accepted":
        raise ValueError("approved keyframe required")
    p,n = key["project"],key["number"]
    body = review_plan(studio,p,n,key["plan_sha"])
    if reviewed_sha != key["plan_sha"]:
        raise ValueError("motion plan approval mismatch")
    existing_slot(studio,p,n,"visual")
    asset = studio.asset(key["asset"])
    if asset["sha256"] != key["receipt"]["sha256"]:
        raise ValueError("keyframe integrity mismatch")
    if type(seed) is not int or not 0<=seed<2**31 or look not in LOOKS:
        raise ValueError("invalid motion configuration")
    narration = bound_narration(studio,p,n)
    narration_sha = None
    if muse is not None:
        speakers = {x["speaker"] for x in body["shot"]["dialogue"]}
        if len(body["shot"]["characters"]) != 1 or speakers != set(body["shot"]["characters"]) or not narration:
            raise ValueError("lip-sync requires one visible speaker and bound narration; split complex dialogue")
        narration_sha = studio.asset(narration)["sha256"]
    runtime = runtime_guard() if runtime_guard is not None else None
    take = reserve(studio,{"body":body,"sha256":reviewed_sha},"motion",
                   {"keyframe":take_id,"seed":seed,"look":look,"lip_sync":muse is not None,
                    "narration":narration if muse is not None else None,"narration_sha":narration_sha,"runtime":runtime})
    try:
        with tempfile.TemporaryDirectory() as d:
            work = Path(d); raw = work/"motion.mp4"
            # Explicit camera and acting instructions already in the screenplay prompt.
            # Native Wan adapter uses model defaults for frame count; do not silently trim here.
            r = wan_video(checkout,checkpoint,asset["path"],body["prompt"],raw,seed)
            if digest_file(raw)!=r["sha256"]:
                raise ValueError("Wan output digest mismatch")
            current = raw
            if frame_fit is not None:
                fitted=work/"fitted.mp4";frame_fit(current,fitted,body["shot"]["duration"]);current=fitted
            if muse is not None:
                speech = studio.asset(narration)
                if speech["sha256"]!=narration_sha or bound_narration(studio,p,n)!=narration:
                    raise ValueError("narration changed")
                synced = work/"lip.mp4"
                lip = musetalk_video(muse,current,speech["path"],synced)
                if digest_file(synced)!=lip["sha256"]:
                    raise ValueError("MuseTalk output digest mismatch")
                current = synced
            if look!="neutral":
                graded = work/"graded.mp4"
                grade(current,graded,look); current=graded
            if frame_fit is not None and (muse is not None or look!="neutral"):
                final=work/"final.mp4";frame_fit(current,final,body["shot"]["duration"]);current=final
            if runtime_guard is not None and runtime_guard()!=runtime:
                raise ValueError("runtime changed during generation")
            diagnostics=inspect_video(current,8)
            duration=diagnostics["duration_seconds"]
            target=body["shot"]["duration"]
            if not math.isfinite(duration) or duration<target-.12:
                raise ValueError("motion shorter than planned shot; explicit regeneration required")
            receipt={"sha256":digest_file(current),"engine":"Wan2.2"+("+MuseTalk" if muse else ""),
                     "keyframe_sha256":asset["sha256"],"narration_sha256":narration_sha,
                     "look":look,"diagnostics":diagnostics,"planned_seconds":target,
                     "excess_seconds":round(max(0,duration-target),3),
                     "identity_quality":"not measured","acting_quality":"not measured","lip_sync_quality":"not measured","runtime":runtime}
            return finish(studio,take,current,"video",receipt)
    except Exception:
        fail(studio,take)
        raise

def accept(studio,take_id,reviewed_sha, *, operator_review=None):
    take=get_take(studio,take_id)
    if take["state"]!="pending":
        raise ValueError("pending take required")
    p,n=take["project"],take["number"]
    asset=studio.asset(take["asset"])
    if asset["sha256"]!=reviewed_sha or reviewed_sha!=take["receipt"]["sha256"]:
        raise ValueError("reviewed take digest mismatch")
    if take["kind"]=="keyframe" and take["request"].get("model_binding") is not None:
        from .production_upgrade import validate_keyframe_review
        validate_keyframe_review(studio,take_id,operator_review)
    if take["request"].get("runtime") is not None:
        from .motion_review import validate_review
        validate_review(studio,take_id,operator_review)
    with studio.db:
        review_plan(studio,p,n,take["plan_sha"])
        if take["kind"]=="motion":
            existing_slot(studio,p,n,"visual")
            if take["request"]["lip_sync"]:
                narrator=take["request"]["narration"]
                if bound_narration(studio,p,n)!=narrator or studio.asset(narrator)["sha256"]!=take["request"]["narration_sha"]:
                    raise ValueError("narration changed after review")
            studio.db.execute("INSERT INTO shot_media VALUES(?,?,'visual',?)",(p,n,take["asset"]))
        receipt=take["receipt"]
        if operator_review is not None:receipt={**receipt,"operator_review":operator_review}
        changed=studio.db.execute("UPDATE cinematic_takes SET state='accepted',receipt=? WHERE id=? AND state='pending'",(json.dumps(receipt,sort_keys=True),take_id)).rowcount
        if changed!=1:
            raise ValueError("take state conflict")
    return get_take(studio,take_id)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",default="workspace")
    sub=p.add_subparsers(dest="cmd",required=True)
    a=sub.add_parser("plan"); a.add_argument("project"); a.add_argument("number",type=int)
    a=sub.add_parser("keyframe"); a.add_argument("project"); a.add_argument("number",type=int); a.add_argument("model"); a.add_argument("reviewed_sha"); a.add_argument("--seed",type=int,required=True)
    a=sub.add_parser("motion"); a.add_argument("take"); a.add_argument("reviewed_sha"); a.add_argument("checkout"); a.add_argument("checkpoint"); a.add_argument("--seed",type=int,required=True); a.add_argument("--look",choices=LOOKS,default="neutral"); a.add_argument("--muse")
    a=sub.add_parser("accept"); a.add_argument("take"); a.add_argument("sha256")
    a=sub.add_parser("status"); a.add_argument("take")
    a=sub.add_parser("grade"); a.add_argument("source"); a.add_argument("output"); a.add_argument("look",choices=LOOKS)
    x=p.parse_args()
    if x.cmd=="grade":
        result=grade(x.source,x.output,x.look)
    else:
        s=ProductionStudio(x.root)
        try:
            if x.cmd=="plan": result=shot_plan(s,x.project,x.number)
            elif x.cmd=="keyframe": result=keyframe(s,x.project,x.number,x.model,x.seed,x.reviewed_sha)
            elif x.cmd=="motion": result=motion(s,x.take,x.reviewed_sha,x.checkout,x.checkpoint,x.seed,x.look,x.muse)
            elif x.cmd=="accept": result=accept(s,x.take,x.sha256)
            else: result=get_take(s,x.take)
        finally:
            s.db.close()
    print(json.dumps(result,ensure_ascii=False,indent=2,default=str))

if __name__=="__main__":
    main()
