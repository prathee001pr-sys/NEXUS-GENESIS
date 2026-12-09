# Batch 07 — Offline voice production

The default basic voice engine uses installed eSpeak/eSpeak NG, including Hindi. Explicit per-speaker profiles select voice variants and neutral/calm/urgent/somber rate/pitch presets. These presets are not validated emotional acting. A separate optional Piper CLI accepts only explicit local ONNX/config paths and matching SHA-256 digests, with speaker and speaking-rate controls. Piper and every voice model have separate license requirements; no model is included, no automatic download or paid API fallback. Use trusted local executables and run only with trusted media and models. The runtime itself is not an OS sandbox. Piper's documented CLI interface: https://github.com/OHF-Voice/piper1-gpl/blob/main/src/piper/__main__.py

The dialogue plan includes the screenplay digest, shot duration, line text/timing and explicit speaker assignments. Review its SHA-256 before generation. The 48 kHz mono WAV preserves each shot duration and scheduled line starts. Speech that cannot fit after a maximum 1.25x tempo adjustment is rejected rather than silently chopped. Unused time is silent. A zero/silent output is rejected. The generated narration is stored in the existing project asset database with a durable receipt and cannot silently overwrite an occupied narration slot. If another process mutates the plan during generation, attachment is rejected. The unified controller also supports the voice operation with its own reviewed operation digest.

Example voice assignment JSON (speaker IDs must exactly match the shot):

```json
{"arjun":{"engine":"espeak","voice":"hi","direction":"calm"}}
```

Commands:

```sh
python -m studio.voice --root workspace digest PROJECT_ID 1 voices.json
python -m studio.voice --root workspace render PROJECT_ID 1 voices.json --sha256 REVIEWED_DIGEST
```

Actual eSpeak Hindi audio production and FFmpeg PCM timing are exercised in regression. Piper profile checks use synthetic fixture files; real neural voice inference, expressive Hindi acting, pronunciation quality and MuseTalk GPU lip-sync remain unverified. The code does not clone voices or claim identity similarity. Model/license review and independent perceptual evaluation remain required.
