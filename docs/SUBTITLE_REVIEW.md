# Batch 26 — local subtitle review

Use this optional independent workflow when speech recognition is imperfect. It does not replace the screenplay-derived movie subtitles, mutate the original audio, or approve movie release. The original Whisper output remains in the workspace database with an exact SHA-256 receipt.

## Workflow
Import a trusted audio file into the workspace via the existing media CLI. The audio must be at most ten minutes. Materialize the reviewed Whisper model files separately, create the manifest with studio.runtime (see RUNTIME.md), and save it outside the model directory.

    python -m studio.subtitle_review --root workspace plan AUDIO_ASSET MODEL_DIR manifest.json MODEL_SHA medium.pt --language hi > subtitle-plan.json
    python -m studio.subtitle_review --root workspace transcribe MODEL_DIR manifest.json subtitle-plan.json PLAN_SHA
    python -m studio.subtitle_review --root workspace status PLAN_SHA

The first command binds source audio, duration, language and model inventory. Review its digest. The second uses the existing local CPU Whisper adapter and preserves raw SRT bytes. Invalid or overlapping cue timing, unsupported markup, missing text and out-of-bounds cues fail closed. A 100 ms end-of-audio tolerance accommodates rounding. A failed or interrupted request remains recorded; inspect it instead of repeating the same request blindly.

Listen to the complete audio and inspect the draft. Create corrections.json as a JSON array containing one plain text string per cue, in order. Do not change cue timings in this workflow. If timing is wrong, do not approve; a different alignment workflow is required.

    python -m studio.subtitle_review --root workspace review PLAN_SHA REVIEWER corrections.json > review.json
    python -m studio.subtitle_review --root workspace approve review.json REVIEW_SHA
    python -m studio.subtitle_review --root workspace export PLAN_SHA corrected.srt

Export requires a new destination, approved review, unchanged audio and intact evidence. The exported SRT is separate from the movie package. Review approval is an operator attestation, not a measured ASR improvement or proof of a correct human transcript. No model weights or private recordings are uploaded by this module.

## CPU research
The separate Piper/Whisper workflow compares official base, small and medium checkpoint hashes on the same synthetic Hindi research voice audio generated in that run. The fixture-only review may substitute the known reference text for a single cue; it is not a human evaluation and does not improve the raw model WER. Compare raw metrics, not corrected SRT text. Piper dataset non-commercial terms remain; no model promotion or commercial clearance. Representative recordings with permission, professional listening and actual target-device/GPU testing remain necessary.
