# Final deployment acceptance

Use a trusted Linux x86-64 machine with Python 3.11 and the reviewed feature-branch source. Follow QUICKSTART.md, install requirements-core.txt, run pip check and python -m unittest discover -s tests -v. Then run:

    python -m scripts.demo_release --output release_demo
    python -m scripts.assembly_benchmark --output benchmark_run
    python -m studio.dashboard --root release_demo/workspace --port 8765

The output directories must not exist. The benchmark uses 60 ten-second shots alternating two original synthetic cards, with silent audio and repeated-input caching. Inspect benchmark.json for actual duration, drift, frame count, cache hits, time, size and restored package verification. It does not benchmark model generation or unique shots. Use OPERATIONAL_PWA.md for the owner workflow. Stop all other writers when the dashboard is active, and stop the dashboard before backup. On POSIX the CLI dashboard now holds an exclusive workspace process lock (including active worker shutdown). This prevents two cooperating dashboard processes sharing a workspace; it does not lock independent CLI tools. Do not remove the lock file while the dashboard is running.

## Browser acceptance
Actual mobile-emulated Google Chrome 158.0.8127.107 workflow 48074956166 passed login, import, uploads, rendering, advancing H.264/AAC playback, release, download and logout. The previously bundled Chromium lacked compatible media decoding; the production PWA now shows a download-and-review fallback on playback error. CSP remains unchanged. Browser emulation is not physical Android installation.

## Android acceptance (not performed by hosted CI)
Use a compatible local runtime, or a trusted workstation with USB debugging temporarily enabled and adb reverse tcp:8765 tcp:8765. On the phone open http://127.0.0.1:8765 in Chrome, enter the private terminal access code, verify login and project, install/add to home screen if supported, launch standalone, upload a trusted small image, render an approved synthetic preview, play and download it, sign out and verify that private data is unavailable. Disconnect the development tunnel and disable USB debugging when finished. This is a local development method, not production remote hosting. No public tunnel or LAN binding; separately reviewed secure remote deployment is required for an always-on GPU server.

## Neural release gates
Run studio.runtime preflight on actual GPU hardware, install reviewed and license-compatible model weights separately, use the exact model manifests and adapter smoke tests. Test real FLUX references, Wan motion and MuseTalk synchronization, ACE-Step original music, appropriate natural Hindi voice and representative human Hindi recognition. Human reviewers must inspect identity, continuity, acting, pronunciation, music and rights. Record timing, VRAM, failure cases and cost. Do not reuse non-commercial voice research checkpoint for commercial work without clearance. Do not substitute synthetic benchmark metrics for actual inference evidence.

No source archive includes installed runtimes or model weights. No public hosting or private data upload. Main remains unchanged unless owner explicitly approves a merge.
