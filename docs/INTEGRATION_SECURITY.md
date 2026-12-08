# Integration and security checkpoint

## Verified predecessor
Batch 16 regression workflow 48007559711: all three Python jobs and basic secret check passed.
Whisper CPU workflow 48007488634: official multilingual tiny model checksum verified, actual inference ran. English expected "The blue sky is clear today. This is a local speech recognition test." Actual: "The blue sky is clear to me, this is a local speech recognition test." Hindi expected "नमस्ते। आज मौसम साफ है। यह आवाज पहचानने की परीक्षा है।" Actual was inaccurate Latin-script text. Hindi readiness is blocked.

## Batch 17 changes
- Legacy operator-supplied and direct downloaded ComfyUI output acceptance no longer silently replace an occupied visual slot. Existing explicit manual bind remains a separate operation.
- Restrict network protocols in affected local media probing and rendering paths; reject symlinked media directory and invalid nonfinite output duration. FFmpeg is not a sandbox: trusted inputs and current security patches are still required; local indirect references and adversarial concurrency are not comprehensively controlled.
- Verify plan and bound asset hashes before final assembly publication, including uncached assembly. This detects changes in ordinary local workflows; it is not a distributed lock or atomic snapshot guarantee against a malicious writer.
- Add Unicode-aware word error rate, Devanagari letter fraction, and sample-only quality flag to actual Whisper smoke reports. Tiny/base comparison uses identical original synthetic Hindi phrase and official checkpoint hashes. Never automatically promote a model based on a single sample.
- Full-chain integration test uses actual eSpeak Hindi, FFmpeg soundtrack and export, OpenCV technical review, explicit operator release and persistent EVOLVE feedback; visual media are synthetic stills. Not evidence of AI-generated cinematic footage.

## Release blockers
CI success is required but not sufficient. Measure representative human Hindi speech and voice quality, run real local neural image/video/music/lip-sync engines on compatible hardware, verify all model licenses, measure performance and disk/memory budgets, test actual Android access, and review deployment security. Keep loopback dashboard private. No public hosting, model weights, private workspace, or credentials in source. No main merge without owner approval.
