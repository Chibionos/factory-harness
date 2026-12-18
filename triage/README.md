# Triage

A second report of the same double charge should help us understand the impact. Opening another task for it just gives two executors the same job.

![A matching open finding means duplicate. A matching open task means attach the report.](../assets/triage.svg)

Read the [decision](../examples/minimal/records/03-triage-decision.json) beside the [task](../examples/minimal/records/02-task.json). The decision explains the priority. The task tells the executor exactly what to fix.

[Protocol](../RFC.md) · [Detailed diagram](diagram.svg) · [Next · Executors](../executors/)

## Plug in a policy

The [sample plugin](../examples/assembly/library/accept-mapped/run.py) only handles a single incoming case. It chooses accept or reject. The host supplies the ranking policy and links the records. A live triage component must also handle repeats, uncertain mappings and work that can wait.

For a new policy, keep one test per outcome below. Feed the same finding back while its task is open. A second task would be a bug.

## What triage MUST do

For every finding it claims from the `triage` queue, triage MUST publish exactly one `triage_decision` with one outcome:

| Outcome | When | Also |
|---|---|---|
| `accepted` | New, real, worth doing. | Publish a new `task` and put its ID in `task_id`. |
| `attached` | The same problem already has an open task. | `task_id` names that task. |
| `duplicate` | The same problem is already an open finding. | `duplicate_of` names it. |
| `rejected` | Not a real problem, or not worth fixing. | Say why in `rationale`. |
| `deferred` | Real, but not now. | `defer_until`. |
| `unmapped` | No scenario fits. | Goes to the architect as a possible spec gap. |

Every decision MUST include a `rationale` a person can read.

### Removing duplicates

Triage MUST treat findings with the same `fingerprint` as an open finding or an open task as the same problem (`duplicate` or `attached`). It MAY also merge findings that are clearly the same problem with different fingerprints, and SHOULD say so in the rationale.

### Mapping to scenarios

Triage SHOULD keep the finder's scenario mapping, MAY correct it, and MUST put at least one scenario on every task. If it cannot find one, the outcome is `unmapped`.

### Ranking

Triage MUST record the `priority` it computed, with the `inputs` and the `policy` name, so anyone can recompute it. The default policy, `fp/default-impact-v1`, is:

```
score = severity_weight × reach_weight × criticality × confidence × (1 + log2(occurrences))

severity_weight: critical 8, major 4, minor 2, trivial 1      (from the finding)
reach_weight:    all 4, most 3, some 2, few 1                 (from the scenario's user_impact)
criticality:     1–5                                          (highest among the task's scenarios)
```

Ties go to the older finding. A factory MAY use another policy and MUST name it. Triage MAY raise the score of scenarios whose `break_rate_alert` is on, and MUST say so in `inputs`.

### The change that introduced it

A finding MAY name the change that introduced the problem in `introduced_by` ([finders](../finders/README.md#the-change-that-introduced-it)). Triage MAY use it to route the task to that change and its owner, and SHOULD copy its `refs` into the task's `refs` so the executor starts from the change.

If one of those refs names the same pull request or commit as a `result`'s `artifacts`, the factory made the change. If that result's task was released, triage SHOULD link the new task `regression_of` it.

`introduced_by` is a lead, not proof. Triage SHOULD weigh it by `method`: an `inferred` change is a guess.

**Automatic attribution.** A consumer that acts on `introduced_by` without a person, for example by assigning the problem to the change's owner or opening a revert, MUST first check all of these, and otherwise treat it as a lead only:

1. `method` is `bisect`. A `blame`, `stated` or `inferred` change stays a lead, however likely.
2. It has a full `commit` and its `repository`.
3. Every ref agrees with `commit`, checked against the code host rather than taken from the finding: a `commit` ref is that commit, and a `pull_request` ref contains it. Refs that point at different changes MUST NOT be used for automatic attribution. Triage SHOULD say so in its `rationale`.

A lead can still be shown to people and copied into the task's `refs`. The reference [`provenance.attribution`](../reference/provenance.py) implements this check.

## Structure of a task

Schema: [`task.schema.json`](../schema/2026-12-17/task.schema.json). A task is what executors work from, so it must stand alone.

```json
{
  "type": "task",
  "scenario_ids": ["SCN-CHECKOUT-PAY-CARD"],
  "links": [
    { "rel": "derived_from", "id": "fnd_01JFQ6V3J8T5ZK2N4R7W9XB0CD" },
    { "rel": "addresses", "id": "SCN-CHECKOUT-PAY-CARD#AC1" }
  ],
  "body": {
    "title": "Charge exactly once when Pay is pressed twice",
    "kind": "fix",
    "goal": "A double press on Pay results in exactly one capture and one order.",
    "criterion_ids": ["SCN-CHECKOUT-PAY-CARD#AC1"],
    "definition_of_done": ["A regression test reproduces the double press and passes."],
    "source_finding_ids": ["fnd_01JFQ6V3J8T5ZK2N4R7W9XB0CD"],
    "priority": {
      "score": 335.31,
      "policy": "fp/default-impact-v1",
      "inputs": { "severity": "major", "reach": "most", "criticality": 5, "confidence": 0.9, "occurrences": 37 }
    },
    "risk_tags": ["payments"],
    "constraints": ["Change only the checkout service."],
    "max_attempts": 3
  }
}
```

A task MUST name the acceptance criteria it will be validated against (`criterion_ids`). A task SHOULD copy the risk tags of its scenarios, so gates can match without a lookup.

## Capabilities

```json
"capabilities": { "triage": { "ranking_policy": "fp/default-impact-v1", "merges_by": ["fingerprint", "similarity"] } }
```

## Inputs and outputs

| In | Out |
|---|---|
| Findings in the `triage` queue (`work/claim stage=triage`), the spec, open tasks. | One `triage_decision` per finding; a `task` for each accepted finding, through the `dispatch` handoff. |

Template: [`reference/stubs/triage.py`](../reference/stubs/triage.py).
