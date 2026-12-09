# GENESIS local baseline — install and verify

Use Linux x86-64 with Python 3.11 (the primary demo CI environment). Python 3.12/3.13 are also regression targets. Core packages are pinned to the versions installed by Batch 17 CI; this is not a hash-locked supply-chain manifest. macOS, Windows, Android-native Python, remote HTTPS hosting and GPU installation have not been certified by this guide.

## Install
Extract the exact reviewed cumulative GitHub feature-branch source ZIP, open a terminal at its root, then on Debian/Ubuntu:
```sh
sudo apt-get update
sudo apt-get install -y python3 python3-venv ffmpeg espeak-ng git
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-core.txt
python -m pip check
python -m studio.runtime preflight
python -m studio.release_candidate setup-check
python -m unittest discover -s tests -v
```
Check the Python version before installation. Do not install incompatible GPU packages into this core environment. No model weights or upstream inference engines are bundled. Installation requires network once; the deterministic local demo does not require paid APIs or external AI access.

## First actual local movie
```sh
python -m scripts.demo_release --output release_demo
python -m studio.dashboard --root release_demo/workspace --port 8765
```
The output directory must not already exist. Read release_demo/demo-report.json for the relative MP4 path. It is an eight-second synthetic demonstration with actual offline Hindi eSpeak dialogue, test audio and still images, not professional cinematic or AI-generated footage. Demo approval and feedback are fixture-only. The demo also verifies a released package in a restored workspace.

Open http://127.0.0.1:8765 on the same device and enter the private terminal code. See DASHBOARD.md for trusted USB forwarding via adb reverse; a remote GPU server requires separately designed secure access. Do not expose the loopback HTTP server on the public internet. Android home-screen installation remains to be tested on a real device.

## Backup / restore
Stop the dashboard and all workspace writers first. Backups are private, unencrypted directories, not source ZIPs. Keep them outside the Git checkout and protect them with OS permissions and encrypted storage.
```sh
python -m studio.backup backup release_demo/workspace /existing-parent/new-backup
python -m studio.backup verify /existing-parent/new-backup BACKUP_SHA
python -m studio.backup restore /existing-parent/new-backup /existing-parent/new-workspace BACKUP_SHA
```
Use the returned digest. Restore never replaces an existing workspace. Includes SQLite (SQLite backup API), imported media, legacy assets and workspace-local agent exports, including approvals. Excludes disposable render cache, external outputs, external model files, upstreams and external provider state. Stop all writers for a consistent backup; this is not a concurrent distributed snapshot. Inspect interrupted/ambiguous jobs, external paths and local engine configuration after restore. Manifest hashes detect corruption, not maliciously re-signed content.

## Neural engine setup
Read RUNTIME.md, UPSTREAM_INTEGRATION_NOTES.md, upstreams.json and the engine-specific documents. Review exact licenses before use. Install the required local model runtimes independently. Run GPU preflight and actual model smoke tests on the intended hardware. Do not automatically promote a model because it executed. The CPU Whisper tiny/base comparison on one synthetic Hindi phrase failed recognition quality gates; natural Hindi voice, human-speech ASR accuracy and real AI movie generation are not certified. No paid provisioning or model downloads are triggered by the core setup.

## Operational workflow
Import screenplay, prepare media, review character references and takes, attach voice/soundtrack, register agent plan, explicitly approve preview generation, independently review output, approve release, record actual feedback. Read AGENTS.md, MOVIE.md, VOICE.md, CINEMATIC.md, SOUNDTRACK.md, EDITING.md, DOCUMENTARY_REVIEW.md, RESEARCH_FOOTAGE.md and EVOLVE.md. Dashboard provides status/import/registration, not complete generation controls.
