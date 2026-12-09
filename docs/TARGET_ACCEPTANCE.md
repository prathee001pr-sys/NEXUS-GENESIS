# Batches 71–75 target engine acceptance
The prior local release passed 358 tests and mobile browser CI. New target 363.
- 71: target host discovery with actual CUDA BF16 probe, distinct from neural readiness.
- 72: digest-reviewed FLUX and Wan sample execution, exact upstream source and weights, input and output digest and real media checks.
- 73: MuseTalk sample input duration and model binding, actual output audio/timing gates; no automatic lip-sync quality claim.
- 74: dedicated real CPU Piper research voice CI uses previously reviewed pinned model/config and existing manifest-bound synthesis. Only JSON evidence published, not the voice weights/audio. Commercial rights not cleared.
- 75: standalone reproducible acceptance steps; no changes to EVOLVE model weights. Existing advisory evaluation remains human-reviewed.

Run locally in each compatible environment:
    python -m studio.target_acceptance inspect .
    python -m studio.runtime manifest /path/to/flux flux https://official-source.example/model "Reviewed exact license"
    python -m studio.target_acceptance plan flux /path/to/flux manifest.json > plan.json
    python -m studio.target_acceptance execute flux /path/to/flux manifest.json plan.json PLAN_SHA smoke.png
For Wan: use exact pinned checkout from docs/upstreams.json and reviewed wan checkpoint manifest; append --checkout PATH --image smoke.png to plan and execute. For MuseTalk: use its exact checkout and manifest of checkout/models; append --checkout PATH --video reviewed.mp4 --audio matched.wav. Run each stage under its compatible Python environment; do not install incompatible runtimes together. Save JSON receipts outside the model directories. Inspect actual outputs. No paid runner or GPU provisioning, no actual GPU proof from CPU fixture tests. Existing ACE-Step local task workflow remains available but real song generation unverified. No main merge or TITAN changes.
