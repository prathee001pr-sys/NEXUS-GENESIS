# Batches 61–65 engine acceptance
- 61: actual BF16 matrix calculation within existing CUDA probe, separate from runtime presence.
- 62: explicit engine acceptance audit, not neural-generation certification.
- 63: reviewed full Piper inventory, language configuration and output sample; strict opt-in song review binding to existing cue mixer. Song review/state update is atomic. Real GPU/Piper/ACE-Step execution still needs target hardware and licensed models.
- 64: matched advisory evidence grouped by exact reported model identity, no cross-model pooling or automatic promotion.
- 65: authenticated read-only engine audit in PWA, CLI via python -m studio.engine_acceptance --help.
Baseline 342 passed; new regression target 350. Fixture tests use generated tones, not neural voice/song. No paid provisioning, main merge or TITAN trading changes. Stop other workspace writers before CLI operation.
