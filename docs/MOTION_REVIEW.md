# Batch 20 reviewed motion workflow

This optional stricter wrapper reuses studio.cinematic, Wan2.2 and MuseTalk. It is not a new video model or autonomous director.

## Hardware and setup
Pinned Wan source: https://github.com/Wan-Video/Wan2.2/tree/1ea34ff48f87168174e12956e200b1d908b1c5ff . Its TI2V-5B README documents the offloaded generation command with --convert_model_dtype and --t5_cpu and at least 24 GB VRAM. This is an upstream requirement, not our measured minimum or a guarantee for every system. The wrapper needs actual CUDA BF16 tensor computation. Install separately reviewed model runtimes and weights, review licenses, use the exact pinned Git checkouts with their original origin URLs, and do not modify tracked files. The Git check does not cover all untracked code or installed packages; isolation and trust remain necessary.

Use RUNTIME.md to inventory the materialized Wan checkpoint directory (engine wan) and, optionally, the MuseTalk checkout models directory (engine musetalk). Save manifests outside the directories being inventoried. Rehashing large weights takes time; keep them stable. The manifest is a local reviewed inventory, not an independent license/provenance certificate.

## Workflow
1. Prepare approved character references and accepted cinematic keyframe per CINEMATIC.md and AI_RUNTIME.md. The wrapper verifies keyframe bytes and shot plan, but does not retroactively certify the keyframe generation model.
2. Prepare single-speaker shot narration with the exact planned duration if lip-sync is desired.
3. Run:
       python -m studio.motion_review --root workspace plan KEYFRAME WAN_CHECKOUT WAN_WEIGHTS wan-manifest.json --seed 7 --look neutral > motion-plan.json
   For lip-sync add --muse MUSE_CHECKOUT --muse-manifest muse-manifest.json. Review the returned digest.
4. Generate:
       python -m studio.motion_review --root workspace generate motion-plan.json PLAN_SHA WAN_CHECKOUT WAN_WEIGHTS wan-manifest.json
   Supply the same optional MuseTalk arguments. No automatic download or fallback. The strict take has model/source identity bound to its request. A changed model, shot, reference or narration blocks acceptance. Interrupted or failed requests need review, not blind retries.
5. The actual FFmpeg fit trims excess decoded frames to the planned 25 fps timeline; rejects short outputs instead of extending them. This is normal FPS conversion, not motion interpolation. Source audio is discarded; the approved narration/music are mixed separately by assembly.
6. Create a contact sheet:
       python -m studio.motion_review --root workspace sheet TAKE contact.png
   Inspect eight sparse video samples against the approved keyframe. Play the complete video and narration to judge acting, identity, continuity, camera, timing and lip-sync; the sheet cannot verify these automatically.
7. Prepare checks.json containing identity, continuity, acting, camera, timing and lip_sync, each "pass"; lip_sync must be "not_applicable" when not requested. If any check fails, do not accept the take. Then:
       python -m studio.motion_review --root workspace review TAKE REVIEWER checks.json "Actual operator observations" > review.json
       python -m studio.motion_review --root workspace accept TAKE review.json REVIEW_SHA
   These are human assessments, not automatic metrics. The existing cinematic accept cannot accept a verified motion take without this record. Other legacy workflows remain available and are not retroactively guarded.

## Evidence boundary
Regression uses actual FFmpeg/OpenCV processing on synthetic fixtures and mocked model inference; no GPU video output is claimed. Actual Wan/MuseTalk execution, motion quality, GPU performance, Hindi microdrama and real actor continuity still require hardware and reviewed weights. The existing local production path remains usable without neural video.
