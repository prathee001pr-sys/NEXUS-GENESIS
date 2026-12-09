# Batch 70 closure: owner release controls and local source distribution
The preceding local candidate passed 355 tests on Python 3.11/3.12/3.13.
- PWA unified plan -> reviewed queue -> local rendering now uses the existing release_candidate workflow; stale plans reject.
- PWA motion preview requires reviewed cinematic inputs. Its final release requires explicit per-shot visual and applicable voice checks, notes and an exact reviewed digest; generic finalization rejects motion. Existing direct CLI routes retain their documented scope and are not a security sandbox.
- Existing mixed preview workflow remains available.
- CI packages tracked local core source, tests, documentation and scripts, publishes checksum, verifies CLI entrypoints after extraction. No weights, workspace, private output or credentials included. The source bundle needs Linux/Python and dependencies installed separately. No actual target-device installation, paid provisioning or remote hosting.
- Regression target 358. Browser fixture tests unified mixed preview workflow. Real neural cinematic footage and ACE-Step music, commercial neural voice permissions and physical Android acceptance remain open. No main merge, no changes to trading TITAN.
