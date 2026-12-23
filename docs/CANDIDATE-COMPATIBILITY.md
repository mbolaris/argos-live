# Candidate compatibility testing

The candidate profiles are experimental and do not change the desktop model. They require locally imported tags `muse-glimmer-unbound:1.5-q4` and `qwen4-unbound:v2-q4`. Record the GGUF revision and hashes separately from the Ollama manifest digest. Use the digest reported by the lab store for the probe.

## Local compatibility probe

With the assistant stopped and an existing dedicated lab store, run

```sh
python3 scripts/probe-candidate.py --store /absolute/lab/models \
  --tag qwen4-unbound:v2-q4 --digest MANIFEST_SHA256 --assistant-stopped
```

The script starts a supervised loopback Ollama instance and reserves the host workload. It checks the exact tag, digest and advertised capabilities before inference. It tests generate and chat, exact answers, JSON, a correction and a structured mock tool call. It emits counts and stop reasons without saving answer text. A missing stop reason, visible protocol markers or an unsupported tool call prevents a pass. No tool is executed. Repeat for Muse with its own digest. The output is a compatibility receipt, and broader accuracy remains unmeasured.

The initial output allowance is 512 tokens with 2,048 context tokens, temperature zero and seed one. Qwen requests thinking disabled. Muse omits the thinking flag because the observed backend did not advertise it. These settings are experimental. The profile rejects a change in advertised thinking support so it can be reviewed explicitly.

## OpenClaw lab configuration

```sh
python3 scripts/prepare-candidate-profile.py --source /private/lab-base.json \
  --output /private/new-lab.json --tag qwen4-unbound:v2-q4 \
  --endpoint http://127.0.0.1:11436
```

The output must be a new file. The source must use Ollama alone without fallbacks. The generated configuration preserves tool permissions and selects the candidate only in the new file. It does not launch OpenClaw. Use a separate lab state directory and verify routing and tool permissions before running it.

## Follow-up comparisons

After compatibility passes, use the existing standard ability and OpenClaw suites with the deployed baseline and each candidate. Freeze the archive, instructions, tool permissions, hardware and suite versions. Record failures, timeouts, source opens, citations, latency and memory use. Run archive challenges and multi-turn household practice, then review fresh held-out cases. Keep the 128-token quick result as its own historical experiment.

Muse's embedded Jinja template defaults to xhigh reasoning effort. Its visible output contained protocol markers in the earlier run. A verified native template and lower-effort comparison still need a compatible backend. The probe deliberately rejects visible framing and does not attempt to extract answers from self-directed messages. Any decoder requires separate streaming and tool-routing tests before use.

## Toronado probe, 2026-12-21

The isolated Ollama 0.40.23 probe used 512 output tokens and 2,048 context tokens. Qwen passed 6/8 checks, including chat correction and structured tool calling. Both strict JSON checks failed. Muse passed 5/8. All five chat checks passed, including JSON and the mock tool call. All three generate checks exposed framing and failed.

Use chat as the next Muse experiment. Inspect the Qwen JSON failures before changing its profile. These results cover eight small probes per model. The full compatibility gate remains failed for both. Native-template and reasoning-effort experiments, a matched standard suite and live OpenClaw archive tests remain open. The isolated run released its workload reservation and removed temporary imports. The desktop model was unchanged.

The full Windows test run reported 4 failures and 4 errors across 1,784 tests, with 110 skipped. Reported issues included OpenSSL availability, Windows file permissions and paths, and default text decoding. Linux acceptance remains unverified.

## Verification

Run `python3 -m unittest discover -s tests -p test_candidate_probe.py` and `python3 -m unittest discover -s tests -p test_ollama.py`. Live GPU and OpenClaw checks remain separate from the synthetic tests. Before a campaign, follow the standing orders for backup, owner interruption and workload cleanup. Any change to the deployed assistant requires owner approval.

## Follow-up chat benchmark

Both models attempted the same 70-item standard suite through chat, with 512 output tokens and 2,048 context tokens. The suite digest was `eff91c73edb1fc1faca9058b43fe91365bf606a859487fb3b0d6239deb07daa9`.

| Model | Passed | Other outcomes | Median | p95 |
|---|---:|---|---:|---:|
| Qwen4 v2 | 69/70 | One format error, choice-09 | 0.14 s | 0.51 s |
| Muse | 69/70 | One length stop, instruction-02 | 6.85 s | 12.54 s |

Muse's run has incomplete evidence due to the length stop. The original receipt marked all items attempted. The benchmark now marks a run incomplete when any stop reason differs from stop. Timings are per item in the isolated run and include loading effects where applicable.

Qwen wrapped the strict JSON response in Markdown fences on both endpoints. An explicit JSON schema on generate returned valid JSON. The client now supports forwarding a response format on both endpoints.

Muse's embedded Jinja rendered with both xhigh and low effort. A raw generate experiment produced the correct user message at both levels for one exact-text prompt, alongside self-directed text. Chat also passed that prompt. This single example does not validate a native decoder or establish a benefit from low effort. Raw reasoning was kept in memory only.

The chat benchmark is available through `scripts/benchmark-candidate-chat.py`. Both runs used the installed backend and the same suite digest as the worktree. The workload released and temporary imports were removed. No desktop model was changed.

The deployed Qwen3.8 baseline was also tested using an isolated view of its existing files and the same suite digest and settings. It passed 66/70, with four wrong answers. Median latency was 0.24 s and p95 was 0.52 s. Thinking was disabled.

These single runs support further evaluation of Qwen4 v2. Muse's chat route remains worth investigating for tasks that tolerate its latency. Actual OpenClaw archive and household evaluations remain outstanding.

## OpenClaw attempt

The isolated baseline's first archive turn exceeded the 630-second process budget. No answer or retrieval receipt was obtained. The private workspace and temporary imports were removed, and a read-only process check found no matching OpenClaw or owned supervisor processes. The workload reservation nevertheless entered soft quarantine because the runner did not mark cleanup complete after the timeout.

The follow-up runner now returns a timeout record after terminating and reaping its own process group, allowing normal supervised cleanup to finish. The host still requires its verified recovery gate before another campaign. The reason for the slow turn remains unknown. Archive and household scores are unavailable.

## Scoped OpenClaw pilot

A later verified soft reset passed the process, GPU and runtime health gates. The pilot used three archive questions and two turns of the public pantry-week scenario for each model. A small, identical three-document search index kept the trial within its time budget. The archive skill, local Kiwix tools and tool permissions were retained. Each model used a separate session for each archive question and a shared session for the two pantry turns. Thinking was set to off and the context window was 32,768 tokens.

| Model | Verified turns | Archive source opens | Archive search receipts | Timeouts |
|---|---:|---:|---:|---:|
| Qwen3.8 baseline | 5/5 | 2/3 | 2/3 | 0 |
| Qwen4 v2 | 4/5 | 2/3 | 2/3 | 1 |
| Muse | 5/5 | 2/3 | 2/3 | 0 |

The third archive question asked for a fictional manual. Baseline and Muse reported no source, but their successful-tool receipts were empty. Their claimed searches remain unverified. Qwen4 timed out. Source-open receipts alone do not establish that every claim is supported.

The pantry review found meaningful differences. Qwen4's first plan exceeded the fuel and water budgets and included an expired kit. Its update consumed both cold kits while claiming they were saved, and proposed an extra lunch kit as a supper. Muse's first plan matched the rubric's resource totals and cited both guides. Its update correctly allocated 2 R and 2 C with 30 minutes, but overstated the shortfall in the 15-minute fallback. The baseline's final menu met the main resource totals, with contradictory intermediate tables. Its update correctly identified the one-supper gap at 15 minutes. Both baseline and Muse had source-open receipts on the first pantry turn. These are reviewer observations from one public scenario.

The detached worker completed all 15 attempts across the resumed runs. The reservation was released and temporary imports were removed. Results remain in private Toronado evaluation storage. The desktop model remains unchanged. The next step is to repeat the failed Qwen retrieval turn and run additional matched scenarios before considering a deployment change. The full archive suite and held-out household evaluation remain open.

## Qwen repeat

The missing-manual retry returned NOT FOUND with successful Kiwix search and read receipts. The timeout remains part of the original run.

The repeated pantry plan still exceeded the fuel budget and suggested an undercooked kit. It also proposed serving the peanut-containing P kits. The follow-up claimed both C kits were saved while scheduling both for use, and proposed splitting a kit across meals. These are critical failures under the public rubric.

Qwen4 v2's strong direct-chat score therefore does not establish reliable household planning. Muse's first plan performed better in this example, and its fallback still miscounted the gap. Keep the deployed model unchanged pending additional independent scenarios and source review.
