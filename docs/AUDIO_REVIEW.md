# Batch 21 audio review

Use the existing local voice and soundtrack workflows. Piper 1.3.0 reads the adjacent model.onnx.json config despite parsing --config, so synthesis now requires the reviewed adjacent config and rechecks model and config hashes after execution. The profile still validates explicitly named files; synthesis rejects nonadjacent config. Piper output headroom is set to 0.9.

Research workflow uses https://huggingface.co/rhasspy/piper-voices/tree/v1.0.0/hi/hi_IN/pratham/medium . The model card specifies non-commercial share-alike dataset terms; do not treat this checkpoint as commercial-cleared. Install Piper separately (GPLv3 runtime, review obligations). Actual inference evidence is separate from regression. The workflow tests a single original Hindi phrase and actual Whisper base recognition; no human speech accuracy or voice acting claim.

## Audio measurements and mastering
    python -m studio.audio_review measure input.wav
    python -m studio.audio_review master input.wav mastered.wav

Metrics are decoded 48kHz stereo sample count, duration, sample peak dBFS, RMS dBFS, full-scale sample count and active fraction. No true-peak or integrated LUFS measurement. Single-pass FFmpeg loudnorm processing targets -16 LUFS with -1.5 dBTP setting but achieved integrated loudness is not certified. Output never overwrites original and silence, clipping and inconsistent duration are rejected.

## Reviewed songs
After receiving a pending ACE-Step song, inspect the complete recording and prepare JSON with lyrics, pronunciation, music, originality and rights, each "pass" only if actually reviewed. Instrumental lyrics/pronunciation checks mean confirming intentional absence of vocals. Use:
    python -m studio.audio_review --root workspace song-review JOB REVIEWER checks.json "Actual observations" > review.json
    python -m studio.audio_review --root workspace song-approve review.json REVIEW_SHA

Technical review checks duration within max(1 second, 10%), active signal and no full-scale samples. Human checks are attestations, not automatic copyright, musical quality or pronunciation analysis. The optional stricter review records evidence before calling existing acceptance. Legacy acceptance is still available. Do not claim a mandatory global gate or atomic combined transaction. Actual ACE-Step generation and neural audio quality require separate model runtime tests.
