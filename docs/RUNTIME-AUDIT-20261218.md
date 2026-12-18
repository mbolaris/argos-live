# OpenClaw 2026.12.14 candidate dependency audit

Audited December 18, 2026 with npm 11.9.0 (`npm audit --json --package-lock-only`),
against the lock regenerated with Node 26.15.1 from the official OpenClaw
2026.12.14 package. It reports 17 affected packages: three high and fourteen
moderate, the same counts as the [2026.12.5 audit](RUNTIME-AUDIT-20261217.md).
This is not a clean audit, and no exploit test was run.

| Severity | Packages | Location |
|---|---|---|
| High | `npm`, `tar`, `undici` | Only OpenClaw's bundled `node_modules/npm` tree |
| Moderate | `minimatch` | The bundled npm tree and one ordinary OpenClaw dependency copy |
| Moderate | `openclaw` | Aggregate entry for the packages above |
| Moderate | `semver` and eleven others | Only the bundled npm tree |

The December 4 review of 2026.12.3 found that OpenClaw selects its bundled npm
tree only under Bun, and Argos runs it under Node. That call path was not
re-inspected for 2026.12.14. Compared with 2026.12.5, the affected `semver` copy
outside the npm tree is gone; one `minimatch` copy remains outside it as an
ordinary dependency, so the Bun reasoning does not cover it. Its advisories are
slow pattern parsing and an escaping mismatch.

OpenClaw 2026.12.14 asks for exactly `ws` 8.23.0, the release patched for
[GHSA-37g9-w4hg-h9qr](https://github.com/advisories/GHSA-37g9-w4hg-h9qr).
`OPENCLAW_WS_OVERRIDE=8.23.0` now pins the same version and changes nothing.
It is kept so `scripts/lock-runtime.sh` still refuses a lock where OpenClaw's
own `ws` requirement changes; the script now expects 8.23.0. The override can
be dropped in a later candidate.
