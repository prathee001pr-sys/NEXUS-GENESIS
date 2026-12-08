# GENESIS EVOLVE

The first learning scope is an optional video color preference (neutral/warm/mono/soft). All existing edit approvals and quality gates remain unchanged. This is not automated model training.

1. Record production feedback after an agent-controlled movie release. Create scores.json with integer 0–100 ratings for story, visual, audio, continuity. Use `python -m studio.evolve --root workspace feedback-plan RUN REVIEWER scores.json "Lesson"`, then `feedback RUN REVIEWER scores.json "Lesson" SHA`. `memory` lists persistent reviewed experiences.
2. Create and approve two video editing variants of the same exact source, identical settings except look. Use `compare BASELINE_ID CANDIDATE_ID REVIEWER BASELINE_SCORE CANDIDATE_SCORE NOTE`; save the result and use `record comparison.json SHA`.
3. Select at least three different source samples and run `propose CASE_ID...`. Candidate must have no negative paired gain and mean gain of at least five points. These are operator ratings and a conservative initial rule, not statistical or held-out validation.
4. Inspect and explicitly approve with `activate PROPOSAL_ID REVIEWER PROPOSAL_SHA`. Stale or failed proposals cannot activate. `profile` returns the active optional preference and history head.
5. `suggest-edit ASSET options.json` returns an edit plan using this preference; the operator must still approve and execute the existing editing workflow. Existing projects and assets are not changed.
6. `rollback-plan REVIEWER` produces a reviewed rollback digest; `rollback REVIEWER SHA` restores the previous preference. Historical records remain.

Trusted local workspace required; digests are consistency checks, not authentication. No code, model weights, permissions, risk/quality gate or release-policy changes. No automatic deployment. Tests use actual synthetic video edits and human-rating fixtures, not real comparative human studies. Feedback memory is available for operator review but is not yet injected into autonomous LLM decisions.
