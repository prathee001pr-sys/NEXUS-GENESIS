# Operational local PWA (Batch 23)

Start the existing local server:
    python -m studio.dashboard --root workspace --port 8765
Open http://127.0.0.1:8765 on the same device, and enter the private terminal access code. See DASHBOARD.md and QUICKSTART.md for environment setup. Do not publicly expose this HTTP server. Actual Android installation or remote GPU access needs target-device testing and separately secured connectivity.

## Owner workflow
1. Import structured screenplay JSON (or use the existing CLI to prepare it). Open the project.
2. Select a shot, media role and trusted local file. Upload limit 32 MiB per file; supported extensions are listed in dashboard_ops.py. The server checks actual media streams and only inserts an empty slot. It never overwrites existing media. Large files and replacement/review workflows remain available via local CLI. Imported raw media are explicitly operator supplied, not certified neural outputs.
3. Select motion/mixed policy and aspect. Register the exact production plan. Inspect blockers; the render button appears only for an awaiting-approval run. Explicitly confirm the run digest to start preview rendering.
4. Refresh to view the worker and persistent agent run state. The local process allows one render or LLM advice job at a time, rejects other writes while it runs, and does not auto-retry interrupted work. Keep the process alive and stop other CLI writers. If interrupted, inspect agent status and recover an existing complete preview through the CLI; no blind rerender.
5. Play the verified preview and download MP4/SRT. Requests are authenticated, checked against the stored preview and current project, and support a single byte range for video seeking. Watch the complete movie, inspect the technical report, enter reviewer name and explicitly approve final package. Owner confirmation is not an independent creative-quality certificate.
6. Record story, visual, audio and continuity feedback plus a lesson only on a released package; review exact feedback before saving.
7. For AI advice select an already installed local Ollama tag and optionally select up to five feedback records. Inspect the complete advice plan, explicitly approve its digest and refresh until complete. Read five role notes and chosen task IDs. No model tools, autonomous rendering or safety override.

## Evidence and limitations
HTTP integration tests exercise actual synthetic media and FFmpeg production, range requests, final approval, feedback and mocked local advice. Separate Chromium mobile-emulation smoke tests the visible interface. Neither proves Android PWA installation on a real phone or secure remote deployment. Existing local server is a trusted-machine single-owner tool, not a public upload service or distributed job manager. The service worker only caches the static shell. Media streaming verifies the package on each request, which can be expensive for long films. Existing session cookie is local HTTP only. GPU image/video/song generation and model installation remain local CLI tasks; full editing controls and real model output quality are pending.
