# Release readiness — Batch 18 candidate

## Verified at Batch 17
- Workflow 48039881935: 191 regression tests on each of Python 3.11, 3.12 and 3.13, basic secret check green.
- Workflow 48039956343: official Whisper tiny and base model checksums and actual CPU inference succeeded. English tiny synthetic sample WER 15.38%; Hindi tiny 100%, base 127.27%; both Hindi script gates failed. WER can exceed 100% due to insertions. These are single synthetic-phrase results, not representative benchmarks.
- Local deterministic end-to-end production, eSpeak Hindi speech, FFmpeg mixing/rendering, technical review, approval and EVOLVE feedback exercised by regression. This is not generated cinematic acting.

## Batch 18 candidate acceptance
Check exact implementation commit CI before declaring local baseline accepted: 198 cumulative tests, no skips, three Python versions, pip check, basic secret scan, real release demo and restored workspace, downloadable synthetic MP4/SRT/report artifact. A green CI does not certify production security. Source ZIP is code only, not installed software or weights.

## Scope and open gates
| Subsystem | Status / evidence boundary |
| --- | --- |
| Structured screenplay and timeline | deterministic validation tested |
| Media import, edit, subtitles, mixing and assembly | actual local processing tested |
| Character continuity and neural generation | adapter and review tests; real FLUX/Wan/MuseTalk output pending |
| Voice | actual robotic Hindi eSpeak; neural Piper/natural acting unverified |
| Whisper | actual tiny/base CPU execution; Hindi quality blocked |
| ACE-Step, Ollama, ComfyUI, PaddleOCR, HyperFrames | interfaces tested; real runtime/model quality unverified |
| OpenMontage | architecture reference only; no runtime integration |
| Documentary | reviewed evidence and rights workflow; live archive retrieval not certified |
| Five roles | deterministic task handoffs; not independently trained or autonomous LLMs |
| EVOLVE | feedback memory and reviewed fixed look preference; not model training |
| PWA | local HTTP/API tested; physical Android, HTTPS remote deployment unverified |
| Backup | private unencrypted local snapshot; verify new CI and restore demo |
| Long film | 180-minute design limit, no long-run performance certification |
| Security | targeted guards and basic secret scan, not comprehensive audit |
| Deployment | local instructions, no provisioned server or automatic GPU purchase |

The local baseline may be used on a compatible trusted machine after passing the install/preflight/demo steps. Full cinematic product release remains blocked until target GPU inference, license review, real quality benchmarks, Android deployment and security verification. Keep current branch and PR separate from main until explicit owner approval. No changes to trading TITAN.
