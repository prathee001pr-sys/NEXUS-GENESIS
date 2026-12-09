# Batch 19 actual AI runtime

## CPU Ollama
Use the official local Ollama release on a trusted machine. The separate CI workflow uses v0.40.21 Linux amd64 from https://github.com/ollama/ollama/releases/tag/v0.40.21 and verifies the published archive SHA-256 before extraction. The upstream source pin in upstreams.json is a separate collection reference, not the release binary source claim. Qwen2.5 1.5B is an explicit CPU smoke choice, not the recommended final creative model. See https://ollama.com/library/qwen2.5:1.5b and https://docs.ollama.com/api/chat . Use network for initial model installation only; disable cloud features and restrict the runtime network for private production.

After starting the loopback server and deliberately pulling the reviewed model, run:

    python -m studio.local_llm plan qwen2.5:1.5b "Original fictional greenhouse scene" > draft-plan.json
    python -m studio.local_llm generate draft-plan.json PLAN_SHA draft-result.json

Review exact SHA, installed model tag digest and version. The generated result contains a draft and receipt. Extract the draft object only after human review before importing through existing CLI. The new constrained mode intentionally handles one character and one five-second shot, not a complete film. It uses CPU settings and a fixed schema. It checks existing screenplay semantics and scope, but does not certify creativity or Hindi language quality. The actual smoke workflow uses a fixed synthetic English idea. Check the workflow evidence, not simply the presence of code. No automatic model pull or remote fallback from the adapter.

## GPU FLUX character references
Install a compatible CUDA PyTorch/Diffusers/Accelerate environment and separately reviewed FLUX.2 Klein local snapshot. Review official model source and exact weight license; prefer appropriately licensed 4B weights if suitable. No GPU allocation or model installation is done by this code. Run actual hardware preflight and model smoke per RUNTIME.md. Create manifest outside the materialized weights directory, then:

    python -m studio.gpu_reference --root workspace plan PROJECT CHARACTER front /local/flux manifest.json MODEL_SHA --seed 7 > ref-plan.json
    python -m studio.gpu_reference --root workspace generate /local/flux manifest.json ref-plan.json PLAN_SHA

Review the output candidate image, then use existing studio.creative_attach accept CANDIDATE_ID ASSET_SHA. For a side angle, create a new plan after front acceptance. The verified wrapper hashes the complete model inventory before and after generation; on interrupted or ambiguous execution inspect job state rather than automatically retrying. Requires successful actual CUDA BF16 tensor probe. Full inventory checks may be expensive on large checkpoints. Do not change files during inference. This is not a sandbox, not a licensing certificate, and not proof of identity consistency. Current GPU tests use synthetic model/image fixtures, not real weights.

## Remaining
Actual GPU FLUX, ComfyUI, Wan, MuseTalk and ACE-Step inference and performance measurement require compatible hardware. CPU Ollama success does not remove that dependency. No paid service or automatic remote GPU provisioning. Do not publish private media, weights or model store.
