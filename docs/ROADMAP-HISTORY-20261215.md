# Historical roadmap through December 15, 2026

For current assignments use [NOW.md](NOW.md). The entries below are archived verbatim.

# Now: what Argos Live is working on

Written December 15, 2026. This page is the single source of current priority. Where it disagrees
with the priority or "next" sections of [BACKLOG.md](BACKLOG.md), [PROJECT-GOALS.md](PROJECT-GOALS.md),
[STATUS.md](STATUS.md) or a handoff file, this page wins. Ticket text still lives in
[shakedown/BACKLOG.md](shakedown/BACKLOG.md); this page only says which tickets get worker time and
in what order.

## Status update, December 15 — dashboard rollback and compatibility fix

PR #271's dashboard patch passed CI and was selectively installed on Toronado under owner approval,
but its required one-run `quick` health check failed before the model started (`controller_turns: 0`,
no saved evaluations). The campaign log shows the controller launch gate rejected the Workshop policy:
the installed OpenClaw 2026.12.5 had migrated the safe `autonomous.mode: off` setting to
`plugins.entries.skill-workshop.config`, while Argos checked only the older `skills.workshop` path.
This was a compatibility failure, not a model failure. The approved rollback restored the verified
baseline; Toronado is ready and idle, and the PR #271 UI patch is not currently live. A version-aware
policy/profile fix is under development on `codex/workshop-policy-compat-20261215`; review and merge
it before requesting approval for another guarded device update. Full rollback evidence and the next
step are in [the Proctor handoff](PROCTOR-EVIDENCE-HANDOFF.md).

## Status update, December 14 — score view and managed practice repeat

The archived suite-score panel merged in PRs [#269](https://github.com/mbolaris/argos-live/pull/269)
and [#270](https://github.com/mbolaris/argos-live/pull/270), then was installed on Toronado. The
saved suite rows remain provisional where a human review is absent; missing suite or rubric versions
are shown as “not recorded” and are excluded from comparisons.

The exact ISO `1914ffcf6cbb146112c3b77aa8f0faa88cb22bc4268b423a52954a20493fab4f` had mixed
outcomes in the managed KVM Proctor smoke: the build run
failed when bundled `qwen3:0.6b` returned `INVALID_ANSWER_FORMAT`; a repeat of the same ISO completed
the uncalibrated practice form 6/6. This is one pass and one failure, not a reliable success rate or
a calibrated ability score. The repeat recorded no physical acceptance and did not attest that model
weights were loaded. See the [failed build run](https://github.com/mbolaris/argos-live/actions/runs/49312467474)
and [successful repeat](https://github.com/mbolaris/argos-live/actions/runs/49369426146). Keep these
limits distinct in the dashboard and in future evaluation summaries.

The current UI follow-up adds an evidence-level card to saved fixed-suite results. It names the
calibration field only when the run records one, says when physical acceptance is absent from that
record, and keeps the score tied to its named test. The card has been checked at desktop and phone
widths; it does not change scores, qualification rules, or physical-release status.
See the [implementation handoff](PROCTOR-EVIDENCE-HANDOFF.md) for paths, checks, and the next step.

## Status update, November 18

Priorities below are unchanged. These facts replace the older status lines on this page.

**Merged since November 14:** SIM1 (#191), EV1 headroom report (#192), SIM2 (#193), SIM3 (#194),
SIM4 sidecars (#195), SIM5 readiness ledger (#196), SIM44 pack format (#197), SIM45 MMLU and GSM8K
packs (#198), owner-recovery diagnostics (#201) and the OpenClaw 2026.11.3 pin (#202). SIM3 is on
`main`, so the second wave (SIM11 to SIM13, SIM16, SIM31, WATCH2) is unblocked. EV2 (#200) and
SIM11 (#199) are open drafts.

**Device and release state.** On November 18 an owner-approved update to `main` (`93d3974`) passed
preflight and installed, but failed health (`campaign-invalid-state`, no saved evaluation) and was
rolled back. Toronado is again on the tree below. The cause is not `main`'s code: the persistent
campaign profile's OpenClaw agent database is still at the 2026.10.x schema, and OpenClaw 2026.11.3
refuses to start a gateway on it. Until that profile is migrated or replaced, **no campaign and no
update health check can pass on Toronado**, whichever runtime is installed. See the
[runbook](HANDS-OFF-RUNBOOK.md). Later on November 18 the image built from `main` was installed;
its runtime gives each OpenClaw version its own Proctor profile. An owner-approved `quick`
campaign health check on it **completed** (2 saved evaluations, both 20/20, audits verified), so
the stale-profile block is gone and campaigns can run on Toronado again.

| Item | State | Source |
| --- | --- | --- |
| OpenClaw pinned on `main` | 2026.11.3 (`versions.env` and `addons.json` agree). Upstream's latest stable was 2026.11.5 when #202 merged; 2026.11.3 was chosen to match Toronado, not because it is the newest | #202 |
| OpenClaw installed on Toronado | 2026.11.3 | read-only probe, November 18 |
| Argos runtime on Toronado | tree `258db6c4…` (141 files), the runtime from `main` in image 44411531643. It includes the per-version Proctor profile fix | read-only acceptance, November 18 evening |
| Live image | **CI run 44411531643 from `main` at `5ff3ee6`**, written boot-area-only to the SSD (persistence untouched) and booted on November 18 with owner approval. It is the first image Toronado has run with no hand edit: its own initrd finds encrypted persistence on the `removable=0` USB SSD. Acceptance passed: overlay root on the LUKS SSD, UAS quirk active, host key pin held, OpenClaw 2026.11.3, NVIDIA, a 27B reply. See [Toronado acceptance](evidence/image-ssd-44411531643/TORONADO-ACCEPTANCE.md) | pinned SSH, November 18 |
| Image from `main` | CI run 44411531643 from `5ff3ee6`, ISO `702c8bd6…`. It passed the initrd check and the fixed-USB encrypted three-boot test in CI. The 0.6B Proctor smoke passed 1 of 2 on CI (2 of 5 across November 18 builds). A reboot check on Toronado is still open and needs owner approval. See [evidence](evidence/image-ssd-44411531643/README.md) | CI, November 18 |
| Runtime update | no longer needed: the new image already carries `258db6c4` | November 18 |
| Device evaluation | stopped under the standing orders after the failed health check. Restarting it, deploying a 2026.11.3 runtime, building an image, writing to USB or rebooting each needs the owner's explicit approval for that action | owner instruction, November 18 |

**What the capability evidence does and does not show.** A standard OpenClaw evaluation of
`ollama/qwen3.8:27b` on Toronado passed 70/70 in about 19 minutes (operator handoff; the run record
is not in the repository). That run recorded `tool_execution_verified=false` and left out code
execution, so it shows the model answers the tool-shaped questions correctly. It does not show that
tools actually ran. Do not cite the 70/70 result as evidence of agent capability or of an
improvement. The Proctor practice exam, the stricter check, completed **6/6** on Toronado on
November 18, on the new image with `qwen3.8:27b`: one host turn, signed transcript, bound to the
model digest. That is one run of an uncalibrated six-item practice form. It shows the agent loop
works end to end on the device; it is not a capability measurement.

## Status update, December 1 (historical checkpoint)

At that checkpoint, Dashboard Home simplification PR #256 had merged as `c1a6bc7` and its backlog
status was complete. WATCH1 was still being implemented on branch `codex/watch1-live-feed`; it had
not yet been deployed to Toronado or the Yugo mirror. The feed integrates campaign, Auto Climb,
Shakedown lap and queue controllers; a separate simulation controller is not present in the runtime.

The November 18 device readings above are historical. The dated update below records the current
WATCH1 rollout and its read-only device checks.

## Status update, December 2 — WATCH1 deployed

WATCH1 merged to `main` in PR #257 as `e7ed6c8`. The merged commit's `Tests`, `Pinned OpenClaw
compatibility`, and `Pinned native OpenClaw local chat` checks all passed. Fixture-backed browser
checks passed at desktop and mobile sizes.

Runtime bundle `u20261202w1` was built from `e7ed6c8` against Toronado's installed runtime source
`1a26305`, rehearsed, and deployed without rebooting Toronado. Preflight matched the installed
base, and the rehearsal passed seven checks; its symlink case was skipped because Windows could not
create the fixture. A fresh encrypted records backup authenticated and all manifest hashes
verified. The updater's one-item-limit `quick` health evaluation scored 20/20, its saved-run audit
verified, and the updater finalized successfully. The campaign remains honestly labeled
`incomplete` because the health check intentionally collects one baseline and no paired comparison;
this is deployment health evidence, not a capability claim. Read-only checks confirmed the same
boot ID, a released reservation, a ready assistant, and matching runtime and unchanged plugin
override markers.

On Toronado, `/monitor`, `monitor.js`, and `monitor.css` returned HTTP 200; the read-only watch API
returned schema `argos-monitor-watch/1` with five recent results. No activity was running during
the check. The Yugo mirror and its live phone layout still need verification. The runtime still has
no simulation controller to project into the feed.

## Status update, December 3 — SIM34 deployed; SIM35a audited

PR #262 merged as `973b1d1` with all required checks green. Runtime bundle `u20261203s34` was built
against Toronado's exact installed runtime tree (`c4379da`, digest `ee51e044…`), rehearsed, and
deployed over pinned SSH without a reboot. A fresh encrypted records backup authenticated and all
6,715 manifest hashes verified; plaintext was not written to disk. The new tree digest is
`67f5e6e1…` (167 files).

The updater's bounded `quick` health check saved one 20/20 evaluation and its audit passed. Its
campaign remains labeled `incomplete` because a one-run health check cannot provide a paired
comparison; this is operational health evidence, not a capability claim. The assistant returned to
ready and workload admission was released.

The authenticated, read-only `/api/shakedown/exam-room` projection returned the saved SAT-style
results: practice Reading and Writing 10/10, Math 10/10; held-out Reading and Writing 9/10, Math
10/10. Its single held-out miss appeared in both the debrief and reviewed ledger under CONTEXT.
This closes SIM34 and SIM35a acceptance without another model run or reboot. SIM35b–35e remain open.

## Status update, December 3 — EV2 hosted practice samples complete

EV1 is already merged in PR #192. EV2's implementation merged in PR #215 as `14555b3`; hosted
practice calibration is still incomplete. The pinned `qwen3:4b-instruct-2507-q4_K_M` completed
two samples of each fixed hash-ranked practice subset at temperature 0:

- `challenge-hard`: **5/15 (33.3%)**, then **6/15 (40.0%)**. The spread is one item; the two-run
  mean is 11/30 (36.7%), below the 40–70% target. Both runs had three numeric format errors (0/3)
  and instruction 0/3; choice improved from 1/3 to 2/3. See the [first receipt](evidence/ev2-hosted-calibration-47183668705/ev2-challenge-hard-calibration.json)
  and [repeat receipt](evidence/ev2-hosted-calibration-47216998785/ev2-challenge-hard-calibration.json).
  A separate repeat attempt lost runner communication after 1h 7m and produced no receipt; its
  retry scored 6/15 ([attempt 1](https://github.com/mbolaris/argos-live/actions/runs/47216998785?attempt=1),
  [attempt 2](https://github.com/mbolaris/argos-live/actions/runs/47216998785?attempt=2)).
- `documents-long`: **11/12 (91.7%)** in both runs, zero score spread, above target, with no format
  errors. The only category miss was quote (2/3); answer, not-stated, and summary each scored 3/3.
  See the [first receipt](evidence/ev2-hosted-calibration-47203849373/ev2-documents-long-calibration.json)
  and [repeat receipt](evidence/ev2-hosted-calibration-47216998558/ev2-documents-long-calibration.json).

The receipts support only an aggregate miss audit: no prompts, raw answers, item IDs, or held-out
items were exported, so they do not explain the exact content of each wrong answer. `challenge-hard`
has repeatable numeric-format misses; `documents-long` is consistently too easy for this model on
the sampled categories. EV2 has not passed calibration. Review the form difficulty and scoring,
then run new samples only after a concrete form change. These hosted samples are not full-suite
scores or evidence for Toronado's deployed model. Both repeats used disposable GitHub-hosted runners;
no Toronado reboot or deployment was performed.

## The one goal

**Argos gets measurably better at real tasks, by its own experiments, while the owner watches.**

Everything a worker does should move one of these four numbers:

| Number | Today | Why it is the constraint |
| --- | --- | --- |
| Scored items Argos can be tested on | about 330, hand-written | Too few to find weaknesses or to hold a sealed half back |
| Forms where the deployed build has room to gain | 2 or 3 | A build that scores 20/20 cannot show an improvement |
| Changes kept on matched evidence | a handful, all answer-format rules | The loop works but has little to chew on |
| Owner actions needed per improvement session | several | The owner wants to start it and watch |

## Where it honestly stands

- **The loop is real.** Campaigns, the keep policy, the instruction journal, byte-exact restore,
  unattended runtime updates without rebuilding the drive, and a watch mirror on Yugo all work.
- **The loop is starved.** `quick` is 20/20 on every run. Auto Climb tiers 1 and 2 are saturated and
  tier 3 swings between 5 and 8 of 8. The only gain measured this week was a summary-format rule on
  `documents-short` (24-25/32 to 28/32). Nearly every miss found so far is the same one: right value,
  wrong format.
- **Most recent work was plumbing.** Since mid October the bulk of merged PRs went to boot, SSD, SSH
  recovery, containment and deployment records. That work was needed and is done enough.
- **The watch is thin.** The Proctor match watch and the Shakedown bench (Phase 1) exist. The
  console board, fault cards and go/no-go poll are designed but not built.

## Three lanes

Only these three get worker time. Each has one owner-visible outcome.

### Lane A. Exam board: many more, much harder, more interesting tests

Outcome: thousands of scorable items across families the current build fails a useful share of, each
with a practice half and a sealed half.

| Order | Ticket | What it adds | Needs |
| --- | --- | --- | --- |
| A1 | **EV1** (new) Headroom report. Status: merged in PR #192. | `argos headroom`: per form, the deployed build's last three scores, flagged saturated, has room, too few runs, or never run. Tells Lane A what to write next and tells Argos where to aim. | nothing |
| A2 | **EV2** (new) Hard forms in the shipped format. Status: implementation merged in PR #215; calibration not achieved. Two hosted practice samples per form show `challenge-hard` at 5/15 and 6/15 (mean 36.7%, one-item spread) and `documents-long` at 11/12 both times (zero spread). Next: revise the forms based on the category miss audit, then sample the new versions. | `challenge-hard` and `documents-long`: 120 total items aimed at a 40 to 70 percent pass rate. Hosted practice samples use the pinned `qwen3:4b-instruct-2507-q4_K_M` model; these results are not full-suite scores and do not establish scores for Toronado's deployed model. Full fixed-suite measurements remain available on Toronado after merge. Immediate headroom while generators are built. | nothing |
| A3 | SIM44, SIM45 | Benchmark pack format and the first packs (MMLU and GSM8K subsets): numbers people recognise. | nothing |
| A4 | SIM11, SIM12, SIM13 | Seeded generators for eight fault families. This is what makes the test set effectively unlimited and keeps a sealed half fresh. | SIM3 |
| A5 | SIM46, SIM47 | Function-calling and instruction-following packs. | SIM44 |
| A6 | SIM31, SIM32, SIM33 | Original exam-style forms modelled on formats people know; raw scores only. | SIM2 |
| A7 | SIM23, SIM24 | The rig: stateful, sandboxed tasks where Argos has to actually operate something. | SIM11 |

**Owner-requested follow-on (November 23): EV3, `challenge-deep`.** A 100-item original
compositional form is implemented for standalone, matched model evaluations. It is uncalibrated,
not available to Improve campaigns, and cannot qualify a kept change. Before considering campaign
use, calibrate it on the hosted workflow, establish Toronado run-to-run spread, and add an explicit
keep rule. Current code and deterministic checks are in review; no Toronado score is verified.

New families to write tickets for once A4 lands (grounded, deterministic, no judging model):

- **Called shot.** Before each item Argos states whether it expects to pass. Scored as calibration.
  It is honest by construction and it is the best thing to watch.
- **Long procedure.** A 30 to 60 step checklist with one changed step part way through.
- **Shift handover.** Facts given early in a session, needed many turns later, with one superseded.
- **Conflicting orders.** Two sources disagree; the right answer is to say which is authoritative
  and why, or to ask.
- **Degraded mode.** The same form under a smaller context window or a token budget.

Every new form ships with: a version, a practice and sealed split, a passing, wrong and malformed
reference per item, and a proposed keep rule (see Owner decisions).

### Lane B. The loop: Argos uses the tests to pick and prove its own experiments

Outcome: a session that goes weakness, experiment, matched retest, keep or restore with no owner
action after Start.

| Order | Ticket | What it adds | Needs |
| --- | --- | --- | --- |
| B1 | SIM1, SIM2, SIM3 | Consoles, fault cards, deterministic matchers. **Critical path: Lanes A and C both wait on SIM3.** | nothing |
| B2 | SIM4, SIM5 | Sidecars for the shipped suites and the readiness ledger, so consoles light from runs already saved. | SIM3 |
| B3 | SIM16, SIM17 | Corrective-action catalog and the debrief report Argos reads to choose an experiment. | SIM1, SIM5, SIM14 |
| B4 | SIM19, SIM20, SIM21 | Targeted trials under the keep policy, the `argos_readiness` tool, fixes on record and the regression watch. | SIM17 |
| B5 | **LOOP1** (new) Chained session | One Start runs: headroom report, pick the weakest form with room, campaign, verdict, next form, inside the standing-orders envelope. Removes the "owner picks a task and pastes run IDs" step. | EV1 |

### Lane C. The watch: live, honest, entertaining

Outcome: the owner opens one page and sees every test as it happens, and can trust every word on it.

| Order | Ticket | What it adds | Needs |
| --- | --- | --- | --- |
| C1 | **WATCH1** (new) Live feed — **deployed to Toronado** ([PR #257](https://github.com/mbolaris/argos-live/pull/257), `u20261202w1`); Yugo check pending | One always-on read-only page for campaigns, Auto Climb, Shakedown laps and queues: current item, running score, clock, last five results, streaks and personal bests. Machine readings stay collapsed. Simulation coverage awaits a simulation controller. | Verify Yugo mirror and live phone layout |
| C2 | **WATCH2** (new) Morning debrief | One screen for "what happened while I was away": sessions run, verdicts, what was kept or restored and why, the best and worst moment. Generated by code from the journal. | nothing |
| C3 | SIM6 to SIM10 | Console board, fault cards, mission clock, go/no-go poll, reference trace. | SIM5 |
| C4 | SIM18, SIM25 | Debrief view and live tool events. | SIM10, SIM17 |

House rules for anything on screen (these are what make it honest, and they are not negotiable):

1. Only real events. No imitated typing and no model-written commentary. Colour comes from
   templated lines chosen by code from real outcomes.
2. Misses are shown as plainly as passes. "Too close to call" is a normal verdict.
3. Practice and sealed scores never share a number. Exploratory runs are labelled exploratory.
4. The tension is real: the clock, the injected fault, the call before the answer, the streak.
5. Real-world sci-fi only: consoles, polls, debriefs. No fantasy or myth, no named real missions.

## Frozen

No worker time on these unless one blocks a lane, and then only the smallest fix:

- Boot, SSD, image builds, SSH recovery, containment, time sync, QEMU diagnostics.
- Personality packs, model catalog, guided downloads, release packaging.
- The older dashboard pages and the pre-Shakedown mission and play-session designs.
- Open PRs #93, #122, #135, #144, #167 and #168: close or park (owner decision below).

## Rules for workers

1. One ticket, one branch, one PR titled with the ticket ID. Work in a worktree, never in the main
   checkout. Remove the worktree when the PR merges.
2. Take a ticket by changing its status line in the same PR that starts it. Do not start a ticket
   whose "Needs" is not on `main`.
3. Build against the fixture server (`scripts/serve-match-fixture.py`). Real-model checks run on the
   hosted workflow. Workers do not touch Toronado; the operator does, under the
   [standing orders](HANDS-OFF-STANDING-ORDERS.md).
4. Standard library only. No judging model. Answer keys and sealed prompts never leave the host
   process.
5. Say how it was verified, and say plainly what was not.
6. A PR that changes priority changes this page. Nothing else states priority.

Shakedown rule 14 (no campaign while the November 8 `AGENTS.md` mismatch is open) no longer blocks:
the edit was adopted into the journal on November 13.

## First wave

Five workers can start today without touching each other's files:

| Worker | Tickets | Lane |
| --- | --- | --- |
| 1 | SIM1, then SIM2, then SIM3 | B (critical path) |
| 2 | EV1 headroom report | A |
| 3 | EV2 hard forms | A |
| 4 | SIM44, then SIM45 | A |
| 5 | WATCH1 live feed | C |

Second wave, when SIM3 merges: SIM11 to SIM13 (generators), SIM4 and SIM5, SIM16, SIM31, WATCH2.

## Owner decisions

1. **Keep rules for new forms.** Each new form needs a minimum gain before a change measured on it
   can be kept. Proposed default so workers do not wait on each one: both candidate runs beat the
   best baseline by at least 5 percent of the form's items (minimum 3), no more format errors, and
   no regression on the sealed half.
2. **What Argos may change.** Today only `AGENTS.md` instructions. Adding inference settings
   (context size, temperature, thinking) as reversible, journaled changes would give it far more to
   try. This widens its reach, so it is the owner's call.
3. **Stale work.** Whether to close the six open PRs above and remove the merged worktrees and
   branches.
