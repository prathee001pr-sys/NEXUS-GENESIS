"""Actual local AI draft to a reviewed synthetic preview; no AI visual claim."""
import argparse,json,tempfile
from pathlib import Path
from PIL import Image,ImageDraw
from studio.production import ProductionStudio,digest_file
from studio.providers import Ollama
from studio.local_llm import plan
from studio import draft_workflow as dw
from studio.voice import plan as voice_plan,plan_sha,attach_voice
from studio.agents import register,produce,release,package_path
from studio.movie import verify_movie
from studio.backup import backup,restore

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("model");p.add_argument("output")
    x=p.parse_args();out=Path(x.output).absolute();out.mkdir(exist_ok=False)
    with tempfile.TemporaryDirectory() as d:
        root=Path(d);s=ProductionStudio(root/"workspace")
        try:
            provider=Ollama()
            record=plan(provider,x.model,"One adult gardener discovers a glowing seed in a quiet greenhouse. Make one original silent five-second scene.")
            draft=dw.generate(s,provider,record,record["sha256"])
            review=dw.review_plan(s,draft["id"],"synthetic fixture only")
            imported=dw.import_reviewed(s,review,review["sha256"])
            project=imported["project"]
            # A deliberately labeled synthetic still, not model-generated footage.
            img=Image.new("RGB",(480,480),(24,55,49))
            draw=ImageDraw.Draw(img)
            draw.rectangle((70,70,410,410),outline=(175,220,195),width=4)
            draw.text((90,180),"GENESIS SYNTHETIC PREVIEW",fill="white")
            draw.text((90,220),"AI SCRIPT / NOT AI FOOTAGE",fill="white")
            f=root/"card.png";img.save(f)
            s.bind(project,1,"visual",s.import_media(f,"image"))
            shot=s.screenplay(project)["shots"][0]
            if shot["dialogue"]:
                voices={line["speaker"]:{"engine":"espeak","voice":"en","direction":"neutral"} for line in shot["dialogue"]}
                attach_voice(s,project,1,voices,plan_sha(voice_plan(s,project,1,voices)))
            r=register(s,project,"mixed","square")
            preview=produce(s,r["id"],r["id"])
            release(s,r["id"],preview["quality"]["sha256"],"synthetic fixture only")
            package=package_path(s,r["id"]);verify_movie(s,package)
            for name in ("movie.mp4","subtitles.srt"):
                (out/name).write_bytes((package/name).read_bytes())
            report={"draft":imported,"movie_sha256":digest_file(out/"movie.mp4"),
                    "technical_review":preview["quality"],"scope":"actual local LLM draft; synthetic still and optional eSpeak; fixture review only"}
        finally:s.db.close()
        b=backup(root/"workspace",root/"backup");restore(root/"backup",root/"restored",b["sha256"])
        other=ProductionStudio(root/"restored")
        try:
            if dw.status(other,draft["id"])!=imported:raise ValueError("draft provenance restore mismatch")
            verify_movie(other,package_path(other,r["id"]))
        finally:other.db.close()
        report["restore_verified"]=True
        (out/"report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
        print(json.dumps({"title":imported["result"]["draft"]["title"],"draft_state":imported["state"],
            "movie_sha256":report["movie_sha256"],"restore_verified":True,"scope":report["scope"]},ensure_ascii=False,indent=2))
if __name__=="__main__":main()
