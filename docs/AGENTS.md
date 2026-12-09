# Five-role coordination

This is a deterministic local coordination layer around the existing production modules, not five trained models or unrestricted autonomous agents. Each role produces a distinct handoff:

- Director: validated screenplay and frame timeline.
- Research: documentary evidence and rights review state.
- Creative: missing visual, dialogue, character reference and optional soundtrack tasks, with the relevant existing module names.
- Production: approved movie plan and resumable FFmpeg export.
- Quality: preflight veto, independent output format/duration/subtitle checks and OpenCV diagnostic flags, followed by operator review.

Run `python -m studio.agents --root workspace register PROJECT --policy mixed --aspect square` (motion and vertical are defaults). Review all task handoffs and prepare missing assets using the listed modules. Register again after project changes; old digests become stale. `history RUN` shows ordered role events; `status RUN` shows the persisted report.

When ready, explicitly approve the current digest with `produce RUN RUN_SHA`. Output is restricted to workspace/agent_exports/RUN. Actual movie export uses existing verified assets and assembly cache. A separate technical reviewer checks the preview, but cannot judge creative quality. Missing/corrupted input, stale handoffs and unresolved blockers prevent production.

Inspect the preview yourself and use `release RUN QUALITY_SHA REVIEWER` only after approval. It verifies the existing output and records operator approval; agents do not release on their own. If a preview was completely exported before an interruption, `recover RUN` independently checks and recovers that preview without repeating export. If export is incomplete, inspect state manually; do not blindly retry.

The local database and files must be trusted; digests detect accidental inconsistency but are not authentication or adversarial tamper protection. No automatic model installation, model execution, external research, self-learning or external publication in this module. Tests use real FFmpeg/OpenCV on synthetic assets.
