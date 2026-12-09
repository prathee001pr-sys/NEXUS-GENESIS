"""Actual sequential local LLM chapters, approved memory and synthetic assembly."""
import argparse,json,tempfile
from pathlib import Path
from PIL import Image,ImageDraw
from studio.production import ProductionStudio,digest_file
from studio import story_memory as sm,story_compile as sc
from studio.providers import Ollama
from studio.agents import register,produce,release,package_path
from studio.movie import verify_movie
from studio.voice import plan as voice_plan,plan_sha,attach_voice

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("model");p.add_argument("output")
    x=p.parse_args();out=Path(x.output);out.mkdir(exist_ok=False)
    with tempfile.TemporaryDirectory() as d:
        root=Path(d);s=ProductionStudio(root/"workspace")
        try:
            cast=[{"id":"maya","name":"Maya","appearance":"Adult gardener in a blue coat","voice":"Calm"}]
            bible=sm.book_plan("The garden","English",cast,"Maya plants a seed and tends it.")
            key=sm.create(s,bible,bible["sha256"])["sha256"];provider=Ollama()
            for beat in ("Maya finds a seed and plants it. Two distinct silent shots.","Continue from the previous chapter: Maya waters the planted seed and later observes a sprout. Two distinct silent shots."):
                p=sm.plan(s,provider,key,x.model,beat,2)
                r=sm.generate(s,provider,p,p["sha256"])
                # Fixture-only note records actual last shot, not invented human evaluation.
                note=r["result"]["body"]["draft"]["shots"][-1]["visual"][:500]
                v=sm.review(s,r["id"],"synthetic fixture only",note)
                sm.accept(s,v,v["sha256"])
            rows=sm.history(s,key)
            if len(rows)!=2 or rows[1]["plan"]["body"]["previous"]!=rows[0]["id"] or not rows[1]["plan"]["body"]["memory"]:raise ValueError("chapter memory linkage missing")
            p=sc.compile_plan(s,key,"synthetic fixture only");r=sc.import_reviewed(s,p,p["sha256"]);project=r["project"]
            if p["body"]["seconds"]!=20:raise ValueError("unexpected compiled duration")
            for shot in s.screenplay(project)["shots"]:
                n=shot["number"];img=Image.new("RGB",(480,480),(25+n*8,45,60))
                ImageDraw.Draw(img).text((20,150),f"SYNTHETIC / AI SCRIPT / SHOT {n}",fill="white")
                f=root/f"{n}.png";img.save(f);s.bind(project,n,"visual",s.import_media(f,"image"))
                if shot["dialogue"]:
                    voices={line["speaker"]:{"engine":"espeak","voice":"en","direction":"neutral"} for line in shot["dialogue"]}
                    attach_voice(s,project,n,voices,plan_sha(voice_plan(s,project,n,voices)))
            run=register(s,project,"mixed","square");preview=produce(s,run["id"],run["id"])
            release(s,run["id"],preview["quality"]["sha256"],"synthetic fixture only")
            package=package_path(s,run["id"]);verify_movie(s,package)
            for name in ("movie.mp4","subtitles.srt"):(out/name).write_bytes((package/name).read_bytes())
            report={"chapters":rows,"compiled":r,"seconds":20,"shot_count":4,"movie_sha256":digest_file(out/"movie.mp4"),
                    "scope":"actual local LLM chapters, synthetic visual cards, fixture approvals; narrative quality not independently rated"}
            (out/"report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2))
            print(json.dumps({"chapters":2,"shot_count":4,"seconds":20,"movie_sha256":report["movie_sha256"],"scope":report["scope"]}))
        finally:s.db.close()
if __name__=="__main__":main()
