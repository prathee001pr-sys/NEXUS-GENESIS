# Reviewed movie production

The existing screenplay, character/keyframe/motion review, voice and music attachment interfaces prepare project assets. This module sequences and assembles those assets; it does not autonomously invoke all generators.

- `python -m studio.movie --root workspace plan PROJECT` provides a frame-accurate timeline and review digest. Default motion policy requires video for every shot. Explicit `--visual-policy mixed` allows stills.
- `python -m studio.movie --root workspace export PROJECT /existing-parent/new-package PLAN_SHA --aspect vertical` builds a preview with movie.mp4, subtitles.srt, receipt.json, and documentary credits if applicable. Use matching visual policy.
- Review the actual film and subtitles. `python -m studio.movie --root workspace approve /existing-parent/new-package PREVIEW_SHA REVIEWER`.
- `python -m studio.movie --root workspace verify /existing-parent/new-package` verifies the current production inputs and approved files.

The workspace render_cache_v1 stores verified H.264/AAC shot segments and input receipts keyed by media SHA, frame count, output size, FFmpeg version and cache schema. Re-running export after interruption can reuse completed segments. A corrupt cache entry fails closed; inspect and quarantine it manually before retry. A partial final package without a receipt cannot be approved; choose a new output directory after inspection. The cache has no eviction policy yet and requires available disk space. Local filesystem and installed binaries must be trusted.

Existing narration/music mixing is reused; source video audio is intentionally ignored. Subtitles are sidecar SRT, not burned in. No new sound effects generator. Existing assembly duration tolerances apply. Tests use actual FFmpeg processing with synthetic media, not real cinematic model inference. Human review is not independent quality certification. Long-film performance and GPU pipeline remain to be validated.
