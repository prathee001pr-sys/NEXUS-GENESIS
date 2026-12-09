# Batches 56–60: local production queue UI and release inspection
- 56: authenticated PWA Queue view for reviewed previews; explicit add/start/cancel/reconcile. Existing direct preview route remains; stop independent CLI writers. Edit queue remains CLI only.
- 57: cancellation only for never-started queue entries; ambiguous running/failed output must be reconciled, never automatically retried.
- 58: imported chapter exports expose per-chapter timing coverage and missing media, tied to existing reviewed story provenance.
- 59: project-balanced EVOLVE human evaluation gate displayed in PWA, no promotion.
- 60: read-only production acceptance inspection, no claim of physical Android, GPU inference, licensing or actual deployment. Browser fixture now exercises queued preview through playback and final review.
Baseline 337 tests passed, actual Ollama CPU workflow passed (two chapters, four shots, 20-second synthetic visual preview). New regression target 342. No paid provisioning, main merge or TITAN trading changes.
