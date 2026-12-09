# Batches 32–34 — reviewed story chapters and better grounded agent advice

## Batch 32: story bible and chapter memory
A story bible fixes title, language, premise and one or two reviewed character profiles. Each chapter requests 1–6 consecutive five-second shots. The next approved plan includes the previously accepted chapter ID, operator continuity notes and its final two shots. A model response cannot change the cast profiles, language or requested duration. A changed model, stale accepted chapter chain or bad response fails closed. Failed requests remain recorded. This is persistent context, not model training or automatic proof of narrative consistency.

The chapter count is bounded to 20, hence an absolute design ceiling of 120 five-second shots (10 minutes), subject to the 14,000-character approved-context bound. The ceiling is not a tested neural generation duration. Only approved chapters enter memory. Long contexts may be rejected earlier; no silent truncation of the continuity notes.

Use a trusted local Ollama server and installed model. Prepare characters.json as an array of one or two objects with id, name, appearance and voice. Commands:

    python -m studio.story_compile --root workspace book-plan "The garden" English characters.json "Maya plants a seed" > bible.json
    python -m studio.story_compile --root workspace create bible.json BIBLE_SHA
    python -m studio.story_compile --root workspace chapter-plan BIBLE_SHA qwen2.5:1.5b "Maya finds and plants a seed" --shots 2 > chapter.json
    python -m studio.story_compile --root workspace generate chapter.json CHAPTER_SHA
    python -m studio.story_compile --root workspace chapter CHAPTER_SHA
    python -m studio.story_compile --root workspace review CHAPTER_SHA REVIEWER "Actual reviewed continuity facts" > review.json
    python -m studio.story_compile --root workspace accept review.json REVIEW_SHA

Repeat chapter planning for the next beat only after reviewing the previous result. Competing drafts may exist but only one can extend a given accepted chapter head. The model must return the exact reviewed cast; small models can fail this constraint. No automatic retry or media generation.

## Batch 33: compiled story project
    python -m studio.story_compile --root workspace history BIBLE_SHA
    python -m studio.story_compile --root workspace compile BIBLE_SHA REVIEWER > compiled.json
    python -m studio.story_compile --root workspace import compiled.json COMPILE_SHA
    python -m studio.story_compile --root workspace status COMPILE_SHA

Compile joins accepted chapters with consecutive shot numbers and preserves chapter and review digests. Import creates a separate project atomically and rejects stale or duplicate compilation. Further chapters do not overwrite earlier imported projects. Use existing production and independent review steps for media, rendering and release. This workflow is CLI-only; it does not add new PWA chapter controls.

## Batch 34: grounded Director and Research advice
New advice plans use revision 2 with bounded story context (up to the first 12 shots, explicit truncation indicator), role-specific prompts and advisory-only tasks for Director story progression and Research media rights/fiction scope. The existing deterministic production handoff, risk gates and independent final approval are unchanged. Previously approved revision-1 plans remain executable under their original context contract. The new context is not a fact-check, copyright clearance, automatic execution or verified creative quality gain.

## Verification
Batch 31 final CI 48234536425 passed on all three Python versions (285-test threshold); actual two-character inference 48234408802 passed a three-shot draft with synthetic movie and restored provenance. The new cumulative target is 296 tests: eight chapter/compile tests and three agent tests. Actual sequential chapter smoke 48235269025 requests two chapters, two shots each, reviewed continuity notes, compilation and a synthetic 20-second preview. Check completed job outcomes before claiming new inference success. Synthetic fixture approvals are not human assessments. No GPU footage or 10-minute AI story verification. Physical Android, private hosting, commercial natural Hindi voice, representative ASR and GPU cinematic/music remain open.
