# NEXUS GENESIS Batch 25 — practical local deployment hardening

Parent 75d66e09e64e070444c01496048c07ae11e406a9. Batch 24 final regression 48074283575 passed all three Python versions and basic secret check (244 tests). The 600-second synthetic assembly benchmark was verified in 48073768628.

Batch 25 resolves mobile browser smoke codec incompatibility by using real Google Chrome with H.264/AAC support, checking actual advancing video playback, and providing inline mobile playback and explicit download-and-review fallback for unsupported browsers. CSP unchanged. Actual mobile-emulated Chrome 158.0.8127.107 workflow 48074956166 passed login/import/upload/render/playback/release/download/logout. Physical Android not tested.

Actual CPU Hindi ASR research 48075385059 compared official checksum-verified Whisper base and small on identical Piper-generated synthetic Hindi speech. Base WER 109.09%, Devanagari failed; small WER 45.45%, Devanagari passed but 25% WER gate failed. Small inference 10.406 seconds. No automatic promotion, general human speech accuracy or commercial voice clearance. Evidence artifact 16173139650. Piper dataset non-commercial restriction remains.

Added POSIX dashboard process lock held until server and active worker shut down, with invalid lock path rejection and actual CLI startup and competing-process tests. Independent CLI writers remain outside lock; stop them manually. Cumulative CI target 248; verify exact run 48075869803 and latest commit independently.

GPU and model weights unavailable in development container; no physical Android, remote host, paid provisioning, real cinematic/song generation, or comprehensive production security certification. Keep private workspace data local. No main merge or changes to Trading TITAN. Source ZIP contains code, not installed engines or weights.
