# Reviewed cinematic workflow

Use the existing structured screenplay and character reference review. All generation is local, explicit and uses the previously added upstream adapters. No new paid services. Commands below assume a trusted installed runtime and separately licensed model weights.

1. Approve a front reference for each visible character using the creative_attach candidate/accept flow. Direct manual attachment does not satisfy this review.
2. `python -m studio.cinematic --root workspace plan PROJECT SHOT` returns the current screenplay, previous-shot context, camera, lighting, emotion, cast reference SHA-256 values and a plan digest.
3. After reviewing the plan: `python -m studio.cinematic --root workspace keyframe PROJECT SHOT /local/flux-model PLAN_SHA --seed 7`.
4. Inspect the resulting keyframe asset in the workspace. `python -m studio.cinematic --root workspace accept TAKE OUTPUT_SHA` approves that specific take, without binding it as final visual media.
5. `python -m studio.cinematic --root workspace motion KEYFRAME_TAKE PLAN_SHA /local/Wan2.2 /local/wan-weights --seed 8 --look warm`. Optionally pass `--muse /local/MuseTalk` only for a shot with exactly one visible speaker and previously bound narration. Longer or multi-speaker dialogue requires separate shots.
6. Inspect the motion asset and OpenCV diagnostics; accept it by its output digest. The visual slot is inserted, never overwritten. Use the existing assembly pipeline with the separate narration/music tracks.
7. `python -m studio.cinematic --root workspace status TAKE` shows persisted state. Interrupted or failed runs require review; the exact request cannot be blindly retried. A different seed is an explicit new take.

Four fixed looks: neutral, warm, dream, noir. Standalone grade command deliberately produces video-only output; existing assembly mixes audio separately. These are real FFmpeg color effects, not generated fantasy CGI. No arbitrary filter or shell command input.

Tests exercise genuine FFmpeg/OpenCV with synthetic media and mock FLUX/Wan/MuseTalk calls. They do not establish the performance of model inference. Reference and model-index digests are not full model weight or license verification. Previous-shot context is textual, not a biometric identity or motion continuity guarantee. Actual identity, emotion, lip-sync, camera execution, and cinematic quality require human and GPU-based evaluation. No production-ready claim.

Source collection and existing adapter work from Batches 01–07 remain intact. OpenMontage runtime is not invoked.
