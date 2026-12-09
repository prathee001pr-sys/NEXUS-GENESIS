# Batch 03 upstream integration decisions

Remote source pins and download URLs: `upstreams.json`, `UPSTREAM_DOWNLOAD_LINKS.md`.

- ComfyUI: local HTTP workflow runtime; official routes documentation https://docs.comfy.org/development/comfyui-server/comms_routes and implementation https://github.com/Comfy-Org/ComfyUI/blob/d26f67f3b9b4dc05fab19ad385b17d2c2886303c/server.py . GPL-3.0 source; no upstream source vendored. Custom nodes and model weights need separate review. Separate runtime is an architectural decision, not legal clearance.
- FLUX.2 Klein 4B: candidate for character references, image generation and editing. Upstream https://github.com/black-forest-labs/flux2 . The upstream distinguishes Apache-2.0 4B from noncommercial 9B variants. Confirm exact weight license and complete dependency obligations. Not installed.
- Wan 2.2: candidate cinematic video inference. Upstream https://github.com/Wan-Video/Wan2.2 . TI2V-5B supports 720p/24fps per README. Exact model and hardware acceptance outstanding.
- Ollama: local JSON-mode chat; https://docs.ollama.com/capabilities/structured-outputs . Studio validates responses with existing screenplay parser. Actual model not installed.
- FFmpeg and OpenCV: reuse actual installed executables/library; verified real media processing. Installed versions are not asserted to match remote source pins. Do not redistribute their binaries without license review.
- ACE-Step, MuseTalk, Whisper, HyperFrames, PaddleOCR: pinned candidates, not integrated or tested as engines in Batch 03.
- OpenMontage: workflow reference only; AGPL obligations require review. Do not merge blindly.

No automatic paid API fallback; local custom-node behavior cannot be guaranteed solely by endpoint checks. Source collection does not equal model collection, and pinning does not mean full source audit or compatibility.
