"""Actual matched local advice outputs, with no fabricated human ratings."""
import argparse,json,tempfile
from pathlib import Path
from studio.production import ProductionStudio
from studio import llm_agents as agents,advice_evaluation as evaluation
from studio.providers import Ollama

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("model");p.add_argument("output")
    x=p.parse_args()
    with tempfile.TemporaryDirectory() as d:
        s=ProductionStudio(Path(d)/"workspace")
        try:
            script=json.loads((Path(__file__).parents[1]/"studio/example_screenplay.json").read_text())
            project=s.import_screenplay(script)
            provider=Ollama()
            runs=[]
            for revision in (1,2):
                p=agents.plan(s,provider,project,x.model,"motion","vertical",revision=revision)
                runs.append(agents.execute(s,provider,p,p["sha256"]))
            a,b=runs
            for k in ("project","policy","aspect","handoff_sha256","identity","memory","evolve_profile","ready"):
                if a["body"][k]!=b["body"][k]:raise ValueError("unmatched case")
            if a["result"]["body"]["deterministic_ready"] or b["result"]["body"]["deterministic_ready"]:
                raise ValueError("production veto changed")
            report={"scope":"actual matched local inference; no human ratings or promotion",
                    "baseline":a,"candidate":b,"evaluation":evaluation.summary(s)}
            if report["evaluation"]["cases"]!=0:raise ValueError("unexpected ratings")
            with Path(x.output).open("x",encoding="utf-8") as f:json.dump(report,f,ensure_ascii=False,indent=2)
            print(json.dumps({"baseline":a["steps"][:2],"candidate":b["steps"][:2],"evaluation":report["evaluation"],"veto_preserved":True},ensure_ascii=False,indent=2))
        finally:s.db.close()
if __name__=="__main__":main()
