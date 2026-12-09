# Batches 35–37 — matched agent review, chapter PWA, preview recovery

## Batch 35: matched advice evaluation
Use the same project, policy, aspect, local model identity, deterministic handoff, selected EVOLVE memory and active profile for both advice revisions. The existing CLI now accepts --revision 1 or --revision 2 on its plan command. Review and execute both plans through studio.llm_agents. The two completed runs must differ in advice revision while their underlying reviewed production context matches.

Prepare scores.json with director and research objects, each containing baseline and candidate integer ratings from 0 to 100. A human reviewer assesses the actual notes; never invent ratings from model confidence or fixture scores.

    python -m studio.advice_evaluation --root workspace pair BASELINE_SHA CANDIDATE_SHA REVIEWER scores.json "Observed lesson" > evaluation.json
    python -m studio.advice_evaluation --root workspace record evaluation.json REVIEW_SHA
    python -m studio.advice_evaluation --root workspace summary

The comparison stores exact result digests and human observations; duplicate use of a baseline or candidate is rejected. Summary reports mean and worst paired gains, counts distinct projects and requires at least three distinct projects to mark sufficient_for_review. It does not claim statistical significance, train weights, promote a prompt, change preferences or weaken production gates. PWA EVOLVE displays the summary; entering evaluation ratings remains CLI-only. Actual paired inference smoke emits both outputs without human ratings.

## Batch 36: local Stories view
Authenticate to the loopback dashboard, open Stories, enter title, premise, language and one or two fixed character profiles. Review and approve the story bible. Open the story, choose a local model, next chapter beat and 1–6 shots. Review and approve generation. Refresh chapter status, inspect the complete pending draft, enter reviewer and continuity note, then approve chapter acceptance. Repeat per chapter. Compile and review accepted chapters before importing a new production project. No automatic media generation or release. The existing single local worker and owner/origin/session gates apply; logout clears visible story state. Keep independent CLI writers stopped. Story ceiling remains 20 chapters and context bound may reject earlier.

## Batch 37: existing preview recovery
For interrupted production in rendering or needs_review state, use Review existing preview recovery in its project. A complete preview and current production plan must pass the existing independent technical review. Enter reviewer and approve the exact recovery digest. Recovery rechecks and restores preview_review without invoking rendering or authorizing final release. Incomplete/missing/stale packages are rejected. The normal final owner review is still required. The recovery audit event is recorded after existing preview recovery; this is not a distributed crash-proof transaction. No blind retry.

## Evidence
Previous final CI 48235380447 passed 296-test threshold on Python 3.11/3.12/3.13 and basic secret check. Actual sequential chapter smoke 48235269025 passed two chapters, four shots, 20 seconds of synthetic assembly; artifact 16251193306, movie SHA aad7aa74c363f9418ea2df1833b624b69c8c891c6943159fc38a3d7c96bfce20. Director and Research selected the relevant new task IDs. This is not proof of creative quality gain. New regression target 303 tests, browser fixture includes Stories and mocked model, actual paired model workflow emits evidence for human review. Check exact completed workflow results. Actual GPU cinematic/music, natural commercial Hindi voice, representative ASR, physical Android and private hosting remain unresolved.
