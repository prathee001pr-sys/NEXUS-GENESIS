# Soundtrack production

Uses existing local ACE-Step API, native media attachment and FFmpeg. No paid API fallback. Install and license models separately. The service must run on loopback.

1. `python -m studio.soundtrack --root workspace song-plan PROJECT SHOT "Original dramatic score" --lyrics "नई सुबह" --duration 30` creates a reviewed request with scene emotion and explicit Hindi language (default). Save the JSON.
2. `song-submit plan.json SHA` reserves a persistent request before submitting. Use `song-status JOB` and `song-poll JOB` to check confirmed tasks. Do not retry ambiguous submissions; inspect the server manually.
3. `song-receive JOB INDEX` downloads a selected completed audio file, validates media and stores a pending asset. `song-accept JOB ASSET_SHA` records review. It does not automatically attach audio.
4. For each shot prepare a cue JSON list, one to sixteen objects with asset (workspace audio ID), kind (music/effect), start_ms, length_ms, source_ms, gain_db (-40 to 0), fade_ms. Use authorized audio only. Generated songs in this workflow must be accepted first.
5. `cue-plan PROJECT SHOT cues.json` validates source duration, shot duration, fade and gain. `mix PROJECT SHOT cues.json SHA out.wav` produces a 48kHz stereo PCM bed with exact sample count, peak/RMS and clipping checks. `attach-mix PROJECT SHOT cues.json SHA` attaches the bed to an empty music slot and preserves its receipt.
6. Existing movie export mixes separate narration and soundtrack. Dialogue sidechain compression ducks music in combined scenes. Cache schema version 2 prevents reuse of earlier unducked segments.

The mixer uses supplied clips for sound effects, not an AI sound effect generator. No automatic beat matching or perceptual mastering claim. Peak and RMS are not integrated LUFS. Review the actual final mix, rights and sound quality before release. Documentary final rights approval remains necessary. Tests use synthetic audio and API fixtures; no real song model inference is certified.
