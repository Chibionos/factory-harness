# Control plane

A privacy review is holding up data exports. Pause that scenario and let the checkout work continue.

![A pause on data exports blocks new export work while card payments can continue.](../assets/control.svg)

Operator tools connect with the Architect role. Start with `control/status`, pick the narrowest scope and record a reason. When the review ends, call `control/resume` with the same scope and target.

[Protocol](../RFC.md) · [Detailed diagram](diagram.svg) · [Check handoffs](../lifecycle/)

## Pausing

`control/pause` stops new work in a **scope**. `control/resume` lifts it.

| Scope | `target` | What stops |
|---|---|---|
| `factory` | — | Everything: no leases, no moves across handoffs. |
| `stage` | `triage`, `execute`, `validate`, `release`, `review` | Claims from that queue. |
| `component` | a component ID or name | That component's claims. |
| `scenario` | a scenario ID | Work on that scenario at every stage. |
| `handoff` | one of the eight handoffs | Moves across that handoff; they wait and replay on resume. |

```json
{ "jsonrpc": "2.0", "id": 7, "method": "control/pause",
  "params": { "scope": "scenario", "target": "SCN-ACCOUNT-EXPORT-DATA", "reason": "Data protection review", "drain": true } }
```

- `drain: true` (default) lets leases already held finish. `drain: false` revokes them at once, and the work goes back to its queue.
- While paused, `work/claim` in scope fails with `paused`, and moves across handoffs in scope are deferred, not lost.
- Finders MAY keep publishing findings while paused, so nothing observed is lost.
- Turning a flag **off** MUST always go through, paused or not. It is the safety valve.
- Every pause and resume writes a `control_changed` event and sends `notifications/control` to every session.

Pausing the release stage is possible but works against the forward-only train. Prefer turning one feature's flag off over pausing releases.

The optional [budgets profile](budgets.md) adds `environment` and `change` scopes, and pauses that the server makes and lifts for a budget.

## Check the pause

Call `control/status` and check the target in the active pauses. A claim for the paused export should return `paused`. A checkout claim outside that scope can still proceed. After resume, look for the corresponding `control_changed` event before retrying.

## Routing

By default any component of the right role may claim any item in its queue. A server SHOULD narrow that using declared capabilities (for example, an executor only gets task kinds it declared). A factory MAY add routing rules in its configuration:

```yaml
routing:
  - stage: execute
    when: { risk_tags_any: [payments] }
    to: [payments-executor]          # component names
```

Routing rules MUST NOT send a result to the component that produced it for validation. (Routing rules are optional and not implemented in the reference server.)

## Policies

Policies are part of the factory configuration. The server publishes the ones components need in `server_capabilities.policies` at initialization, and all of them through `control/policy`.

| Policy | Default | Meaning |
|---|---|---|
| `lease_ttl_seconds` | 300 | How long a lease lasts without renewal. |
| `max_attempts` | 3 | Attempts per task before it fails. A task MAY set its own. |
| `session_timeout_seconds` | 90 | Silence after which a session expires. |
| `observation_window_hours` | 72 | How long a released task is watched before it closes. |
| `ranking_policy` | `fp/default-impact-v1` | Triage's ranking formula. |
| `release_train.cadence_hours` | 8 | How often a train leaves. |
| `flags.auto_disable` | — | Rules under which the architect may turn a flag off by itself, e.g. `{metric: regressions, limit: 1, severity_at_least: major}` or `{metric: break_rate, limit: 0.5}`. |
| `break_rate_alert` | `{limit: 0.25, window_releases: 8}` | When the rollup marks a scenario as breaking too often. |
| `wip_limits` | none | Most leases held at once per stage. |
| `freeze_windows` | none | Times when release claims are refused (for example, a holiday). Use sparingly: the train is meant to keep moving. |
| `budgets` | none | Spending limits on agent and environment use. Defined only by the optional [budgets profile](budgets.md) (`factory-budgets/1`). Without it, only an empty object is allowed. |

Gate policy is described in [gates/](../gates/README.md).

## Status

`control/status` returns the active pauses, the size of each queue, the live sessions by role, and open gate requests. Operator consoles SHOULD show this alongside the architect's rollup.

## Audit

Each control record names the caller, scope and reason. A factory MUST NOT offer a way to change state that bypasses the ledger.
