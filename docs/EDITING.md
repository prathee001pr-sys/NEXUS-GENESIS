# Local editing workflow

Existing workspace media assets are immutable inputs for this workflow. No arbitrary filter expressions, shell commands, remote service fallback or original-document rewriting.

## Image and video variants
- Image options JSON: crop (null or [left,top,right,bottom] after EXIF orientation), rotate (0/90/180/270), width/height (16–4096), brightness/contrast/sharpness (0.25–3), grayscale (boolean). Resize contains the image with black padding.
- Video options JSON: start_ms, end_ms (duration 200 ms to 120 s, divisible by 40 ms), aspect (vertical/landscape/square), fit (contain/cover), look (neutral/warm/mono/soft), audio (discard). Outputs H.264 25 fps; source audio intentionally omitted. Movie narration/music tracks remain independent.

Run `python -m studio.editing --root workspace plan ASSET image options.json` (or video). Inspect the plan then `execute ASSET image options.json PLAN_SHA`. Inspect the pending asset, then `approve ID OUTPUT_SHA REVIEWER`. `bind ID PROJECT SHOT` inserts an accepted variant into an empty visual slot; it never replaces an existing binding. `status ID` returns persistent state. Exact duplicate or interrupted operations require review instead of blind retry. Existing documentary and movie release gates still apply.

## OCR
`ocr SOURCE_ASSET /local/detection /local/recognition` uses the existing PaddleOCR interface. Review all lines against the original, especially confidence below 0.85. Save a JSON array of faithfully transcribed strings with one entry per detected line. Run `ocr-digest ID REVIEWER corrections.json`, then `ocr-approve ID REVIEWER corrections.json SHA` and `ocr-export ID transcript.txt`. The separate labeled transcript is not the original document or certified evidence; no original layout is reproduced. Keep personal data and private workspace files out of public Git. OCR model installation and real accuracy are not certified by the fixture tests.

All image/video effects here are deterministic Pillow/FFmpeg operations, not AI synthesis. Long editing sessions, multi-track GUI, complex transitions and AI retouching need additional work. Local workspace and installed binaries must be trusted.
