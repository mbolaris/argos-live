# First fixed-budget timing attempt: evidence-adapter defect

The first production attempt of mission-budget 1.0.0, run
`6a47a9372d38043a57fee8bf8ac385fa`, stopped after eight scored items in
430.661 seconds. The partial score was 6/8, with two readable wrong held-out
channel answers and no malformed answers. It is a failed, incomplete result and
cannot establish timing, difficulty, repeatability or a capability baseline.

At depth-01 the CLI returned an incomplete turn, no visible final text, error-only
payloads, the exact generated session, expected Ollama/model identity, no abort,
and last/aggregate output of 4096. The evidence adapter rejected it because
`meta.replayInvalid` was true. The failed evaluation left a soft quarantine;
no subsequent evaluation or calibration campaign was started.

Inspection of the installed pinned OpenClaw 2026.11.3 bundle established that
`resolveReplayInvalidFlag` sets the session flag from incomplete-turn text:
it requires a fresh prompt boundary. That flag does not say the same-turn usage
counters or model identity are invalid. The adapter had confused these meanings.

The correction preserves the flag as a boolean in evidence schema version 2,
while retaining exact identity, incomplete-turn error kind, no-abort, no-visible
answer and exact-limit requirements. Every next task already uses a fresh session.
Malformed flags and unrelated error kinds still fail closed. Existing version 1
receipts remain readable; no saved outcome is rewritten. Suite questions, output
budget, host retries, configuration, instructions and keep policy remain unchanged.

The original failure diagnostics and result were preserved in a verified encrypted
forensic backup (5736 files), SHA-256
`91745e90930d61782b979bee215b9faf58f22f26f57329cdcc1830a663a3295d`.
A new full timing attempt remains necessary after a separately approved fix merge,
green merged-main checks, deployment and health verification.
