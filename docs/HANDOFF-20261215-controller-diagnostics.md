# Campaign controller diagnostics

Branch: `codex/campaign-controller-diagnostics-20261215`, based on main `b222512`.

The quick health attempt ended with `campaign-internal-error` before any round was recorded.
The private campaign failure log was not updated during that attempt. The controller catches
exceptions outside the service's existing logging handler, so the public status alone cannot
identify the cause. Toronado was restored to the verified baseline and is ready and idle.

`runtime/argoslive/proctor_campaign.py` now writes an owner-only diagnostic for controller
and recovery exceptions. It records the stage, exception class, timestamp and nearest package
source location. It omits exception messages, arguments, source lines and local variables.
The public failure code and recovery behavior remain unchanged.

Next: review the change and obtain the required checks before any deployment. On a subsequent
approved health attempt, inspect `campaign-controller-diagnostic.log` on Toronado to locate
the failing code. The cause of the previous failure remains unknown.
