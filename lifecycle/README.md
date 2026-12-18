# Lifecycle and handoffs

Before release, a failed check can send the same task back for another attempt. After release, a regression gets a new task. That distinction keeps the original release history intact.

![Validation failure can retry within the attempt limit. A production regression creates a linked task.](../assets/lifecycle.svg)

Components publish records. The server owns state, writes an event for each move and MUST reject an illegal transition with `invalid_transition`. A gate can hold a move until the right reviewer clears it.

[Protocol](../RFC.md) · [Detailed diagram](diagram.svg) · [Inspect the gates](../gates/)

## Read one trace

Follow a single `task_id` in the [demo](../reference/). Look for the server’s `state_changed` events, then inspect the record that caused each move. The first checkout task reaches `closed` and later `regressed`. The second task has its own ID and a `regression_of` link back to the first.

## Findings

| State | Meaning | Leaves when |
|---|---|---|
| `new` | Published by a finder, waiting in the `triage` queue. | Triage publishes a `triage_decision`. |
| `triaged` | Decided. The outcome is on the triage decision. | Terminal. |
| `awaiting_gate` | Held at the `intake` handoff by a gate. | The gate approves (to `new`) or rejects. |

Triage outcomes: `accepted` (a new task was made), `attached` (joined an open task), `duplicate`, `rejected`, `deferred` (with `defer_until`), `unmapped` (no scenario fits; goes to the architect as a spec gap).

## Tasks

| State | Meaning | Next |
|---|---|---|
| `ready` | Waiting in the `execute` queue. | `executing` on claim. |
| `executing` | Leased by an executor. | `submitted` on a result with outcome `submitted`; `blocked` on `needs_input`; `changes_requested` on `cannot_complete`; back to `ready` on lease expiry. |
| `submitted` | Waiting in the `validate` queue. | `validating` on claim. |
| `validating` | Leased by a validator. | `validated` on `pass`; `changes_requested` on `fail` or `inconclusive`. |
| `validated` | Passed validation. | `releasable` after the `verdict` and `release` handoffs. |
| `releasable` | Waiting in the `release` queue for the next train. | `releasing` on claim. |
| `releasing` | Leased by a finisher. | `released` on a release with status `released`; back to `releasable` on `failed`. |
| `released` | Live behind its flag. Observation window running. | `closed` when the window ends healthy; `regressed` on regression or incident feedback. |
| `closed` | Done and healthy. | `regressed` if a later regression is traced to its release. |
| `regressed` | Its release broke something. **Terminal.** | — The fix is a new task linked `regression_of`. |
| `changes_requested` | Validation or a gate asked for changes. | `ready` with `attempt + 1`, or `failed` when `max_attempts` is used up. |
| `blocked` | The executor needs input it can't get; the question is on the result. | Open: how the answer is supplied is not yet specified. A factory SHOULD surface blocked tasks in the architect's report. |
| `awaiting_gate` | Held at a handoff. The server remembers the intended next state. | That state on approve; `changes_requested` on `request_changes`; per the gate's `on_reject` on reject. |
| `cancelled`, `failed` | Stopped. Terminal. | — |

### Forward only

There is **no rollback state and no rollback transition**. A factory MUST NOT revert a released change as a protocol action. When a released change causes harm:

1. a finder or the architect publishes `feedback` of kind `regression` or `incident`, linked to a new finding;
2. the server moves the task to `regressed`;
3. the architect MAY turn the scenario's flag off ([finishers/](../finishers/README.md#feature-flags)), which hides the change without stopping the train;
4. the new finding flows through triage as a fix task linked `regression_of`, and ships on a later train. Re-enabling the flag is a separate action subject to its own gate.

## Handoffs

A handoff is where work passes from one stage to the next. Gates attach here ([gates/](../gates/README.md)).

| Handoff | From → to | Enforced by |
|---|---|---|
| `intake` | finding → triage queue | server |
| `dispatch` | new task → `ready` | server |
| `submission` | result → validate queue | server |
| `verdict` | passing validation → accepted | server |
| `release` | accepted → `releasable` | server |
| `publish` | finisher → people outside the factory | the finisher calls `gates/check` |
| `flag_flip` | a flag changes state | server, on each `flag_change` |
| `spec_change` | a proposed change → the spec | server |

When a move crosses a handoff and a gate's policy matches, the server MUST put the subject in `awaiting_gate` instead, emit `notifications/gate/requested`, and continue only on the gate's decision.

## Pausing

When a scope is paused ([control-plane/](../control-plane/README.md)), the server MUST NOT hand out leases in that scope and MUST defer moves across handoffs in it until it resumes. Turning a flag off MUST still go through while paused.
