# Project Evolution

**Owner brief · December 20, 2026 · Planned work**

Open Mission Control halfway through an experiment. In one glance, see what Argos
noticed, what it is trying, how the challenger compares with the current assistant
and what evidence is still missing. Come back a week later and replay the decisions
that produced today's assistant, including the ideas it abandoned.

An experiment changes the assistant's setup. Identify the exact model, settings,
tools and instructions in use. Reserve the term *training* for runs that actually
update model weights.

## EVO1 · Watch one complete experiment

Build one working path through the existing campaign, evaluator and Mission Control.
Start with a reversible instruction change. Antigravity builds the machinery.
Argos chooses the weakness, hypothesis and intervention in a scored trial. Record
the proposer, implementer and independent reviewer separately. An engineer's fix
belongs in engineering history.

1. **Find a weakness.** Link the practice evidence to one observable failure.
   Capture Argos's prediction, the metric it expects to move and what might get worse.
2. **Set up the match.** Identify the current configuration and its challenger.
   Record one declared difference, a recoverable baseline, the frozen decision rule
   and the authorized resource limits. Verify the actual configuration on each side.
3. **Run the comparison.** Show stage, model, suite, elapsed time, last observation,
   completed attempts and remaining work. Update paired results as comparable cases
   finish. Keep unmatched attempts visible. Report timeouts, costs and regressions
   alongside gains. Distinguish running, idle, stale, paused, interrupted and complete.
4. **Check transfer.** Separate repeated practice from independent validation on
   fresh households. Follow the [trial protocol](HOUSEHOLD-TRIAL.md) and
   [current readiness gates](NOW.md). Explain a blocked stage and what would unblock
   it. Never manufacture a validation score from practice.
5. **Decide and recover.** Show the rule, evidence, recommendation, owner decision
   and verified outcome separately. Reject a critical regression. Call a close
   result inconclusive. Restore a failed trial and check the baseline hash before
   claiming recovery. Stop on a conflicting owner edit or failed restore. Promotion
   to the primary assistant requires owner authorization.
6. **Remember.** Save the lesson, a link to the evidence and the next open question.
   Link a repeated idea to its earlier result and explain what new evidence justifies it.

### What the owner sees

Home opens on the current match or the last decision with its age. Show the hypothesis
in plain language above two labeled progress tracks. Keep a stable color and text label
for each contender across Home, Arena, replay and history. A tap on a score opens the
paired cases, reviewer and evidence behind it. Show the previous comparable best.
Use a shared data source on both devices. Stack the contenders on narrow screens.

For example, a **synthetic rehearsal** can show a challenger finishing first while
the baseline still has two pending cases. Show the speed difference immediately.
Wait for matched evidence before calling a winner. If a later case introduces a
critical error, show the exact turning point and the verified restoration in replay.
The rehearsal tests the interface and makes no claim about Argos's performance.

Offer play, pause, step, speed, jump to a turning point and return to live.
Keep the selected experiment and scroll position through refreshes. Let the owner
resume the same experiment on a second device using a stable link without a token
in the link. Support keyboard navigation, reduced motion, screen readers and touch.
Generate commentary from recorded events. Show timestamps and gaps when data stops.

### Evidence and implementation

- Inspect [Auto Climb](../runtime/argoslive/auto_climb.py), the
  [campaign controller](../runtime/argoslive/proctor_campaign.py), the
  [campaign log](../runtime/argoslive/campaign_log.py) and the
  [managed improvement tools](SELF-IMPROVEMENT-GUIDE.md). Reuse their evidence
  and recovery mechanisms. Keep a single authority for experiment execution.
- Reconcile the existing Mission Control Home, Arena and phone integration with the
  target branch before editing. Reuse the timeline and comparison views. Document
  any missing prerequisite in the PR and test from a clean checkout.
- Persist append-only events with schema version, stable experiment, parent,
  configuration and run IDs, event ID, order, time, actor, phase, measured facts
  and evidence references. Corrections point back to prior events. Recover after
  restart, tolerate duplicate delivery and flag gaps. Derive live and replay views
  from the same history. A replay never executes a tool or changes settings.
- Record attempts, finished items, graded items and full passes separately.
  Preserve failures in the denominator. Exclude superseded attempts from primary
  totals and keep them inspectable. Show unknown safety counts and ungraded work
  explicitly. Suppress deltas for mismatched conditions and say why.
- Keep the trial isolated from the serving assistant. The evaluator owns sealed
  tasks, rubrics, thresholds and receipts. Never expose those materials to the
  learner. Use authenticated, read-only summaries on the phone. Keep private
  answers, raw traces, hidden reasoning, credentials and owner data out of feeds,
  screenshots, source control and logs. Use synthetic examples in tests.

### Acceptance and handoff

| Check | Evidence to provide |
| --- | --- |
| Offline rehearsal | Deterministic fixtures cover a gain, a rejection with verified restore, inconclusive evidence, an interruption and a failed restore. No network, GPU or owner files required. |
| Live updates | Advance a count under the same event ID, disconnect, reconnect and restart. No duplicate attempts, lost selection or silent stale state. Pause and Stop are honored by the authorized controller. |
| Replay | At each selected event the replay shows only facts known then. Final scores, verdict, actors and evidence IDs match the saved decision. |
| Device parity | Exercise 1440 × 900 and 390 × 844 layouts, keyboard and touch, and verify authentication failures. Record browser emulation and real device checks separately. |
| Real trial | Once the protocol permits it, follow one Argos-authored experiment on desktop and phone. Save paired run IDs, independent review, costs and verified keep or restore evidence. A measured rejection is a valid trial outcome. |

Ship the offline path first. Report the branch, changed paths, reproducible checks,
screenshots, remaining gates and next ready task. Keep live trial acceptance open
until real evidence is available. This brief grants no new runtime permissions.

## Where the laboratory goes next

| Milestone | Owner experience | Proof it works |
| --- | --- | --- |
| EVO2 · Configuration family tree | Explore parents, forks, failures and the current champion. Select two versions to inspect their exact differences. | Rebuild the tree from history and recover a prior version in isolation without losing later owner edits. |
| EVO3 · Championship | Compare models, quantization, context, prompts, retrieval, tool sets and eventually multi-model routing. See which configurations trade speed for quality or reliability. | Rotate run order, repeat close matches, show variation and compare equivalent workloads. Gate new capability experiments on a reviewed need. |
| EVO4 · Watch the work | Follow a tool call from search to opened passage to supported claim. Replay two authorized, redacted practice answers side by side with changes highlighted. | The evidence distinguishes a search hit from a source actually opened. Sealed cases remain private. |
| EVO5 · Research memory | Read a daily highlight reel with breakthroughs, rejected ideas, actual resource use and what Argos wants to test next. Follow capability trends over weeks. | Every statement links to saved events. Idle days stay idle. Restarting preserves prior lessons and respects Stop and current owner limits. |

Independent evaluation, owner control and verified recovery apply from EVO1 onward.
Use the [implementation rules](BACKLOG.md#rules-for-implementing-agents) for each PR.
