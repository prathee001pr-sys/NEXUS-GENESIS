# Batch 28 — reviewed local AI draft to project

This optional CLI joins the existing Ollama screenplay adapter to the project database. It preserves the model identity, approved generation plan, generated screenplay receipt, exact import review and linked project. No model pull, external fallback, tool execution, automatic project import, or release.

Use a trusted local Ollama server with the model already installed (see AI_RUNTIME.md).

    python -m studio.draft_workflow --root workspace plan qwen2.5:1.5b "One original five-second garden scene" > draft-plan.json
    python -m studio.draft_workflow --root workspace generate draft-plan.json PLAN_SHA
    python -m studio.draft_workflow --root workspace status PLAN_SHA

Inspect the complete draft and model receipt. The current adapter handles one five-second shot and one character. The generated content remains pending and is not an editable project yet.

    python -m studio.draft_workflow --root workspace review PLAN_SHA REVIEWER > review.json
    python -m studio.draft_workflow --root workspace import review.json REVIEW_SHA

Import is atomic with the provenance record, always creates a new drama project, and rejects re-import of the same request. Inspect the imported project in the existing dashboard or CLI. Attach appropriate reviewed media, register the production plan, approve the preview and independently review release using existing tools. A failed or interrupted generation is recorded; inspect status, do not automatically resubmit. The recent command lists up to 30 draft requests. Private prompts and outputs remain in the local workspace.

The regression uses mocked local model responses and actual SQLite transactions. The separate pinned Ollama workflow attempts a real draft, explicit fixture-only approval, original labeled synthetic still, FFmpeg preview/release, backup and restored provenance. This is not AI-generated cinematic footage, human acting evaluation or proof of Hindi drafting quality. The new lifecycle is available through CLI; dashboard-native drafting controls are not implemented in this batch.
