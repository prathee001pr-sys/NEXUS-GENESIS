"""Review-gated FLUX reference generation bound to complete local model inventory."""
import argparse,json,tempfile
from pathlib import Path
from .runtime import verify_manifest,cuda_probe
from .documentary import sha
from .production import ProductionStudio,canonical,digest_file
from .creative_attach import ANGLES,candidates_table,candidate
from .creative_engines import flux_image

def reference_plan(studio,project,character,angle,root,manifest,model_sha,seed):
    if angle not in ANGLES or type(seed) is not int or not 0<=seed<2**31:raise ValueError("invalid angle or seed")
    verified=verify_manifest(root,manifest,model_sha,"flux")
    if "model_index.json" not in verified["files"]:raise ValueError("FLUX snapshot missing model index")
    m=studio.character_manifest(project,character)
    if angle in m["references"]:raise ValueError("reference slot already occupied")
    front=m["references"].get("front")
    candidates_table(studio)
    if angle!="front" and (not front or not studio.db.execute(
        "SELECT 1 FROM reference_candidates WHERE project=? AND character=? AND angle='front' AND asset=? AND state='accepted'",
        (project,character,front["id"])).fetchone()):
        raise ValueError("reviewed front reference required")
    body={"project":project,"character":character,"angle":angle,"profile":m["profile"],
          "front":front,"model_manifest_sha256":model_sha,"seed":seed,
          "width":768,"height":1024}
    return {"body":body,"sha256":sha(body)}

def generate(studio,root,manifest,record,reviewed_sha):
    if not isinstance(record,dict) or set(record)!={"body","sha256"} or record["sha256"]!=reviewed_sha or sha(record["body"])!=reviewed_sha:
        raise ValueError("reference approval mismatch")
    b=record["body"]
    args=(studio,b["project"],b["character"],b["angle"],root,manifest,b["model_manifest_sha256"],b["seed"])
    if reference_plan(*args)!=record:raise ValueError("reference plan changed")
    hw=cuda_probe()
    if not (hw.get("available") and hw.get("compute_pass") and hw.get("bf16")):raise RuntimeError("actual CUDA BF16 computation required")
    studio.db.execute("""CREATE TABLE IF NOT EXISTS gpu_reference_jobs(
        id TEXT PRIMARY KEY, body TEXT NOT NULL, state TEXT NOT NULL, result TEXT)""")
    with studio.db:
        if studio.db.execute("SELECT 1 FROM gpu_reference_jobs WHERE id=?",(reviewed_sha,)).fetchone():raise ValueError("request already recorded; inspect before retry")
        studio.db.execute("INSERT INTO gpu_reference_jobs VALUES(?,?,'running',NULL)",(reviewed_sha,canonical(b)))
    try:
        with tempfile.TemporaryDirectory() as d:
            out=Path(d)/"reference.png"
            refs=[studio.asset(b["front"]["id"])["path"]] if b["front"] else []
            prompt="Original fictional adult character reference. "+canonical(b["profile"])+". Camera angle: "+b["angle"]+". Natural lighting, single character."
            receipt=flux_image(root,prompt,out,b["seed"],references=refs,width=b["width"],height=b["height"])
            from PIL import Image
            expected_refs=[b["front"]["sha256"]] if b["front"] else []
            expected_index=manifest["body"]["files"]["model_index.json"]["sha256"]
            if (receipt.get("engine")!="FLUX.2 Klein" or receipt.get("seed")!=b["seed"]
                    or receipt.get("reference_sha256")!=expected_refs
                    or receipt.get("model_index_sha256")!=expected_index
                    or receipt.get("sha256")!=digest_file(out)):
                raise ValueError("reference generation provenance mismatch")
            with Image.open(out) as image:
                if image.size!=(b["width"],b["height"]):raise ValueError("reference output dimensions mismatch")
            if reference_plan(*args)!=record:raise ValueError("reference plan changed during generation")
            result=candidate(studio,b["project"],b["character"],b["angle"],out,receipt)
        result.update({"request":reviewed_sha,"model_manifest_sha256":b["model_manifest_sha256"],
                       "device":hw.get("name"),"creative_quality":"operator review required"})
        with studio.db:studio.db.execute("UPDATE gpu_reference_jobs SET state='pending_review',result=? WHERE id=? AND state='running'",(canonical(result),reviewed_sha))
        return result
    except Exception:
        with studio.db:studio.db.execute("UPDATE gpu_reference_jobs SET state='needs_review' WHERE id=? AND state='running'",(reviewed_sha,))
        raise

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--root",default="workspace")
    sub=p.add_subparsers(dest="cmd",required=True)
    a=sub.add_parser("plan");a.add_argument("project");a.add_argument("character");a.add_argument("angle",choices=ANGLES);a.add_argument("model");a.add_argument("manifest");a.add_argument("model_sha");a.add_argument("--seed",type=int,required=True)
    a=sub.add_parser("generate");a.add_argument("model");a.add_argument("manifest");a.add_argument("plan_json");a.add_argument("sha256")
    x=p.parse_args();s=ProductionStudio(x.root)
    try:
        m=json.loads(Path(x.manifest).read_text())
        if x.cmd=="plan":r=reference_plan(s,x.project,x.character,x.angle,x.model,m,x.model_sha,x.seed)
        else:r=generate(s,x.model,m,json.loads(Path(x.plan_json).read_text()),x.sha256)
        print(json.dumps(r,ensure_ascii=False,indent=2))
    finally:s.db.close()
if __name__=="__main__":main()
