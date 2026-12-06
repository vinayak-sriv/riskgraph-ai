# Release hardening evidence — 2026-09-24

## Changes reviewed

- Release verification now selects an unused loopback port for both Playwright suites,
  validates explicit port overrides, and covers all three Python services in lint and
  branch coverage.
- Dashboard scan polling is isolated, abort-aware, exponentially backed off, and
  capped at 64 status requests. Terminal and permanently-running jobs are tested.
- Platform instruction coverage is ratcheted from 60% to 65%; the measured clean
  build remains 67%.
- The existing 2,000-row graph budget and PostgreSQL query indexes in migration V016
  remain the performance and database regression controls. No schema change was
  needed in this pass.

## Verification

- The complete 18-step `tools/dev/verify_release.py` gate passed.
- Python: 222 tests passed with 93.78% branch coverage; the added configuration test
  then passed after documenting the dashboard port.
- Platform API: 96 tests passed and the 65% JaCoCo gate passed.
- Dashboard: 62 tests passed with coverage; build, lint, formatting, five browser
  tests, and the deterministic demo recording passed on port 5189.
- Ruff checks and formatting, Docker Compose configuration, and `git diff --check`
  passed.

## Release boundary

This is an automated hardening review, not the independent Week 12 security sign-off.
FastAPI remains experimental until the promotion criteria in
`docs/pending-updates.md` are independently reviewed and recorded.
