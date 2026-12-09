"""Review-gated, resumable local movie assembly using existing GENESIS engines."""
import argparse
import json
import os
import shutil
import tempfile
from pathlib import Path

from .assembly import render
from .documentary import sha, require_review, credits
from .production import ProductionStudio, digest_file
from .screenplay import subtitles

def production_plan(studio, project, visual_policy="motion"):
    if visual_policy not in ("motion","mixed"):
        raise ValueError("explicit motion or mixed visual policy required")
    script=studio.screenplay(project); plan=studio.plan(project)
    quality=studio.quality(project); blockers=[]; shots=[]; start=0
    for finding in quality["findings"]:
        if finding["severity"]=="block": blockers.append(finding)
    for shot in script["shots"]:
        n=shot["number"]; assets=studio.shot_assets(project,n)
        frames=round(shot["duration"]*25)
        visual=assets.get("visual")
        if visual_policy=="motion" and visual and visual["kind"]!="video":
            blockers.append({"shot":n,"issue":"motion-only delivery requires video"})
        if visual and visual["kind"]=="video" and float(visual["metadata"]["format"]["duration"])+.04<shot["duration"]:
            blockers.append({"shot":n,"issue":"motion shorter than planned; no automatic freeze padding"})
        if shot["dialogue"] and "narration" not in assets:
            blockers.append({"shot":n,"issue":"scripted dialogue requires narration"})
        shots.append({"number":n,"start_frame":start,"frames":frames,"cast":shot["characters"],
                      "dialogue":shot["dialogue"],"camera":shot["camera"],
                      "assets":{r:{"kind":a["kind"],"sha256":a["sha256"]} for r,a in sorted(assets.items())}})
        start+=frames
    doc=None
    if plan["mode"]=="documentary":
        try: doc=require_review(studio,project)["digest"]
        except ValueError as exc: blockers.append({"issue":str(exc)})
    body={"version":1,"project":project,"mode":plan["mode"],"visual_policy":visual_policy,
          "plan_sha256":sha(plan),"screenplay_sha256":sha(script),"documentary_review":doc,
          "frames":start,"shots":shots,"blockers":blockers,"ready":not blockers}
    return {"body":body,"sha256":sha(body)}

def validate_plan(studio,project,visual_policy,reviewed_sha):
    p=production_plan(studio,project,visual_policy)
    if p["sha256"]!=reviewed_sha: raise ValueError("production plan changed or approval mismatch")
    if not p["body"]["ready"]: raise ValueError("production blockers: "+json.dumps(p["body"]["blockers"],ensure_ascii=False))
    return p

def export_movie(studio,project,destination,reviewed_sha,visual_policy="motion",aspect="vertical"):
    p=validate_plan(studio,project,visual_policy,reviewed_sha)
    dest=Path(destination).absolute()
    if dest.exists() or dest.is_symlink(): raise ValueError("new movie package directory required")
    if not dest.parent.is_dir(): raise ValueError("package parent must exist")
    # Cache is workspace-local, independent of the chosen delivery path.
    cache=studio.root/"render_cache_v1"
    with tempfile.TemporaryDirectory(prefix=".genesis-movie-",dir=dest.parent) as temp:
        stage=Path(temp)
        result=render(studio,project,stage/"movie.mp4",aspect,cache=cache)
        script=studio.screenplay(project)
        (stage/"subtitles.srt").write_text(subtitles(script["shots"]),encoding="utf-8")
        names=["movie.mp4","subtitles.srt"]
        if p["body"]["mode"]=="documentary":
            (stage/"credits.md").write_text(credits(studio,project),encoding="utf-8")
            names.append("credits.md")
        validate_plan(studio,project,visual_policy,reviewed_sha)
        receipt={"version":1,"project":project,"plan_sha256":reviewed_sha,"visual_policy":visual_policy,
                 "aspect":aspect,"files":{n:digest_file(stage/n) for n in names},
                 "planned_seconds":p["body"]["frames"]/25,"actual_seconds":result["duration"],
                 "shots":result["shots"],"cache_hits":result["cache_hits"],
                 "status":"preview_ready","quality":"technical verification only; operator review required"}
        (stage/"receipt.json").write_text(json.dumps(receipt,sort_keys=True,indent=2))
        # Exclusive package creation. Receipt published last, so partial packages cannot be approved.
        dest.mkdir()
        try:
            for name in names+["receipt.json"]: os.link(stage/name,dest/name)
        except Exception:
            # Never remove anything outside the newly created package.
            for name in names+["receipt.json"]: (dest/name).unlink(missing_ok=True)
            dest.rmdir()
            raise
    return {"directory":str(dest),"receipt":receipt,"review_sha256":sha(receipt)}

def load_preview(studio,destination):
    dest=Path(destination)
    if not dest.is_dir() or dest.is_symlink(): raise ValueError("invalid movie package")
    r=dest/"receipt.json"
    if r.is_symlink() or not r.is_file() or r.stat().st_size>65536: raise ValueError("missing or invalid preview receipt")
    data=json.loads(r.read_text())
    if data.get("version")!=1 or data.get("status")!="preview_ready": raise ValueError("invalid preview status")
    p=validate_plan(studio,data["project"],data["visual_policy"],data["plan_sha256"])
    names={"movie.mp4","subtitles.srt"}
    if p["body"]["mode"]=="documentary": names.add("credits.md")
    if set(data["files"])!=names: raise ValueError("incomplete package manifest")
    for name,expected in data["files"].items():
        f=dest/name
        if f.is_symlink() or not f.is_file() or digest_file(f)!=expected: raise ValueError("preview file integrity mismatch: "+name)
    return data

def approve_movie(studio,destination,reviewed_sha,reviewer):
    if not isinstance(reviewer,str) or not reviewer.strip() or len(reviewer)>100: raise ValueError("reviewer required")
    data=load_preview(studio,destination)
    if sha(data)!=reviewed_sha: raise ValueError("preview approval digest mismatch")
    approval={"version":1,"preview_sha256":reviewed_sha,"reviewer":reviewer.strip(),
              "status":"operator_approved","quality":"operator review recorded; creative quality not independently measured"}
    with (Path(destination)/"approval.json").open("x",encoding="utf-8") as f:
        json.dump(approval,f,sort_keys=True,indent=2)
    return approval

def verify_movie(studio,destination):
    data=load_preview(studio,destination)
    path=Path(destination)/"approval.json"
    if path.is_symlink() or not path.is_file() or path.stat().st_size>65536: raise ValueError("movie approval required")
    a=json.loads(path.read_text())
    if a.get("status")!="operator_approved" or a.get("preview_sha256")!=sha(data): raise ValueError("stale movie approval")
    return {"status":"approved_package_verified","receipt":data,"approval":a}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",default="workspace")
    sub=p.add_subparsers(dest="cmd",required=True)
    a=sub.add_parser("plan");a.add_argument("project");a.add_argument("--visual-policy",choices=["motion","mixed"],default="motion")
    a=sub.add_parser("export");a.add_argument("project");a.add_argument("destination");a.add_argument("sha256");a.add_argument("--visual-policy",choices=["motion","mixed"],default="motion");a.add_argument("--aspect",choices=["vertical","landscape","square"],default="vertical")
    a=sub.add_parser("approve");a.add_argument("destination");a.add_argument("sha256");a.add_argument("reviewer")
    a=sub.add_parser("verify");a.add_argument("destination")
    x=p.parse_args();s=ProductionStudio(x.root)
    try:
        if x.cmd=="plan": result=production_plan(s,x.project,x.visual_policy)
        elif x.cmd=="export": result=export_movie(s,x.project,x.destination,x.sha256,x.visual_policy,x.aspect)
        elif x.cmd=="approve": result=approve_movie(s,x.destination,x.sha256,x.reviewer)
        else: result=verify_movie(s,x.destination)
        print(json.dumps(result,ensure_ascii=False,indent=2))
    finally: s.db.close()

if __name__=="__main__":main()
