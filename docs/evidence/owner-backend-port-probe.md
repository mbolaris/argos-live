# Owner backend setup probe

The temporary fork acceptance af1121d9d67506fbe11b16b3af1e3f64 failed during setup
after 0.975 seconds. Its generation-1070 launch journal contained no child launch
or registered process, and neither fork log existed. No fork server or model
turn started. The canonical verified recovery passed all three gates, and the
original chat was restored on the same boot.

The operator harness used a plain loopback bind, omitting SO_REUSEADDR from the
installed owned_ollama startup check. Linux can reject that bind while a stopped
server's TCP connections remain in TIME_WAIT. The harness also retained only
`OSError`, losing its errno. TIME_WAIT is therefore a demonstrated harness flaw
and a plausible explanation, not a proven diagnosis of that recorded failure.

The reviewed owner helper now reuses TIME_WAIT while still refusing a live
listener. It never enables SO_REUSEPORT. Disposable Linux CI reproduces the old
plain-bind failure, accepts the corrected probe, and proves a live listener stays
exclusive and usable. Structured setup evidence retains only an allowlisted
phase and bounded numeric errno; exception text and filenames stay private.

This adds operator tooling and tests only. It does not install a runtime, change
backend selection or pins, run an evaluation, release a reservation, or reset a
counter. A future private harness must embed the merged helper and record its
source hash, use a new one-shot receipt, preserve phase/errno, and obtain approval
before retrying the acceptance.

After the approved recovery, the consecutive reset count is two, the configured
limit. Do not change that file or attempt another recovery at the limit. Before
any new fork attempt, an owner-authorized normal complete quick evaluation must
validate and persist through the ordinary runtime and legitimately restore the
allowance. Verify the resulting counter; startup readiness and private subset
tests do not replenish it. If that baseline fails, stop instead of retrying a
reset. No reboot or new evaluation is authorized by this tooling change.
