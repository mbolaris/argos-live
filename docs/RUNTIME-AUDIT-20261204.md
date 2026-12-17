# OpenClaw 2026.12.3 candidate dependency audit

Audited December 4, 2026 with npm 11.21.3 and the regenerated lock for the
official OpenClaw 2026.12.3 package. `npm audit --json` reports 17 findings:
five high and twelve moderate. The high findings are OpenClaw's aggregate entry,
`npm`, `tar`, `undici`, and `ws`. Most findings are nested below
`node_modules/npm`; `ws` is also a direct OpenClaw dependency. The audit database
offers a fix only by moving OpenClaw back to 2026.4.29, a major downgrade, so no
automated remediation or dependency override was applied.

A December 5 registry recheck before the focused `ws` override returned the same
17-finding severity totals. That recheck used the host's Node 24.14.0/npm 11.9.0;
the December 4 recorded audit used candidate Node 26.14.0/npm 11.21.3.

This is an unresolved dependency advisory report, not a clean audit or an exploit
test. Review affected dependency paths and runtime exposure, then rerun the audit
after supported upstream fixes. The new runtime candidate must not be promoted
until its risk is reviewed and the remaining release gates pass. See
[`RELEASE-PROCESS.md`](RELEASE-PROCESS.md) and [`RUNTIME-CANDIDATES.md`](RUNTIME-CANDIDATES.md).

## Lock and exposure review

The committed lock resolves `ws@8.22.0` as a direct OpenClaw dependency. The
December 1 high-severity [GHSA-37g9-w4hg-h9qr](https://github.com/advisories/GHSA-37g9-w4hg-h9qr)
affects `ws` before 8.23.0: a peer can send Ping frames while not reading Pong
replies and exhaust process memory. This is a runtime dependency, so the bundled
`npm` path analysis below does not dismiss it. Argos's loopback binding and
conversation-only tool policy reduce exposure, but do not prove that every
WebSocket peer or enabled channel is unreachable. No exploit test was run.

The same lock contains OpenClaw's `npm@12.2.1` dependency, including
`tar@7.5.22` and `undici@6.29.0` in npm's own dependency tree. The `undici` copy is in the affected range of
[GHSA-2m5v-pch6-74hx](https://github.com/advisories/GHSA-2m5v-pch6-74hx), among
other advisories. `tar@7.5.22` is affected by the published extraction
containment issue [GHSA-hqgx-p3r3-2cfg](https://github.com/advisories/GHSA-hqgx-p3r3-2cfg).
I inspected the exact official 2026.12.3 archive; its SHA512 matches
`versions.env`. Its `dist/npm-command-*.mjs` dispatches to
`npm/bin/npm-cli.js` only when `process.versions.bun` is set; otherwise it runs
`npm` from `PATH`. Argos installs and launches OpenClaw under pinned Node
26.14.0, with no Bun runtime in the image. The nested npm CLI tree is therefore
not selected by Argos's default Node runtime, including its normal Node-based
package-manager calls. These findings remain in the shipped dependency tree and
become relevant if a Bun runtime or direct invocation of bundled npm is
introduced. This is static call-path evidence, not exploit testing. The
published tar advisory is for non-Windows extraction; Argos's Linux build makes
that platform scope relevant if that CLI path is reached.

The audit registry's aggregate fix still requires an OpenClaw downgrade to
2026.4.29. A focused `ws` override is now recorded and qualified at the package
and CLI/plugin-discovery level below; no other bundled npm dependencies were
replaced. The three high findings remaining after that override are `npm`,
`tar`, and `undici`. The affected `tar@7.5.22` and `undici@6.29.0` copies are
under `node_modules/npm`; the lock also places `npm@12.2.1` there. Source review
shows OpenClaw dispatches to this npm tree only under Bun, while Argos uses Node
and PATH npm. Retain these scanner findings in the audit record and re-review if
Argos adopts Bun. Promotion remains blocked by the findings, the unverified live
gateway handshake, and the image acceptance gates.

## December 5 `ws` override qualification

The candidate now pins `OPENCLAW_WS_OVERRIDE=8.23.0`, scoped under OpenClaw;
the verified 2026.12.3 package still declares exact `ws@8.22.0`. The patched
same-major version removes the `ws` advisory from `npm audit`; the updated lock
reports 16 findings (three high, thirteen moderate), so it is still not a clean
audit. The lock was regenerated with npm 11.21.3, and `npm ci --ignore-scripts`
installed 357 locked packages successfully with that npm version. The exact
OpenClaw preinstall and bundled-plugin postinstall scripts then completed in the
disposable install. On Node 24.22.3, OpenClaw reported 2026.12.3 and discovered
79 bundled plugins with zero diagnostics. This is a targeted compatibility
check, not a full gateway or Linux release test.

The gateway smoke could not acquire its per-user state-owner lock in this
Windows sandbox, even after redirecting state to the disposable directory; no
WebSocket handshake was established. Keep gateway/agent compatibility, the
Linux compatibility workflow, clean ISO build, VM and physical acceptance as
open gates. The `lock-runtime.sh` guard rejects a changed upstream `ws` version
so the override is reviewed again when the OpenClaw pin moves.
