# Qwen tool-free parser: offline fix and rollout boundary

Controlled mission-budget qualification b6a8151de45a1acf30a3efbee05ebf82 stopped
on channels-02 after 5/24 items. Private CLI evidence contained a line-4 XML
syntax error (`function` closed by `parameter`), four assistant turns and no
usable token counters. The budget verifier correctly rejected it. Toronado was
recovered using the installed verified soft-reset; no reboot was needed.

A read-only `/api/show` identifies the unchanged model's parser as `qwen3.5`
and architecture as `qwen35`. Ollama 0.40.12 creates that parser even without
registered tools. Qwen35Parser delegates text to Qwen3CoderParser, whose XML
error aborts the response before terminal metrics. This is consistent with the
recorded failure; no raw model-output fixture is claimed. A synthetic fixture
reproduces the exact line-4 error in the actual pinned Go package without models.

Sources: [pinned parser](https://github.com/ollama/ollama/blob/v0.40.12/model/parsers/qwen35.go),
[request handling](https://github.com/ollama/ollama/blob/v0.40.12/server/routes.go),
[related upstream report](https://github.com/ollama/ollama/issues/14986).
The reproducer fixes the source commit and archive SHA256.

## Patch

For Qwen35 content events only, an empty tool roster passes text through without
XML tool parsing. Its thinking state machine still runs. Valid and malformed
markup remain literal text; no executable tool call is synthesized. Registered
tools retain the existing validation. The shared Coder parser is unchanged.

Two upstream handler fixtures reflect that distinction: the chat parse-error
control registers a real tool, while tool-free generate expects success.
Existing parser tests remain intact. Model weights, prompts, generation limits,
retries, scoring, token verification and quarantine rules are unchanged.

## Reproduce

With Go 1.26.10, use a new output directory:

    python scripts/check-ollama-tool-free.py --work-dir work/parser-review

The script verifies the source archive, adds synthetic regressions, requires the
original XML failure, applies the patch, then runs the complete parser package.
Local Windows validation produced 1,346 test/subtest/fuzz-seed pass events.

Native Linux CI also runs the full server package. Synthetic runner output goes
through real streamed/nonstreamed HTTP handlers: thinking stays separate, markup
stays literal, terminal counts survive, and the request retains its 4,096 cap.
These synthetic counts are not Toronado measurement evidence. CI attempts a
native CGO review build with version `0.40.12-argos-tool-free1` and a SHA256 receipt.
A CGO-disabled cross-build does not qualify as backend validation.
The executable smoke check starts that binary on an isolated loopback port with
an empty private model store, verifies its version and empty `/api/tags` and
`/api/ps` responses, then drains its process group. It requests no inference.

## Deployment is separate

This PR does not install or select a backend, change the runtime pin, or start a
Toronado test. The installed runtime accepts exactly 0.40.12 and will refuse the
fork version. A reviewed rollout must coordinate the artifact hash, explicit
runtime pin, snapshots/rollback, native payload compatibility and an approved
bounded test. Retain the fork's distinct version. Source-patch merge approval
does not authorize deployment or recovery. Calibration remains held.
