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
| `environment` | an environment name, such as `payments-sandbox` | Runs that act on that environment. |
| `change` | a change, such as a pull request URL | Runs about that change. |

```json
{ "jsonrpc": "2.0", "id": 7, "method": "control/pause",
  "params": { "scope": "scenario", "target": "SCN-ACCOUNT-EXPORT-DATA", "reason": "Data protection review", "drain": true } }
```

- `drain: true` (default) lets leases already held finish. `drain: false` revokes them at once, and the work goes back to its queue.
- While paused, `work/claim` in scope fails with `paused`, and moves across handoffs in scope are deferred, not lost.
- Finders MAY keep publishing findings while paused, so nothing observed is lost.
- Turning a flag **off** MUST always go through, paused or not. It is the safety valve.
- Every pause and resume writes a `control_changed` event and sends `notifications/control` to every session.
- `environment` and `change` pauses act on [`budgets/reserve`](#budgets), so they stop runs only on hosts that reserve.
- A pause the server makes for a budget has reason `budget:<id>` and resumes by itself. See [Budgets](#budgets).

Pausing the release stage is possible but works against the forward-only train. Prefer turning one feature's flag off over pausing releases.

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
| `budgets` | none | Spending limits on agent and environment use. See [Budgets](#budgets). |

Gate policy is described in [gates/](../gates/README.md).

## Budgets

The nightly exploratory finder pays for its own model calls. It also makes test charges in the payment sandbox while it checks `SCN-CHECKOUT-PAY-CARD`. Budgets cap both. A run that does not fit is paused or held for a person, never skipped silently.

| Kind | Counts | Units | Reported in plugin output as |
|---|---|---|---|
| `agent` | The factory's own model use. | `tokens` (the sum of `usage.tokens`), `cost_usd` | `usage` |
| `environment` | Side effects a run causes in the system under test: paid model calls the product makes, test charges, documents processed, resources created. | Namespaced, such as `example.com/test_charges` | `usage.environment` |

A plugin's manifest lists the environment units it may consume in `consumes.environment`. A plugin that lists none is never checked against environment budgets. A run can draw on both kinds. Each budget is checked on its own.

Budgets are keyed by ID in `policies.budgets`, or in a composition's `budgets`. Schema: [`composition.schema.json#/$defs/budget`](../schema/2026-12-17/composition.schema.json).

```yaml
budgets:
  sandbox-charges-per-change:
    kind: environment
    unit: example.com/test_charges
    limit: 40
    scope: change
    on_exceed: escalate
    escalate: { reviewers: [release-manager@example.com], quorum: 1, timeout_hours: 8, on_timeout: reject }
```

| Field | Meaning |
|---|---|
| `kind`, `unit`, `limit` | What is counted and how much may be spent. |
| `scope`, `target` | Which runs count, as in the table below. |
| `period` | `day`, `week` or `month` in UTC. The amount spent resets at the start of each period. Absent: it never resets. Not allowed for `change` and `run`. |
| `on_exceed` | `pause` or `escalate`. |
| `escalate` | `reviewers`, `quorum`, `timeout_hours`, and `on_timeout` (`hold` or `reject`, default `reject`), as for a gate. |

| `scope` | `target` | Counts | Pauses |
|---|---|---|---|
| `factory` | — | Every run. | `component`, for each component the budget applies to. |
| `environment` | an environment name | Runs of components whose composition `environment` is the target. | `environment` |
| `component` | a component name | That component's runs. | `component` |
| `change` | optional component | Runs about one change, each change counted on its own. | `change` |
| `run` | optional component | Each run on its own. | `component`, for the run's component. |

A run MUST fit every budget that applies to it. The tightest remaining amount wins.

### Reserve, then settle

1. Before a run, and before it claims the run's work, the host calls `budgets/reserve`. It names the component, the environment, and the change, if any. Its estimate is the manifest's `consumes.estimate`, else the plugin's average reported usage from the ledger, else zero. The estimate MUST list every environment unit the manifest declares and no other.
2. The server checks the estimate against every budget that applies. What is spent and reserved in the current period, plus the estimate, MUST NOT pass the limit. If every budget fits, the server writes `budget_reserved` and returns the `reservation_id` and `remaining`, the tightest remaining amount per unit.
3. The host passes `remaining` to the plugin as `budget.remaining`. The plugin SHOULD stop within it.
4. After the run, whether or not it succeeded, the host calls `budgets/settle` with the reported usage. Usage replaces the reservation. A run that reported none keeps its reservation as spent. The server writes `budget_spent`, and `budget_exceeded` with `overrun: true` for each budget the usage passed.

A plugin that cannot finish within its budget SHOULD stop and exit non-zero with the reason on standard error. A host that can meter a run while it works MAY stop it at the cap. A run stopped at its cap, or whose reported usage passes a `run` budget, is a failed run. The host publishes nothing and releases any lease with reason `budget:<id>`. The budget's `on_exceed` applies before the retry. An overrun of any other budget does not fail the run; its `on_exceed` applies to the next run.

### When a run does not fit

The server refuses the reservation with `over_budget`, writes `budget_exceeded`, and applies the budget's `on_exceed`. No cheaper plan runs instead.

- **`pause`**: the server pauses the scope in the table above, with reason `budget:<id>`, like any other pause. It resumes the scope by itself at the start of the budget's next period, or when a configuration change raises the limit above what is spent. A person MAY resume it earlier with `control/resume`. The next reservation is checked again.
- **`escalate`**: the server holds the run for the budget's reviewers. See [budget holds](../gates/README.md#budget-holds). On approval, one run may go over that budget. On rejection or a rejecting timeout, the server pauses as for `pause`.

A server that enforces budgets MUST list `budgets` in `server_capabilities.policies`. A host whose server does so MUST reserve before and settle after every plugin run. The observer can sum `budget_spent` events by component, change and scenario. The reference server does not enforce budgets.

## Status

`control/status` returns the active pauses, the size of each queue, the live sessions by role, and open gate requests. Operator consoles SHOULD show this alongside the architect's rollup.

## Audit

Each control record names the caller, scope and reason. A factory MUST NOT offer a way to change state that bypasses the ledger.
