# Budgets

**Optional profile `factory-budgets/1`.** The rules on this page apply when a composition or factory configuration declares this profile. The [wire revision](../RFC.md#7-versioning) stays `2026-12-17`. Without the profile, nothing on this page applies, and the core protocol has no budget rules.

The nightly exploratory finder pays for its own model calls. It also makes test charges in the payment sandbox while it checks `SCN-CHECKOUT-PAY-CARD`. A validator for a checkout fix does the same. Budgets set limits on both kinds of spend, record what each run used, and pause or hold work that does not fit.

A budget in a valid configuration is a declared limit. It is not proof that the limit holds. Concurrent runs, retries, lost workers, and plugins that misreport can all spend past a limit that only exists in configuration. [Section 9](#9-what-an-enforcing-server-must-prove) says what a server must prove before it says it enforces a budget.

[Control plane](README.md) · [Gates](../gates/README.md) · [Server](../server/README.md) · [Recovery](../server/recovery.md)

## 1. Opt in

A composition or factory configuration declares the profile in `profiles`:

```yaml
profiles: [factory-budgets/1]
```

- A non-empty `budgets` object without the profile is invalid ([schema](../schema/2026-12-17/composition.schema.json)). An empty `budgets: {}` is allowed without it and means nothing.
- Declaring the profile states what the factory wants. It does not make a server implement it. A server that implements the profile advertises it in `server_capabilities.budgets` (see [section 9](#9-what-an-enforcing-server-must-prove)).
- A host whose server advertises the profile MUST reserve before and settle after every plugin run, as in [section 4](#4-reserve-then-settle).
- A host whose server does not advertise the profile MUST NOT treat the declared budgets as checked, and SHOULD warn the operator that they are not.

The schemas this page uses belong to the profile: `budgets`, `$defs/budget`, and a component's `environment` in [`composition.schema.json`](../schema/2026-12-17/composition.schema.json); `EnvironmentUnit`, `BudgetUnit`, and `BudgetAmounts` in [`common.schema.json`](../schema/2026-12-17/common.schema.json); the manifest's `consumes`, the input's `budget`, and the output's `usage.environment` in the [plugin schemas](../schema/2026-12-17/); and the three budget event kinds in [`event.schema.json`](../schema/2026-12-17/event.schema.json). A plugin or record that leaves them out is valid without the profile.

## 2. Two kinds of spend

| Kind | Counts | Units | Reported in plugin output as |
|---|---|---|---|
| `agent` | The factory's own model use. | `tokens` (the sum of `usage.tokens`), `cost_usd` | `usage` |
| `environment` | Side effects a run causes in the system under test: paid model calls the product makes, test charges, documents processed, resources created. | Namespaced, such as `example.com/test_charges` | `usage.environment` |

A plugin's manifest lists the environment units it may consume in `consumes.environment`, and the expected spend of one run in `consumes.estimate`. A plugin that lists no environment units is never checked against environment budgets. A run can draw on both kinds. Each budget is checked on its own.

A component's `environment` in the composition names the environment under test its runs act on, such as `payments-sandbox`.

## 3. Configure a budget

Budgets are keyed by ID in `policies.budgets`, or in a composition's `budgets`. Schema: [`composition.schema.json#/$defs/budget`](../schema/2026-12-17/composition.schema.json).

```yaml
profiles: [factory-budgets/1]
policies:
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
| `period` | `day`, `week`, or `month` in UTC. The amount spent resets at the start of each period. Absent: it never resets. Not allowed for `change` and `run`. |
| `on_exceed` | `pause` or `escalate`. |
| `escalate` | `reviewers`, `quorum`, `timeout_hours`, and `on_timeout` (`hold` or `reject`, default `reject`), as for a gate. |
| `hard` | `environment` budgets only. `true` asks for a hard cap at the operation boundary. See [requirement 4](#hard-caps-at-the-operation-boundary). |

| `scope` | `target` | Counts | Pauses |
|---|---|---|---|
| `factory` | — | Every run. | `component`, for each component the budget applies to. |
| `environment` | an environment name | Runs of components whose composition `environment` is the target. | `environment` |
| `component` | a component name | That component's runs. | `component` |
| `change` | optional component | Runs about one change, each change counted on its own. | `change` |
| `run` | optional component | Each run on its own. | `component`, for the run's component. |

A run MUST fit every budget that applies to it. The tightest remaining amount wins.

The profile adds two [pause scopes](README.md#pausing):

| Scope | `target` | What stops |
|---|---|---|
| `environment` | an environment name, such as `payments-sandbox` | Runs that act on that environment. |
| `change` | a change, such as a pull request URL | Runs about that change. |

They act on `budgets/reserve`, so they stop runs only on hosts that reserve.

## 4. Reserve, then settle

| Method | Params | Result | Notes |
|---|---|---|---|
| `budgets/reserve` | `component`, `attempt_id`, `estimate`, `environment?`, `change?`, `item_id?`, `lease_id?`, `hold_id?` | `{reservation_id, remaining, expires_at}` | Before a plugin run. Fails with `over_budget` or `paused`. |
| `budgets/settle` | `reservation_id`, `usage?` | `{amounts, basis}` | After the run. `usage` is the plugin's, with environment units under `environment`. |

Every role but `gate` may call both methods for its own runs.

1. Before a run, the host calls `budgets/reserve`. It names the component, the environment, and the change, if any. `attempt_id` identifies one attempt of one run: the lease ID for a run that claimed work, otherwise a run ID the host generates. A retry of the same call reuses it. A new attempt after a failed run gets a new one. The estimate is the manifest's `consumes.estimate`, else the plugin's average reported usage from the ledger, else zero. It MUST list every environment unit the manifest declares and no other.
2. The server checks the estimate against every budget that applies. What is spent and reserved in the current period, plus the estimate, MUST NOT pass the limit. If every budget fits, the server writes `budget_reserved` and returns the `reservation_id`, `remaining` (the tightest remaining amount per unit), and `expires_at`. A reservation made with a `lease_id` expires with that lease and is extended when the lease is renewed. Otherwise `expires_at` is at least the plugin's timeout.
3. The host passes `remaining` to the plugin as `budget.remaining`, and the environment as `budget.environment`. The plugin SHOULD stop within it.
4. After the run, whether or not it succeeded, the host calls `budgets/settle` with the reported usage. Usage replaces the reservation. A run that reported none keeps its reservation as spent. The server writes `budget_spent`, and `budget_exceeded` with `overrun: true` for each budget the usage passed.

A host that reserves and then fails to claim the work settles with empty usage, which releases the reservation.

A plugin that cannot finish within its budget SHOULD stop and exit non-zero with the reason on standard error. A host that can meter a run while it works MAY stop it at the cap. A run stopped at its cap, or whose reported usage passes a `run` budget, is a failed run. The host publishes nothing and releases any lease with reason `budget:<id>`. The budget's `on_exceed` applies before the retry. An overrun of any other budget does not fail the run. Its `on_exceed` applies to the next run.

## 5. When a run does not fit

The server refuses the reservation with `over_budget`, writes `budget_exceeded`, and applies the budget's `on_exceed`. No cheaper plan runs instead, and the run is not skipped silently.

- **`pause`**: the server pauses the scope in the table above, with reason `budget:<id>`, like any other pause. It resumes the scope by itself at the start of the budget's next period, or when a configuration change raises the limit above what is spent. A person MAY resume it earlier with `control/resume`. The next reservation is checked again.
- **`escalate`**: the server holds the run for the budget's reviewers, as in [section 6](#6-budget-holds). On approval, one run may go over that budget. On rejection or a rejecting timeout, the server pauses as for `pause`.

## 6. Budget holds

A budget hold uses the machinery of a human [gate](../gates/README.md), but it is not a gate at a handoff.

1. The server writes `budget_exceeded`. That event is the subject of the hold.
2. It writes `gate_requested` with `gate_id` `budget:<id>`, `gate_kind` `human`, and as `handoff` the one the run's answer would cross: `intake` for a finder, `dispatch` for triage, `submission` for an executor, `verdict` for a validator, `publish` for a finisher, and `spec_change` for an architect. It sends `notifications/gate/requested`.
3. A listed reviewer publishes a `gate_decision` for `budget:<id>` that `gates` the event.
4. On `approve`, once `quorum` approvals are in, the next reservation that names the hold (`hold_id`) may go over that budget once. On `reject` or `request_changes`, or a timeout with `on_timeout: reject`, the server pauses the budget's scope. With `on_timeout: hold` the request stays open.

While a hold is open, other reservations that do not fit the same budget fail with the same hold. No new request is opened for each run. Budget reviewers MUST be in the factory's reviewers list.

## 7. Events and errors

Budget events are written by the server. They name the component as `subject_id` and carry the scenarios of the claimed item, if there is one.

| Kind | Required `data` | Optional `data` | Written when |
|---|---|---|---|
| `budget_reserved` | `reservation_id`, `component`, `amounts`, `budget_ids` | `environment`, `change` | A reservation fits every budget that applies. |
| `budget_spent` | `reservation_id`, `component`, `amounts`, `budget_ids` | `basis`, `reported`, `metered`, `reserved`, `environment`, `change` | A run is settled, its reservation is counted as spent without a settle, or a person reconciles it. `basis` says where `amounts` came from. |
| `budget_exceeded` | `budget_id`, `unit`, `limit`, `spent`, `on_exceed` | `requested`, `overrun`, `reservation_id`, `component`, `environment`, `change` | A reservation does not fit, or settled usage passes a limit. The subject of a budget hold. |

| `basis` | `amounts` is |
|---|---|
| `reported` (default) | The plugin's reported usage, or the reservation if it reported none. |
| `metered` | The count from the operation boundary, for a hard budget. |
| `unsettled` | The full reservation, because the lease or reservation expired without a settle. |
| `reconciled` | A corrected amount that replaces the earlier `budget_spent` for the same reservation. |

The profile uses error `-32011` `over_budget`: the run does not fit a budget. Its `data` has `budget_id`, `on_exceed`, and, for a hold, `hold_id`. A changed payload under a reused key fails with `conflict` (`-32010`).

The observer can sum `budget_spent` events by component, change, and scenario.

## 8. Plugin contract

These fields are part of the profile. A plugin that leaves them out is still a valid `factory-plugin/1` plugin.

- **Manifest** `consumes`: `{"environment": ["example.com/test_charges"], "estimate": {"cost_usd": 0.4, "example.com/test_charges": 2}}`.
- **Input** `budget`: `{"remaining": {"cost_usd": 1.6, "example.com/test_charges": 4}, "environment": "payments-sandbox"}`. The host sets it for every run under the profile.
- **Output** `usage.environment`: `{"example.com/test_charges": 2}`, per declared unit. Agent spend stays in `usage.tokens` and `usage.cost_usd`.

Reported usage is accounting. It is the basis for non-hard budgets and for the observer's totals. It never lowers the count of a hard budget.

## 9. What an enforcing server must prove

A server that implements this profile advertises it at initialization:

```json
"server_capabilities": {
  "budgets": { "profile": "factory-budgets/1", "enforced": true, "hard_units": ["example.com/test_charges"] }
}
```

- `profile` names this profile. A server MUST NOT advertise it unless it implements the methods, events, and on-exceed behavior on this page.
- `enforced: true` says the server meets all four requirements below. A server that does not meet them MUST NOT advertise `enforced: true`, and SHOULD NOT describe its budgets as enforced anywhere else. Absent means `false`.
- `hard_units` lists the environment units the server caps at an operation boundary. A server MUST reject a configuration with a hard budget whose unit is not in `hard_units`. It MUST NOT treat such a budget as an ordinary one.

Without `enforced: true`, budgets are declared limits. The server still reserves, settles, records, and applies `on_exceed`, but makes no promise that spend stays within a limit.

Each requirement names the tests an implementation should pass. A conformance suite should run them against the server through its public methods.

### Atomic reservation under concurrent claims

- A reservation MUST be one atomic check-and-decrement across every budget that applies to the run. Either every budget reserves the estimate or none does. No other call may see a partial reservation, and a failed reservation leaves nothing behind.
- Reservations, settlements, and expiries that touch the same budget MUST be serialized against each other. Spent plus reserved MUST NOT pass a limit at any moment, except by an approved hold.
- An approved hold lets exactly one reservation go over. Two reservations that name the same hold cannot both use it.
- A retried `budgets/reserve` with the same `attempt_id` and the same params MUST return the saved reservation. The same `attempt_id` with different params fails with `conflict`.

| Test | Pass when |
|---|---|
| N parallel reservations against a budget with room for one | Exactly one reserves. The others fail with `over_budget`. |
| A run that fits its component budget but not the factory budget | The reservation fails, and the component budget's remaining is unchanged. |
| Two parallel reservations name one approved hold | Exactly one goes over the budget. |
| `budgets/reserve` retried with the same `attempt_id` after a lost reply | One reservation and one `budget_reserved` event. |

### Idempotent settlement

Settlement follows the idempotency rules in [recovery](../server/recovery.md#commit-boundary). The key is the reservation, and each reservation belongs to exactly one attempt.

- A retried `budgets/settle` with the same `reservation_id` and the same `usage` MUST return the saved result and write nothing new.
- A `budgets/settle` that reuses a settled `reservation_id` with different `usage` MUST fail with `conflict`, and the counted amount MUST NOT change.
- A settle and its `budget_spent` event commit together, before the reply. A restart between the commit and the reply MUST NOT count the run twice.

| Test | Pass when |
|---|---|
| Settle the same reservation twice with the same usage | Both replies match, and there is one `budget_spent` event. |
| Settle again with different usage | `conflict`, and the counted amount is unchanged. |
| Kill the server after it commits a settle and before it replies, then retry | The retry returns the original result, and the run is counted once. |

### Conservative accounting on worker loss

- When a reservation's lease expires, its session expires, or its `expires_at` passes without a settle, the server MUST count the full reservation as spent. It writes `budget_spent` with `basis: unsettled` and the expiry as the `reason`.
- That amount MUST NOT be released back to the budget until the reservation is reconciled. Reconciliation writes `budget_spent` with `basis: reconciled` for the same reservation, with evidence from a person or from the operation boundary.
- A settle that arrives after the reservation was counted as unsettled MUST fail with `conflict` and MUST NOT lower the count. The usage it carried is input for reconciliation.
- An open reservation MUST survive a server restart and still count against its budgets afterward.

| Test | Pass when |
|---|---|
| Reserve, then let the lease expire without a settle | The full reservation stays spent, there is one `budget_spent` with `basis: unsettled`, and the next reservation sees it. |
| A disconnected worker settles after its lease expired | `conflict`, and the count is unchanged. |
| Restart the server with an open reservation | The reservation still counts against its budgets after the restart. |

### Hard caps at the operation boundary

A hard cap on external effects cannot rest on what a plugin reports. A plugin can be wrong, crash before it reports, or keep acting after its budget ran out.

- A server MUST enforce a hard budget at the operation boundary: the place where the side effect happens or is metered before it happens. Examples are a broker that performs each operation on the run's behalf, a proxy in front of the system under test, or a limit set on the sandbox account itself.
- The boundary MUST refuse an operation that would pass the cap, whatever the plugin has reported. It MUST count every operation it let through, including ones that failed after the system under test may have acted.
- The run MUST NOT hold credentials that reach the system under test except through the boundary.
- When the boundary's count and the plugin's report differ, the boundary's count wins. The server writes `budget_spent` with `basis: metered` and both `metered` and `reported`. Plugin-reported usage is accounting only.
- The boundary and the server share one cap. Operations from parallel runs count against it together.

| Test | Pass when |
|---|---|
| A plugin reports zero usage but makes operations past the cap | The boundary refuses the operation that would pass the cap, and the counted amount equals the boundary's count. |
| Parallel runs make operations against a hard cap | The total operations performed never pass the cap. |
| A plugin calls the system under test without the boundary | The call fails for lack of credentials. |
| A plugin crashes after making operations and before it reports | The counted amount equals the boundary's count. |

## 10. Open

- A wire method for reconciliation. This revision defines only its event.
- How an operation boundary reports its count to the server. In this revision it is part of the enforcing implementation.
- Hard caps on agent spend, for example at a model gateway that meters calls.
- Combining this profile with the [assembly profile](../plugins/assembly.md) in one composition.

The reference server accepts the `budgets` policy and ignores it. It does not advertise this profile.
