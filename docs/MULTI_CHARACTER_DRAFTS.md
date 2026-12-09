# Multi-character linked drafts

The existing local reviewed draft workflow supports one to six consecutive five-second shots, with either one or two distinct character profiles. Choose shot and character count in the local PWA AI Drafts view, or run:

    python -m studio.draft_workflow --root workspace plan qwen2.5:1.5b "Two gardeners find a seed, plant it and celebrate a sprout" --shots 3 --characters 2 > draft-plan.json
    python -m studio.draft_workflow --root workspace generate draft-plan.json PLAN_SHA
    python -m studio.draft_workflow --root workspace review PLAN_SHA REVIEWER > review.json
    python -m studio.draft_workflow --root workspace import review.json REVIEW_SHA

Use an already installed, reviewed local model. The exact shot and character scope is included in the approved plan and schema. Both defined characters must appear somewhere in the story; shots may contain either or both. IDs and names are distinct; dialogue in two-character drafts must be assigned to a present character. Existing sequence, duration and distinct visual action checks remain. Appearance and wardrobe consistency are prompt instructions, not measured visual identity. Inspect the full story before import. A failed generation stays recorded for inspection, not automatic retry. The project uses existing media and approval workflows; lip-sync for multiple simultaneous speakers is not established.

The actual Batch 30 three-shot inference passed with restored synthetic preview evidence (48232055186). Batch 31 regression and browser fixtures test the expanded contract. A separate actual CPU inference smoke requests three shots and two characters, not the full six-shot limit. Inspect job outcomes before reporting success. No GPU-based footage or voice quality guarantee. Private deployment and physical Android verification remain pending.
