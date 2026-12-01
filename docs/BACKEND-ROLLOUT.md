# Reviewed optional Ollama backend rollout

The Qwen35 no-tools parser fix is an inference software change. Its synthetic
regression tests and one successful GPU item do not qualify the full benchmark,
establish a capability gain, or authorize calibration. Keep the model, thinking,
generation cap, owner configuration, instructions, scoring and recovery limits.

## Exact release

The only accepted release is `backend_release.RELEASE`. It binds the native Linux
artifact from **merged-main CI 46649974855**, not a rebuild or a PR artifact:

| Property | Value |
| --- | --- |
| Version | `0.40.12-argos-tool-free1` |
| Executable bytes | `43421848` |
| Executable SHA256 | `9d0122ced692888392aad21a1ec5fdcd1208333a75401fd3b5e0750f06c88713` |
| Source commit | `f067033f9126993b6172bdfffa71a74ad693fda4` |
| Patch SHA256 | `f73e1a2a609496308ba193e723606ece2079039a1929e93853e87f4f710099e1` |
| Native payload manifest SHA256 | `aeec9ffaf1d48bcab760560c3612058b84f3ec7626f6504bf678e017ecfe6f49` |

The payload manifest is SHA256 of `json.dumps(relative_filename_to_sha256,
sort_keys=True).encode()`, including file aliases, under `/usr/lib/ollama`.
Every directory, file and alias must be root controlled. Aliases must terminate
at a regular file inside that tree; directory aliases, escapes and hard-linked
regular files are rejected. Hash files in bounded chunks. No model weights are
copied or downloaded. The existing 2.4GB native payload stays in place.

## Selection and rollback contract

Stock remains `/usr/bin/ollama`, version `0.40.12`. The rollout also verifies its
SHA256 `e38ef99ac4a7af0f7a7bec618ed38c77617fad8c412c025d69df49b4d7001786`.
It never replaces that binary. Root staging uses:

```
/var/lib/argos-live/backend-updates/
  artifacts/<executable-sha256>/bin/ollama
  artifacts/<executable-sha256>/lib/ollama -> /usr/lib/ollama
  active.json
  transactions/<stamp>.json
  transactions/<stamp>.rollback.json
```

No selector means stock behavior. A selector with an unknown receipt, unsafe
ancestry, altered binary or incompatible payload refuses service startup; it
does not silently fall back. Only default executable selection uses this release;
an explicit fixture executable must still report the original stock version.
All existing process ownership, port, lease, supervisor and cleanup gates remain.

Root installer actions serialize with a nonblocking lock. Activation requires
unused transaction stamp and absent selector. It atomically writes a root-only
snapshot of the prior **absent** selection before publishing the selector, with
file and directory fsync. It supports this first stock-to-fork rollout only.
Activation/rollback hold both loopback service ports (11434 and 18789) while
writing; they refuse existing listeners, without stopping or adopting processes.

Rollback validates the original binary and the exact saved transaction, then
removes only its matching selector. It works if the fork binary is damaged, or
activation stopped after the snapshot and before selector publication. Repeated
rollback is safe. It refuses to remove another transaction's selector. Binaries,
partial staging directories, receipts and all model/owner records are retained.
Inspect partial staging evidence instead of deleting or automatically retrying.

These paths persist on an already verified encrypted **full-root `/ union`**
overlay. They are outside the runtime/plugin refresh trees and are not covered by
those two refresh markers. Verify root persistence and backend state separately
before and after rollout. Do not change persistence rules or reboot to test this.
Before a future image refresh, account for this backend selection and matching
runtime support explicitly; replacing the runtime with older code loses selection
support. Reboot is neither an install step nor a fallback.

## Operator gates (prepare first; execute only with scoped owner approval)

1. Review and obtain fresh approval for the runtime PR merge. Confirm **all**
   checks on merged main pass, then build/rehearse the usual runtime bundle from
   that main commit against the exact installed runtime tree.
2. Prepare exact private deployment helpers and expected before/after hashes.
   Obtain owner approval that explicitly covers the runtime update, root artifact
   staging/selection, health evaluation and this selector rollback. Any recovery
   needs its own explicit bounded approval; do not infer it from rollout approval.
3. Through the pinned remote helper only, verify idle/released workload state,
   no quarantine, original backend/version/hash, model/config/instruction hashes,
   native payload, both refresh markers and encrypted full-root persistence.
   Create and authenticate a fresh encrypted records backup before each update
   or evaluation. Never print credentials or full configuration.
4. Deploy the green merged-main runtime with **selector absent**, following
   `HANDS-OFF-RUNBOOK.md` and its normal runtime health/finalization gates. Do not
   combine an unverified runtime swap with backend activation. Stock chat must
   return ready before beginning the separately approved backend transition.
5. Reserve normal maintenance admission, gracefully stop the desktop-owned
   gateway/backend, and verify owned processes and listeners have drained. The
   root installer below is a low-level file transaction, **not** a replacement
   for coordinator admission, backups or process drain checks.
6. Using the installed reviewed runtime and absolute Python/module paths under
   the normal root deployment mechanism, run:

   ```
   python3 -m argoslive.backend_install stage /private/path/to/exact-main-artifact
   python3 -m argoslive.backend_install activate OWNER_REVIEWED_STAMP
   ```

   No arbitrary version, destination, command or payload path is accepted.
   Verify root metadata and selection, release maintenance through its normal
   gates, and restart desktop services normally. Require the selected PID to own
   11434 and report the exact fork version, then normal chat readiness.
7. Run the approved ordinary **full quick evaluation** with unchanged configuration
   and fresh encrypted backup. Require canonical completed coverage, exact backend
   receipt, supervised drain, normal coordinator release and restored chat. A
   private subset is not equivalent. Keep any run-to-run comparison within this
   backend. Capture before/after receipts, runtime/plugin markers and backups.
8. On a failure, stop and save private evidence. Do not consume reset allowance or
   reboot automatically. If normal maintenance admission and verified drain are
   available, the pre-approved selector rollback is:

   ```
   python3 -m argoslive.backend_install rollback OWNER_REVIEWED_STAMP
   ```

   Restart original chat only after normal release gates. If quarantine prevents
   admission/drain, report it and use only a separately approved verified recovery;
   never force a reservation, edit counters or remove another transaction. If
   runtime health itself failed before backend activation, use its existing
   reviewed runtime rollback, not this selector rollback.
9. Full mission-budget timing/qualification and calibration are subsequent,
   separately scoped work. Enforce the existing duration, practice-range, spread
   and miss-audit gates before presenting a keep threshold for the owner.

## Result provenance

Actual OpenClaw evaluations on the selected release include the exact public
`settings.inference_backend` receipt. The evaluator checks the root selector,
binary hash, actual listening process executable and API version before the run
and around every item. Full native payload verification happens on each owned
backend startup. The receipt has no host paths, credentials or model output.

A changed/unverifiable backend fails the evaluation with an honest saved failure;
it does not retry or score another item. Historical stock results remain readable.
The result validator rejects invented backend metadata, and the existing comparison
settings gate prevents comparing selected-fork runs with old stock results as an
instruction/model improvement. Owner configuration fingerprints stay unchanged.
