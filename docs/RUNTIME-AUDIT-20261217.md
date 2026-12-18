# OpenClaw 2026.12.5 candidate dependency audit

Audited December 17, 2026 with Node 26.15.1 and npm 11.21.3, against the lock
regenerated from the official OpenClaw 2026.12.5 package. `npm audit --json`
reports 17 affected packages: three high and fourteen moderate. This is not a clean audit,
and no exploit test was run. The [December 4 audit](RUNTIME-AUDIT-20261204.md)
covers the earlier 2026.12.3 candidate in more detail.

| Severity | Packages | Location |
|---|---|---|
| High | `npm`, `tar`, `undici` | Only OpenClaw's bundled `node_modules/npm` tree |
| Moderate | `minimatch`, `semver` | The bundled npm tree and OpenClaw's own dependencies |
| Moderate | `openclaw` | Aggregate entry for the packages above |
| Moderate | Eleven others | Only the bundled npm tree |

The December 4 review of 2026.12.3 found that OpenClaw selects its bundled npm
tree only under Bun, and Argos runs it under Node. That call path was not
re-inspected for 2026.12.5. The other `minimatch` and `semver` copies are installed
outside that tree as ordinary OpenClaw dependencies, so the Bun reasoning does
not cover them. Their advisories are slow pattern or range parsing, plus a
`minimatch` escaping mismatch.

OpenClaw 2026.12.5 asks for exactly `ws` 8.22.0, which is affected by
[GHSA-37g9-w4hg-h9qr](https://github.com/advisories/GHSA-37g9-w4hg-h9qr).
`OPENCLAW_WS_OVERRIDE=8.23.0` replaces it with the patched release, and `ws` no
longer appears in the audit. `scripts/lock-runtime.sh` refuses a lock where
OpenClaw's own `ws` requirement has changed, so the override is reviewed again
with the next OpenClaw pin.
