# NEXUS GENESIS Batch 09 checkpoint

Parent: 316d177328d861c2f4abbea3a3d4d2f6b3f58b63 (Batch 08, 111 tests and all three hosted Python CI jobs plus basic secret check green).

Batch 09 adds a review-gated movie export module and per-shot content-addressed FFmpeg segment cache with SHA-256 verification. It checks ordered frame timeline, dialogue/narration requirements, visual delivery policy and documentary reviews. Outputs are a reviewable MP4/SRT/receipt package (plus documentary credits). Reuse verified completed segments after interrupted concatenation. Final operator approval is separate. CI requires at least 120 tests with no skips; use the hosted workflow for actual results.

No changes to trading TITAN or main. Existing SOURCE_SHA256.json is the Batch 07 package snapshot, not the current source inventory. The exact Git commit is authoritative. No actual AI inference or autonomous generation claimed. Long-duration, multi-speaker, natural acting, full model installation, OpenMontage runtime, and professional quality validation remain pending. Cache is local, not a distributed lock or security boundary; trusted workspace required. Resume toward documentary retrieval and evidence-based research.
