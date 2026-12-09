# Batch 30 — linked screenplay drafting

The existing reviewed draft lifecycle now accepts one to four consecutive five-second shots. The default single-shot schema and plan digest are retained for previously reviewed records. Linked drafts bind the shot count and schema hash in the generation approval. Exactly one shared character must appear in every shot; consecutive numbering, five-second durations, at most one dialogue line per shot, and distinct normalized visual descriptions are enforced. The prompt asks for consistent wardrobe and story progression. These are structural checks, not automated proof of story quality, visual identity or acting. This remains one local model response, not full-length movie screenplay generation.

In the existing local PWA AI Drafts view select the number of linked shots before reviewing generation. Use the existing explicit approval and atomic import steps. Or:
    python -m studio.draft_workflow --root workspace plan qwen2.5:1.5b "A gardener finds a seed, plants it, and sees a sprout" --shots 3 > draft-plan.json
    python -m studio.draft_workflow --root workspace generate draft-plan.json PLAN_SHA
    python -m studio.draft_workflow --root workspace review PLAN_SHA REVIEWER > review.json
    python -m studio.draft_workflow --root workspace import review.json REVIEW_SHA

No automatic media generation or movie release. Hindi selection remains available but Hindi creative quality has not been established. Local small models can fail the strict schema; failed requests are recorded, not silently retried or repaired. Regression adds nine tests for scope, cast, distinct actions, tool rejection, atomic import and HTTP validation. Browser smoke uses a three-shot fixture with mocked model; separate actual Ollama smoke attempts a three-shot synthetic preview and restore. Check outcomes before claiming success.

## Prior actual OCR evidence

Batch 29 corrected OCR workflow 48230090731 succeeded on one original printed Hindi line: expected and actual "नमस्ते आज मौसम साफ है", word error rate 0, reported confidence 0.9821978807449341, inference and integration elapsed 2.925 seconds. Artifact 16250300333 includes synthetic source, report and labeled transcript. This is one sample, not general document or handwriting accuracy, document authenticity verification or commercial clearance.

GPU generation, natural voice quality/rights, representative Hindi ASR, physical Android and private hosting remain open.
