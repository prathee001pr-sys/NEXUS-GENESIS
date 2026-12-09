# Batches 66–70 local release candidate
- 66: executable core setup readiness check, included in CI, and updated installation guide. No automatic installation of GPU runtimes or model weights.
- 67: unified production plan binds existing deterministic agent handoff, timing report and reviewed input state; explicit approval queues existing preview workflow.
- 68: final audit includes model-specific existing EVOLVE evaluation; no auto-training or promotion.
- 69: final audit checks existing released movie and matching private backup, independently restores to a temporary workspace, verifies released state, movie and strict cinematic review where motion policy is used.
- 70: local demo now records final acceptance evidence; CI target 355. No remote deployment or physical Android certification.

Commands (from installed repository):
    python -m studio.release_candidate setup-check
    python -m studio.release_candidate --root workspace plan PROJECT --policy mixed --aspect square
    python -m studio.release_candidate --root workspace queue PLAN_JSON PLAN_SHA REVIEWER
    python -m studio.production_queue --root workspace execute QUEUE_ID QUEUE_ID
    python -m studio.release_candidate --root workspace final-audit RUN BACKUP BACKUP_SHA

Save the plan JSON locally, inspect it, use exact returned digest. Owner review and backup remain separate. Stop all other workspace writers. No public upload of private outputs. Previous 350 regression and mobile browser CI passed. Actual historical Piper research voice and Ollama CPU evidence do not establish commercial voice rights or artistic quality. Real neural cinematic generation, music, and physical Android remain open. No main merge or trading repo changes.
