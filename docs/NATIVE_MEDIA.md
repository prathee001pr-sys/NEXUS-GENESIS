# Native media bridge
Use original upstream implementations, not rewritten inference. All commands are explicit operator actions. Run with separately installed, trusted dependencies and locally acquired licensed weights. No network fallback or paid API. Local services themselves must be configured for offline use; command execution is not a sandbox. Use only trusted media inputs. Keep assets and keys outside public Git.
 
- FFmpeg: real WAV loudness-normalization and ffprobe validation.
- Whisper: original CLI with local checkpoint path, Hindi default, CPU mode. Validate timed subtitle output; actual transcription needs a model.
- Wan 2.2: original generate.py, TI2V 5B image-to-video, vertical size, explicit seed and local weights; validate video and avoid overwrite. Requires compatible GPU environment.
- ACE-Step: original loopback REST submit/poll with explicit duration and local authentication. Persist task ID; an interrupted submit is ambiguous and must not be automatically retried. Output paths are local API references; download/import is not yet wired to this bridge.
 
Examples:
```sh
python -m studio.native_media normalize input.wav out.wav
python -m studio.native_media subtitles input.wav /path/to/local-model.pt out.srt --language hi
python -m studio.native_media wan /path/to/Wan2.2 /path/to/weights hero.png "cinematic shot" shot.mp4 --seed 7
python -m studio.native_media song-submit "Original acoustic instrumental" "" 30
python -m studio.native_media song-poll TASK_ID
```
 
Pinned contracts inspected:
- https://github.com/Wan-Video/Wan2.2/blob/1ea34ff48f87168174e12956e200b1d908b1c5ff/generate.py
- https://github.com/openai/whisper/blob/86098128c0b4f24f0e2aa2994de830614b474227/whisper/transcribe.py
- https://github.com/ACE-Music/ACE-Step-1.5/blob/ca1e85fe9430179831e6bc6be790c332190a3866/docs/en/API.md
 
Scope: independent native bridge, not yet connected to the Batch 03 project database or uploaded cumulative baseline. Other upstream engines remain pending on GitHub. No source code or model weights vendored. No GPU generation, transcription accuracy, song quality, or license compatibility established. CI tests use real FFmpeg plus fixtures for other engines. Do not confuse source download receipts with integration.
