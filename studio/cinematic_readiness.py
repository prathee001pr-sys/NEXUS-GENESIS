"""Opt-in cinematic continuity, per-line performance and final human release gate.

Uses existing local assets and voice engines. No automatic biometric, emotional
quality or commercial rights claims. The legacy synthetic demo remains unchanged.
"""
import argparse
import json
from pathlib import Path

from . import agents, voice
from .audio_review import measure
from .documentary import sha
from .production import ProductionStudio, digest_file
from .screenplay import string

VISUAL_CHECKS = ("identity", "wardrobe", "continuity", "acting", "camera")
VOICE_CHECKS = ("speaker", "pronunciation", "emotion", "timing", "rights")


def record(body):
    return {"body": body, "sha256": sha(body)}


def verify(recorded, approved_sha):
    if (not isinstance(recorded, dict) or set(recorded) != {"body", "sha256"}
            or recorded["sha256"] != approved_sha or sha(recorded["body"]) != approved_sha):
        raise ValueError("review approval digest mismatch")
    return recorded["body"]


def performance_plan(studio, project, number, profiles, controls):
    """Retain each speaker's identity, allow bounded individual line delivery."""
    base = voice.plan(studio, project, number, profiles)
    if not isinstance(controls, list) or len(controls) != len(base["lines"]):
        raise ValueError("one delivery control per line required")
    lines = []
    for line, control in zip(base["lines"], controls):
        p = dict(base["voices"][line["speaker"]])
        if not isinstance(control, dict):
            raise ValueError("invalid delivery control")
        if p["engine"] == "espeak":
            if set(control) != {"direction"} or control["direction"] not in voice.DIRECTIONS:
                raise ValueError("invalid eSpeak delivery direction")
        else:
            if set(control) != {"length_scale"}:
                raise ValueError("Piper supports pace only, not an emotion guarantee")
        p.update(control)
        lines.append({"line": line, "profile": voice.profile(p)})
    return record({"base": base, "controls": controls, "performances": lines})


def render_performance(studio, reviewed, approved_sha, output):
    b = verify(reviewed, approved_sha)
    p = b["base"]
    if performance_plan(studio, p["project"], p["number"], p["voices"], b["controls"]) != reviewed:
        raise ValueError("performance plan changed")
    # Reuse sample-accurate renderer. Aliases are internal only and restored
    # in the receipt; no change to speaker identity or screenplay timing.
    render = dict(p, lines=[], voices={})
    for i, item in enumerate(b["performances"]):
        alias = "line_" + str(i)
        render["lines"].append(dict(item["line"], speaker=alias))
        render["voices"][alias] = item["profile"]
    output = Path(output)
    result = voice.render_plan(render, output)
    if performance_plan(studio, p["project"], p["number"], p["voices"], b["controls"]) != reviewed:
        raise ValueError("performance changed during render; output is unapproved")
    for item, receipt in zip(b["performances"], result["lines"]):
        receipt["speaker"] = item["line"]["speaker"]
    return {**result, "plan_sha256": approved_sha, "attachment": "not attached",
            "emotion_quality": "human listening required"}


def _references(studio, project, character):
    manifest = studio.character_manifest(project, character)
    refs = manifest["references"]
    if "front" not in refs:
        raise ValueError("reviewed front reference required: " + character)
    exists = studio.db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='reference_candidates'").fetchone()
    if not exists:
        raise ValueError("reference review evidence missing")
    result = {}
    for angle, ref in sorted(refs.items()):
        if not studio.db.execute(
            "SELECT 1 FROM reference_candidates WHERE project=? AND character=? AND angle=? AND asset=? AND state='accepted'",
            (project, character, angle, ref["id"])).fetchone():
            raise ValueError("unreviewed reference: " + character + "/" + angle)
        a = studio.asset(ref["id"])
        if a["kind"] != "image" or a["sha256"] != ref["sha256"]:
            raise ValueError("reference digest mismatch")
        result[angle] = {"asset": ref["id"], "sha256": a["sha256"]}
    return {"profile": manifest["profile"], "references": result}


def snapshot(studio, project):
    script = studio.screenplay(project)
    cast = {}
    shots = []
    for shot in script["shots"]:
        number = shot["number"]
        for cid in shot["characters"]:
            if cid not in cast:
                cast[cid] = _references(studio, project, cid)
        assets = studio.shot_assets(project, number)
        if "visual" not in assets or assets["visual"]["kind"] != "video":
            raise ValueError("cinematic motion required for shot " + str(number))
        visual = assets["visual"]
        item = {"number": number, "shot": shot,
                "visual_sha256": visual["sha256"], "voice": None}
        if shot["dialogue"]:
            if "narration" not in assets:
                raise ValueError("missing dialogue audio")
            a = assets["narration"]
            metrics = measure(a["path"])
            if (digest_file(a["path"]) != a["sha256"]
                    or abs(metrics["seconds"] - shot["duration"]) > .041
                    or metrics["clipped_samples"] or metrics["active_fraction"] < .001):
                raise ValueError("dialogue technical gate failed")
            item["voice"] = {"sha256": a["sha256"], "metrics": metrics}
        shots.append(item)
    return record({"project": project, "screenplay_sha256": sha(script),
                   "cast": cast, "shots": shots,
                   "scope": "asset-bound evidence; not an automatic creative score"})


def review_plan(studio, run, reviewer, reviews):
    r = agents.current(studio, run)
    if r["state"] != "preview_review" or r["body"]["policy"] != "motion":
        raise ValueError("motion preview awaiting operator review required")
    quality = agents.technical_review(studio, run)
    if quality != r["quality"]:
        raise ValueError("technical preview evidence changed")
    snap = snapshot(studio, r["body"]["project"])
    if not isinstance(reviews, list) or len(reviews) != len(snap["body"]["shots"]):
        raise ValueError("all shots must be reviewed")
    cleaned = []
    for shot, review in zip(snap["body"]["shots"], reviews):
        if (not isinstance(review, dict) or set(review) != {"number", "visual", "voice", "note"}
                or type(review["number"]) is not int or review["number"] != shot["number"]):
            raise ValueError("ordered shot review required")
        if review["visual"] != dict.fromkeys(VISUAL_CHECKS, "pass"):
            raise ValueError("visual continuity veto")
        expected = dict.fromkeys(VOICE_CHECKS, "pass") if shot["voice"] else None
        if review["voice"] != expected:
            raise ValueError("dialogue quality or rights veto")
        cleaned.append(dict(review, note=string(review["note"], "review note", 2000)))
    return record({"run": run, "reviewer": string(reviewer, "reviewer", 100),
                   "snapshot_sha256": snap["sha256"], "quality_sha256": quality["sha256"],
                   "reviews": cleaned, "scope": "human review, no automated identity or licensing verification"})


def release(studio, reviewed, approved_sha):
    b = verify(reviewed, approved_sha)
    if review_plan(studio, b["run"], b["reviewer"], b["reviews"]) != reviewed:
        raise ValueError("cinematic review stale")
    # Persist review evidence before invoking existing operator-only release.
    # Run with exclusive workspace ownership, as in the prior recovery flow.
    with studio.db:
        studio.db.execute("CREATE TABLE IF NOT EXISTS cinematic_final_reviews(id TEXT PRIMARY KEY, run TEXT NOT NULL, record TEXT NOT NULL)")
        studio.db.execute("INSERT OR IGNORE INTO cinematic_final_reviews VALUES(?,?,?)",
                          (approved_sha, b["run"], json.dumps(reviewed, sort_keys=True, ensure_ascii=False)))
        stored = studio.db.execute("SELECT run,record FROM cinematic_final_reviews WHERE id=?", (approved_sha,)).fetchone()
        if stored[0] != b["run"] or json.loads(stored[1]) != reviewed:
            raise ValueError("stored cinematic review integrity mismatch")
    if review_plan(studio, b["run"], b["reviewer"], b["reviews"]) != reviewed:
        raise ValueError("cinematic review changed before release")
    return agents.release(studio, b["run"], b["quality_sha256"], b["reviewer"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default="workspace")
    sub = parser.add_subparsers(dest="action", required=True)
    a = sub.add_parser("snapshot")
    a.add_argument("project")
    a = sub.add_parser("performance-plan")
    a.add_argument("project"); a.add_argument("shot", type=int)
    a.add_argument("profiles"); a.add_argument("controls")
    a = sub.add_parser("performance-render")
    a.add_argument("record"); a.add_argument("sha256"); a.add_argument("output")
    a = sub.add_parser("review")
    a.add_argument("run"); a.add_argument("reviewer"); a.add_argument("reviews")
    a = sub.add_parser("release")
    a.add_argument("record"); a.add_argument("sha256")
    args = parser.parse_args()
    studio = ProductionStudio(args.root)
    def read(path):
        return json.loads(Path(path).read_text(encoding="utf-8"))
    try:
        if args.action == "snapshot":
            result = snapshot(studio, args.project)
        elif args.action == "performance-plan":
            result = performance_plan(studio, args.project, args.shot, read(args.profiles), read(args.controls))
        elif args.action == "performance-render":
            result = render_performance(studio, read(args.record), args.sha256, args.output)
        elif args.action == "review":
            result = review_plan(studio, args.run, args.reviewer, read(args.reviews))
        else:
            result = release(studio, read(args.record), args.sha256)
        print(json.dumps(result, ensure_ascii=False, indent=2))
    finally:
        studio.db.close()


if __name__ == "__main__":
    main()
