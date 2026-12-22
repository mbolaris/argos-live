# Runtime dependency audit, 21 December 2026

The image pins OpenClaw 2026.12.17 and overrides its `ws` dependency to
8.23.0 and `parse5` to 8.1.1. The latter replaces upstream's exact 8.0.1
dependency for [GHSA-wp8c-jm64-5g84](https://github.com/advisories/GHSA-wp8c-jm64-5g84).
The lock records registry integrity hashes. The image and lock-generation
scripts check both overrides and the OpenClaw artifact identity.

An isolated `npm ci --ignore-scripts` and `npm audit --omit=dev` on Toronado
reported 7 high and 13 moderate entries before the parse5 override, and 5 high
and 14 moderate entries afterward. Registry advisories can change. The remaining
high entries are `npm`, `init-package-json`, `promzard`, `tar`, and `undici`
under the bundled npm dependency. They include dependency rollups. Examples
include [tar](https://github.com/advisories/GHSA-mhqm-9wj8-w7r4),
[undici](https://github.com/advisories/GHSA-2m5v-pch6-74hx), and
[promzard](https://github.com/advisories/GHSA-fc4x-77cm-c82f).
The inspected npm 12.2.3 package still bundled tar 7.5.22 and promzard 4.0.0.
Its undici was 6.29.1. The candidate retains upstream's npm 12.2.1 pending a
compatible upstream bundle that addresses the remaining findings. Avoid forced
major upgrades or editing npm's bundled files without compatibility testing.

This audit does not establish exploitability or release acceptance. Review
upstream fixes and rerun the audit before promotion. Physical boot and GPU
acceptance remain separate release gates.
