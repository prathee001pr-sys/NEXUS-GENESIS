# Five-role local LLM advice

This optional layer enhances the existing deterministic agent handoffs in AGENTS.md. All five roles use the same reviewed installed local Ollama model; separate role prompts and task choices do not imply separate model training. No model pulls, remote inference, shell/tool execution, automatic rendering, release or changes to safety gates.

Start a compatible trusted loopback Ollama server and install a model explicitly (AI_RUNTIME.md). The CPU verification workflow pins the previously observed Qwen2.5 1.5B model digest. To request advice:

    python -m studio.llm_agents --root workspace plan PROJECT qwen2.5:1.5b --policy motion --aspect vertical > advice-plan.json
    python -m studio.llm_agents --root workspace execute advice-plan.json PLAN_SHA
    python -m studio.llm_agents --root workspace status PLAN_SHA

Review the plan digest and model identity first. The plan contains project metadata and a bounded handoff (at most 40 tasks). Long projects exceeding the bound should use the existing deterministic workflow; no silent truncation. Each role receives only its eligible tasks and evidence, previous role task choices, blocking-task summary and explicitly selected feedback. If a role has blocking tasks, optional tasks are omitted from its choices. A blocked project cannot select rendering or preview review. A role may choose none and explain why. Free text is untrusted advisory text, never dispatched as a command.

## Experience memory
By default no previous feedback is included. Use studio.evolve memory to review stored feedback. Pass --feedback ID1 ID2 (up to five distinct IDs) only for records appropriate to the current project. The model context includes ratings and lesson text, not reviewer names or project IDs from those feedback records; lesson text itself can still contain private information. Only use trusted local models and intentionally reviewed data. The active optional color preference is included; it is not automatically changed. Existing EVOLVE comparison, promotion and rollback remain separate and approval-controlled.

## Coordination and recovery
Each role's answer and digest are saved in SQLite. Before and after each call, the model identity, current project handoff and selected memory must match the approved snapshot. Failed or interrupted runs retain completed role receipts. Inspect status rather than automatically retrying the same digest. Completed reports require operator review. Existing approved production plan, quality veto, preview/release checks remain authoritative. No automatic media generation is authorized by advice.

## Evidence boundary
Regression uses mocked model responses to test validation and failure paths. A separate Ollama CPU smoke runs all five roles with feedback from a real synthetic demo release. It verifies valid scoped choices and unchanged blocked production, not the truth or creative intelligence of the notes. Human evaluation, larger models, autonomous task execution and general self-learning are still pending. Digests are consistency checks in a trusted workspace, not authentication.
