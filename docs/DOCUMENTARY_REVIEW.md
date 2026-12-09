# Documentary review workflow (Batch 06)

1. Import a structured screenplay with `--mode documentary`. Bind visual and narration assets, where needed. Only use material you are authorized to use.
2. Run `python -m studio.documentary snapshot PROJECT` after finalizing the media and script. Copy the resulting object into the `snapshot` field below. The snapshot is bound to exact stored project and asset hashes.
3. Prepare and inspect JSON with keys `version`, `reviewer`, `review_date`, `snapshot`, `shots`, `rights`. Use ISO dates and HTTPS source links. Each shot number (string) requires one record. Each bound asset SHA-256 requires one rights record (including soundtrack and narration). Example record fragments:

```json
{"visual_type":"actual_footage","claims":[{"statement":"A specific factual statement from the narration","sources":[{"url":"https://example.org/source","title":"Reviewed source title","accessed":"2026-12-07","evidence_note":"Explain the specific support and limitations"}]}],"review_note":"Human reviewer checks claim coverage and context"}
```

For non-factual material use an empty claims list and an explanation. Mark illustrative or reconstructed visuals `labeled_illustration` or `labeled_reconstruction` only after verifying the appropriate disclosure is already visible in the footage. `actual_footage` requires a video asset, but the software cannot determine if it is authentic footage.

```json
{"basis":"permission","credit":"Rights holder / creator","evidence":"Local reference to permission record (do not expose private material)","commercial_use":true,"review_note":"Describe reviewed permission scope and required attribution"}
```

Allowed rights bases: owned, permission, public_domain, licensed. Licensed and public-domain records require HTTPS evidence links. The gate requires explicit operator attestation of commercial-use rights. Do not attest without verifying actual terms, attribution, restrictions, jurisdiction and model licenses. No external URL is automatically fetched.

4. `python -m studio.documentary digest review.json` then `python -m studio.documentary approve PROJECT review.json DIGEST` after human review. `verify PROJECT` revalidates; `credits PROJECT` prints a separate evidence/credit report. Use `python -m studio.advanced_cli assemble PROJECT output.mp4` for gated final assembly. Review the delivered video before publication; credits must be included as appropriate by the operator. The tool does not automatically burn labels or credits into the output. This is a local single-writer workflow; do not mutate the project during export.

## OpenMontage reference review

Pinned upstream `ba0f204eabf9e9e7ecbc7ad2f14a0c4988e39745`: [README](https://github.com/OpenMontageInc/OpenMontage/blob/ba0f204eabf9e9e7ecbc7ad2f14a0c4988e39745/README.md), [license](https://github.com/OpenMontageInc/OpenMontage/blob/ba0f204eabf9e9e7ecbc7ad2f14a0c4988e39745/LICENSE). Upstream describes agent-first pipeline manifests, human approval, provider decisions, asset review and documentary montage. GENESIS adds its own evidence gate without copying upstream code or enabling external services. Runtime invocation and license compatibility remain unverified.
