# NEXUS GENESIS Batch 15 checkpoint

Parent: 77227e4320f77a67d9b56bbb3ac1b8d1308ba776 (Batch 14 corrected CI: all three Python regressions and basic secret check green, 169-test minimum).

Batch 15 adds a standard-library loopback-only dashboard, owner access code and session cookie, explicit same-origin checks, bounded screenplay import, project status, five-role handoff registration, engine inventory, EVOLVE profile and recent-feedback count. The mobile-friendly PWA has a manifest, PNG icons and an app-shell-only offline service worker. No private API data is cached. CI threshold 176 tests with no skips; exact commit CI supplies evidence.

Dashboard HTTP tests do not establish Android installation or browser/service-worker behavior on a physical device. No remote hosting, full production UI, media upload, automatic GPU work or final release from this dashboard. The loopback server is for a trusted local owner, not an internet-facing security boundary. No main merge, no trading TITAN changes. Exact Git commit identifies current source; old SOURCE_SHA256.json is an earlier snapshot. Next: real model setup and GPU validation.
