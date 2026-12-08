# Batch 27 — local Hindi OCR

This is read-only text extraction, not document editing or authenticity verification. It uses the existing reviewed transcript and labeled plain-text export. The original image is unchanged. Use only trusted local media and reviewed model files.

## Exact model selection

- Detection: PaddlePaddle/PP-OCRv5_mobile_det revision 0d63e78e2b680928f6b1747d76a08db6e645efb7. Published weight SHA-256 afa1820cb16c1fd0dad589d0f8b389139061c1ef6d68019685fd07be997dda5b.
- Recognition: PaddlePaddle/devanagari_PP-OCRv5_mobile_rec revision 99dcce6d196bd4aaf268c7a5c72c3cc9f3ea4932. Published weight SHA-256 719be7d20bfe9530e2deae324c999e9911087496bce5e70846767c448d023a01.
- Both model cards list Apache-2.0. This is a model-card observation, not legal clearance for every dataset or use.
- CPU workflow pins paddlepaddle 3.2.2 and paddleocr 3.3.2. Install separately from the core runtime. Actual compatibility is established only by completed smoke results.

Materialize each directory with inference.json, inference.yml and inference.pdiparams. Check published weight checksums and review configuration files. Use studio.runtime manifest with engine paddleocr for each directory and the appropriate official Hugging Face model source URL. Save manifests outside the model directories.

    python -m studio.ocr_runtime --root workspace plan IMAGE_ASSET DET_DIR REC_DIR det-manifest.json rec-manifest.json > ocr-plan.json
    python -m studio.ocr_runtime --root workspace execute ocr-plan.json PLAN_SHA DET_DIR REC_DIR det-manifest.json rec-manifest.json

The approved request binds the image digest, complete local model inventories, selected model names and installed runtime versions. CPU inference uses explicit model directories and two threads. The wrapper rechecks the reviewed identity before and after inference and preserves it with the transcript. It does not automatically download models, change the original document, or independently establish factual correctness. The optional wrapper is not a global policy on legacy paths. A trusted, isolated local environment is still required.

Use the existing studio.editing ocr-digest, ocr-approve and ocr-export commands to review extracted lines and export a separate labeled text transcript. Model confidence is not guaranteed correctness.

The separate CI workflow uses one original synthetic printed Hindi line, no personal data, and fixture-only review. Inspect actual output and error metrics. This is not a benchmark of handwriting, damaged documents or arbitrary layouts. Do not claim successful inference until the workflow finishes successfully.

Whisper medium comparison from Batch 26 was cancelled and provides no new quality result. No automatic resubmission of that cancelled workload in this batch. GPU cinematic generation, commercial natural Hindi voice and physical Android/private hosting remain separate open gates.
