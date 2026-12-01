# Mission-budget qualification and calibration — December 1, 2026

The 24-item mission-budget 1.0.0 form completed its standalone timing gate and
two measurement-only calibration campaigns. This is fixed-profile task
completion evidence for the stated suite, not a general capability claim or a
keep-policy change.

## Standalone qualification

Result `58546341cbbb209b9c1139e6eabc7105` completed 24/24 in 1,297.54 seconds.
Practice was 6/12 and held-out was 5/12. The saved result and selected-backend
receipt validated, and the reservation released normally. The earlier
`channels-02` parser error, `channels-04` timeout and `depth-01` incomplete
run did not recur. Their successful completion here does not prove that the
earlier timeout cause has been resolved.

## Four calibration runs

Both campaigns completed two evaluations each with unchanged instructions,
model, configuration, workspace and selected backend. Both host audits were
verified and ended `no_change_audited`.

| Campaign | Result ID | Elapsed seconds | Practice | Held-out |
| --- | --- | ---: | ---: | ---: |
| 1, run 1 | `1a2fa4009beb6d7f45b203a792102d3b` | 1,254.87 | 5/12 (41.7%) | 5/12 (41.7%) |
| 1, run 2 | `4b243dd36ace4d553999599666c835a8` | 1,317.66 | 6/12 (50.0%) | 5/12 (41.7%) |
| 2, run 1 | `59c034247fd94b6c2819b2dfd30b76de` | 1,299.13 | 5/12 (41.7%) | 4/12 (33.3%) |
| 2, run 2 | `34f70ad7d2a0f53375f558bd0b959de8` | 1,333.63 | 5/12 (41.7%) | 3/12 (25.0%) |

All four runs completed 24/24 in less than 1,500 seconds. Practice fell within
the required 40–80% range. Practice spread was 1 item and held-out spread was 2.
The calibration gate passed.

All four runs recorded backend binary SHA
`9d0122ced692888392aad21a1ec5fdcd1208333a75401fd3b5e0750f06c88713`,
configuration SHA
`d6d8531320ca51c2b75109a22d6492692b5ecdf886cc6845775a46cb4873e5d1`,
instruction SHA
`a361c58774c85c4f6b8129361ee8f224c7be03ee107db024f0911d5b320692ed` and
workspace SHA
`26491ce1077fa80c9ec1f59407fa8ab45d5e37c039ca84758b288a24275372ff`.
Every saved result passed host validation, including its inference-backend
receipt and any budget-exhausted no-answer evidence.

Across the 96 calibration items, the recorded outcomes were 38 passes, 47
verified budget-exhausted no-answers, 10 wrong answers and 1 format error.

## Persistent-miss audit

Nine items were missed in all four runs. Their prompt data and expected
fractions are in
[`mission-budget.json`](../../runtime/argoslive/data/ability/mission-budget.json).
The scorer requires the exact reduced fraction with the explicit key names in
each task prompt.

| Item | Expected fraction | Four-run outcome | Audit |
| --- | ---: | --- | --- |
| `depth-01` | 3/5 | 4 verified no-answers | Relay count, fixed-point count, iterate condition and image-size event are explicit. |
| `depth-02` | 630/1171 | 4 verified no-answers | Same contract with six relays, one fixed point and image size four. |
| `depth-03` | 16/121 | 4 verified no-answers | Same contract, with explicit held-out response keys. |
| `depth-04` | 18/67 | 4 verified no-answers | Same contract, with explicit held-out response keys. |
| `fuel-01` | 1132/161 | 4 verified no-answers | Transition weights, absorbing states, fuel timing and conditioning on eventual success are stated. |
| `fuel-02` | 235/31 | 4 verified no-answers | Same fully specified conditional Markov expectation. |
| `fuel-03` | 4096/357 | 4 verified no-answers | Same contract, with explicit held-out response keys. |
| `fuel-04` | 399/50 | 2 verified no-answers, 2 wrong answers | Same explicit contract; readable wrong answers are content misses. |
| `sampling-03` | 1323/2687 | 4 verified no-answers | Prior weights, bay contents, sampling, stopping, report selection and observed event are stated. |

The independent reference derivations in
[`test_mission_budget.py`](../../tests/test_mission_budget.py) use exhaustive
function enumeration for relay maps, exact conditional transition calculations
for fuel, and ordered-draw enumeration for sampling. The audited prompts state
all conditions and response shapes. The evidence validator distinguishes the
no-answers from timeouts, parser failures, malformed output and missing usage.
The audit passes, with scores and references unchanged.

## Keep-rule reachability

No keep rule was added. For an owner decision, applying the v7 practice-gain
formula to the observed maximum spread of 2 yields a minimum gain of
`max(3, 2 × 2 + 1) = 5` items. The best baseline practice result is 6/12, so a
candidate would need at least 11/12 practice. The v7 reachability check requires
`best baseline + minimum gain <= practice size - 2`; `6 + 5 <= 10` fails.

Therefore this form cannot reach that proposed gain threshold with the required
two-item margin. Mission-budget 1.0.0 remains measurement-only and ineligible
for keeps. Any future policy requires the owner's decision and should also guard
against held-out regression, increased format errors and increased verified
budget no-answers.
