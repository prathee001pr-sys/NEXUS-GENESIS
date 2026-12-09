"""Actual local LLM advisory smoke using only original synthetic fixtures."""
import argparse,json,tempfile
from pathlib import Path
from studio.production import ProductionStudio
from studio.evolve import memory
from studio.llm_agents import plan,execute
from studio.providers import Ollama
from studio.agents import ROLES
from scripts.demo_release import demo

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("model");p.add_argument("output")
    x=p.parse_args()
    with tempfile.TemporaryDirectory() as temp:
        root=Path(temp)/"fixture"
        demo(root)
        s=ProductionStudio(root/"workspace")
        try:
            feedback=memory(s)["entries"]
            if len(feedback)!=1:raise ValueError("fixture feedback missing")
            script=json.loads((Path(__file__).parents[1]/"studio/example_screenplay.json").read_text())
            script["title"]="Original unfinished garden film"
            project=s.import_screenplay(script)
            provider=Ollama()
            record=plan(s,provider,project,x.model,"motion","vertical",[feedback[0]["id"]])
            result=execute(s,provider,record,record["sha256"])
            if result["state"]!="review_required" or [step["role"] for step in result["steps"]]!=list(ROLES):
                raise ValueError("five roles did not complete")
            if result["result"]["body"]["deterministic_ready"] or result["steps"][3]["decision"]["task_id"]!="none":
                raise ValueError("blocked production must remain blocked")
            if s.shot_assets(project,1):raise ValueError("advice must not mutate project assets")
            result["evidence_scope"]="actual five local LLM calls, synthetic prior production feedback, no autonomous execution"
            with Path(x.output).open("x",encoding="utf-8") as f:json.dump(result,f,ensure_ascii=False,indent=2)
            print(json.dumps({"roles":result["steps"],"selected_feedback":result["result"]["body"]["selected_feedback"],
                              "deterministic_ready":False,"state":result["state"]},ensure_ascii=False,indent=2))
        finally:s.db.close()
if __name__=="__main__":main()
