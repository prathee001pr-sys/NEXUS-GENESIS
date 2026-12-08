# Documentary research and footage

Source API: https://www.mediawiki.org/wiki/API:Imageinfo and https://www.mediawiki.org/wiki/Extension:CommonsMetadata . Only the fixed Commons search endpoint and original upload.wikimedia.org media URLs are used; no redirects, arbitrary URL fetch or automatic retries.

## Footage
1. `python -m studio.footage search "mountain landscape"` returns candidates and approval hashes. Only WebM/MP4 files up to 100 MiB and CC BY 3.0/4.0 or CC0 metadata are accepted by this conservative initial filter. Other licenses, even valid ones, need a separate reviewed workflow.
2. Inspect the original file page and rights (including underlying works, attribution, persons, trademarks and jurisdiction). Save the selected candidate object, not its wrapper, in a private candidate.json.
3. `python -m studio.footage --root workspace retrieve PROJECT SHOT candidate.json CANDIDATE_SHA` rechecks metadata, downloads and verifies exact size/source SHA1, imports video with workspace SHA256, and leaves it pending. No live API test or actual archive retrieval has been certified in CI.
4. Inspect the media and `python -m studio.footage --root workspace attach ID ASSET_SHA REVIEWER CREDIT NOTE`. This binds the reviewed footage without replacing an existing visual. This does not approve the complete film. Include the correct original file-page link, author, license, changes and rights review in the existing documentary manifest, then approve using the documentary module.

## Evidence notebook
Register an operator-supplied source JSON with url, title, accessed (ISO date), excerpt using `python -m studio.research --root workspace source PROJECT source.json`. The excerpt is stored locally, not downloaded or independently verified. Store only necessary excerpts with appropriate rights.

Claim JSON fields: statement, reviewer, review_date, verdict (supported/contradicted/uncertain), note, evidence (list of objects containing source ID, quote, relation supports/contradicts/context). Use `digest PROJECT SHOT claim.json`, then `claim PROJECT SHOT claim.json DIGEST`. Each quote must exist in the recorded excerpt. A supported verdict requires a supporting relation and no contradictory relation among selected evidence. This is not an automated fact check or guarantee that all contradictory sources have been considered.

`export PROJECT CLAIM_ID...` exports explicitly selected supported claims by shot for the existing documentary manifest. Review completeness, accuracy and licensing yourself. The existing final documentary approval and movie package workflow still applies. Do not publish workspace databases or source excerpts to public GitHub.

Tests use fixtures for remote API responses and real FFmpeg synthetic video for ingestion; no model or full documentary quality assertion.
