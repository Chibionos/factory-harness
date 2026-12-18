# Architect and spec

When the checkout page and its spec disagree, which one do we change ? The Architect owns that call. It keeps the scenarios current, asks finders to investigate gaps and reports what happened after each release.

![A risk advisor recommends a scan. The lead Architect selects a request and the HTML finder checks the card icons.](../assets/architect.svg)

In the [working example](../examples/assembly/factory.json), the risk advisor looks for accessibility scenarios. The lead picks one recommendation. Only the host can send the approved request to a finder.

[Protocol](../RFC.md) · [Detailed diagram](diagram.svg) · [Configure the Architect](../plugins/assembly.md#3-extend-the-architect)

## Configure or replace the Architect

| To change | Edit in the Architect binding |
| --- | --- |
| Which work gets attention | Advisor `settings.tag` or the lead’s `guidance` |
| How many scans run | `settings.limit` on the example lead. Zero schedules none. |
| Which expertise to add | Append another versioned `architect` plugin to `advisors`. Each sees the same snapshot. |
| Which finder can run | List its component name under `targets`. A recommendation cannot grant access. |
| How recommendations are combined | Swap the lead `plugin`, `version` and settings. Keep its component name. |
| Whether to propose spec edits | Set `allow_spec_changes` explicitly. The server still checks the revision and gate. |

[Lead implementation](../examples/assembly/library/coverage-plan/run.py) · [Advisor implementation](../examples/assembly/library/risk-scan/run.py)

The lead can run without advisors. In that case it gets an empty advice list. The sample lead simply forwards selected recommendations, so an empty list produces no triggers.

## The spec

The [spec](../schema/2026-12-17/spec-document.schema.json) holds versioned [scenarios](../schema/2026-12-17/scenario.schema.json). For each one, describe the person, their goal, what they should see and the cost of getting it wrong.

| Field | What it holds |
|---|---|
| `id` | Stable ID, e.g. `SCN-CHECKOUT-PAY-CARD`. |
| `title`, `actor`, `goal` | Who does what, and why. |
| `preconditions`, `steps` | What has to be true, and what the user does, in order. |
| `expected` | Acceptance criteria `AC1…ACn`: what the user is supposed to see. Validators judge against these. |
| `user_impact` | What breaks for the user, `severity_if_broken`, `reach` (all, most, some, few) and `criticality` (1–5). Triage ranks with these. |
| `risk_tags` | `payments`, `privacy`, `security`, `auth`, `data_loss`, `legal`, `safety`, `accessibility`, or namespaced tags. Gates match on these. |
| `owners`, `tags`, `related` | Who to ask, grouping, and related scenarios. |
| `status`, `version` | `draft`, `active` or `deprecated` (retired), and a version that rises with every accepted change. |
| `last_verified` | When every acceptance check last passed against the live product. Kept by the server, not edited (see [Spec drift](#spec-drift)). |

```yaml
- id: SCN-CHECKOUT-PAY-CARD
  title: Pay for an order by card
  version: 1
  status: active
  actor: signed-in customer
  steps:
    - Open the cart and choose Checkout.
    - Pick a saved card or enter a new one.
    - Press Pay.
  expected:
    - id: AC1
      statement: The customer is charged exactly once, for the total shown on the Pay button.
    - id: AC2
      statement: An order confirmation with the order number appears within 5 seconds of pressing Pay.
  user_impact:
    description: Customers cannot buy, or are charged twice.
    severity_if_broken: critical
    reach: most
    criticality: 5
  risk_tags: [payments]
```

The full example is in [`examples/minimal/spec.yaml`](../examples/minimal/spec.yaml).

Rules:

- Every component MAY read the spec at any time (`spec/get`, `spec/scenario`). It is the shared definition of "correct".
- Only the architect proposes changes, as `spec_change` records. The server applies a change only after the `spec_change` handoff (a human gate is RECOMMENDED there), bumps the spec `revision` and the scenario `version`, and notifies every session with `notifications/spec/revised`.
- A change MUST name the `base_revision` it was written against. The server MUST reject a stale one with `stale_spec_revision`.
- Active scenario IDs MUST NOT be reused or renamed. Deprecate and replace instead.

## Health rollup

Call `architect/rollup` to read the ledger by scenario. The server MUST report these fields for each scenario.

| Field | Meaning |
|---|---|
| `status` | `red`, `amber` or `green` (rules below), with the `reasons`. |
| open findings and tasks | Counted by severity and by state. These are the bugs currently affecting the scenario. |
| `debt_score` | Sum over open tasks of priority score × (1 + age in days / 30). Old, important work weighs more. |
| last validated, last released | When the scenario last had work pass validation and ship. |
| `break_rate` | Share of the last N releases touching this scenario that caused a regression, an incident or a flag turned off. N is `break_rate_alert.window_releases` (default 8). |
| `break_rate_alert` | True when `break_rate` is above `break_rate_alert.limit` (default 0.25). |
| `flags`, `flags_off` | The scenario's flags and which are off. |
| `last_verified`, `stale` | When the scenario last matched the live product, and whether that is older than the freshness policy allows. |

Plus, for the whole factory: findings no scenario fits (`unmapped_findings`) and the latest release train.

Health rules:

- **red**: any open critical or major finding or task, or a regression or failed release inside its observation window;
- **amber**: open minor or trivial work, work in flight, an inconclusive validation, or a stale scenario;
- **green**: none of the above.

Unmapped findings are a signal that the spec is missing a scenario. The architect SHOULD turn them into proposed scenarios or explain why not.

## The feedback loop

The factory is forward only ([RFC](../RFC.md#3-design-principles)), so it has to learn from what it ships. After every release:

1. During the release's observation window, finders (especially production finders) and the architect watch the released scenarios.
2. The architect MUST publish `feedback` for each release, with `impact` per scenario: `findings_after`, `incidents`, `flags_disabled`, `break_rate`. Kind `healthy` if nothing went wrong; `regression` or `incident` (linked to a new finding) if it did.
3. When a policy threshold in `flags.auto_disable` is crossed (for example, one major regression, or a break rate of 0.5), the architect MAY turn the scenario's flag off by itself: a `flag_change` with action `disable`, trigger `auto_threshold` and the `threshold` it crossed. This is not gated by default, because it is the safety valve. The train keeps running.
4. Every flag flip is followed by `feedback` of kind `flag_flipped`, so flips are part of the record people review.
5. Findings from feedback flow through triage like any other. Triage MAY raise the priority of scenarios whose `break_rate_alert` is on.

### The factory report

The architect SHOULD publish a human-readable report on a regular schedule, at least once per release train, through the finishers' channels. It SHOULD show, scenario by scenario: status, what shipped, what broke, flags off, break rate and debt, plus unmapped findings and anything waiting on a person at a gate. This is how people review the loop without reading the ledger.

## Architect capabilities

```json
"capabilities": {
  "architect": {
    "report": { "cadence_hours": 8, "channels": ["team-chat"] },
    "auto_disable_flags": true,
    "proposes_spec_changes": true
  }
}
```

## Spec drift

A stale spec can give a broken product a passing verdict. The Architect checks the live product against the approved scenarios and investigates each mismatch.

Five rules keep the spec and the product in step:

1. **One home.** The spec lives as scenario files in one place, normally a `spec/` folder in the product's repository, one file per scenario. It changes only through approved `spec_change` records. People and agents MUST NOT edit the approved files by hand. The host treats edits in a configured store as proposals. Only an approved `spec_change` updates the canonical copy.
2. **The server enforces it.** The server MUST reject a `task`, `result` or `release` that cites a scenario that is missing from the spec or `deprecated`. Work on a retired scenario has to wait for a `spec_change` that brings it back.
3. **No silent behavior changes.** A change that alters what a user sees or does MUST come with a `spec_change` that describes the new behavior. The executor sets `behavior_change: true` on its `result` and lists the `spec_change_ids`; the server rejects a behavior change without them. A validator MUST fail a result whose change alters behavior that its acceptance criteria and cited spec changes don't describe, declared or not.
4. **A drift finder.** On every release train, a finder of kind `drift` runs every active scenario's acceptance checks against the live product. Each mismatch becomes a `finding` of kind `drift`, linked to the criterion that failed. Triage routes drift findings to the architect, who decides which side is wrong: the product (a fix task) or the spec (a `spec_change`). When every check of a scenario passes, the drift finder publishes `feedback` of kind `scenario_verified` for that scenario and release.
5. **Freshness.** The server keeps each scenario's `last_verified` time from that feedback. A scenario not verified within `spec_freshness.max_unverified_trains` trains (default 3) is `stale`: the rollup shows it amber with the reason, and the factory report lists it.

```yaml
policies:
  spec_freshness:
    max_unverified_trains: 3
```

A modified scenario starts unverified, because its acceptance criteria are new. `last_verified` is bookkeeping, not content: setting it does not raise the spec revision.
