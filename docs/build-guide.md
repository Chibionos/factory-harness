# Build guide: measuring, hill climbing and decision models

| | |
|---|---|
| **For** | Whoever builds the two proposals into the harness in `factory/` |
| **Proposals** | [rfc-measuring-and-hill-climbing.md](rfc-measuring-and-hill-climbing.md) (changes 1 to 16), [rfc-decision-models.md](rfc-decision-models.md) (changes 17 to 22) |
| **Schemas** | [`schema/2026-12-17/`](../schema/2026-12-17/), already written |
| **Examples** | [`examples/minimal/records/`](../examples/minimal/records/), [`examples/minimal/decisions/`](../examples/minimal/decisions/) |

This guide says what to build, in what order, and how to know each step is done. It adds no new design: where it and a proposal disagree, the proposal wins; please fix this guide.

## Ground rules

- Every change is additive. A record without the new fields stays valid, and a component that ignores them still conforms. Never make an existing optional field required.
- The schemas in `schema/2026-12-17/` are the contract. The harness keeps its own copy in `factory/schema/2026-12-17/`; step 0 brings it up to date, and the two MUST stay identical afterward.
- `python3 tools/validate.py` MUST pass after every step. Add a sample or a negative check whenever a step adds a rule the schemas alone cannot express.
- A step is done when its acceptance check passes in CI, not when the code is written.

## Where each change lives

| # | Change | Schema | Example |
|---|---|---|---|
| 1 | `usage` on the envelope | `envelope.schema.json`, `common#/$defs/Usage` | `decisions/12-*` (inside attempts) |
| 2 | `record_rejected` event | `event.schema.json` | — |
| 3 | `gate_kind`, `timed_out` on gate events | `event.schema.json` | `decisions/16-*` |
| 4 | `runs`, `failed_runs`, `flaky` on validation checks | `validation.schema.json` | — |
| 5 | `spec_change` links `derived_from` findings | `spec-change.schema.json` (description) | — |
| 6 | Recommended task kinds | `common#/$defs/TaskKind` | — |
| 7 | `train_departed` event | `event.schema.json` | — |
| 8 | `purpose: audit` on validation | `validation.schema.json` | — |
| 9 | Reserved `SCN-FACTORY-*` scenarios | `common#/$defs/ScenarioId` (description) | — |
| 10 | `operator_pulse` feedback | `feedback.schema.json` | — |
| 11 | `bench` on validation | `validation.schema.json` | — |
| 12 | `factory_config_revision` on the envelope | `envelope.schema.json`, `common#/$defs/ConfigRevision` | — |
| 13 | `factory_config` releases and the scorecard | `release.schema.json`, `scorecard.schema.json` | — |
| 14 | Bench cases | `bench-case.schema.json` | — |
| 15 | `observer` role | `common#/$defs/Role`, grants in [server/](../server/README.md#grants) | — |
| 16 | `config_revised` event | `event.schema.json` | — |
| 17 | Decision question, answer, attempt, trace | `common.schema.json` | `decisions/*` |
| 18 | `decision_trace` on `gate_decision` | `gate-decision.schema.json` | `decisions/12-*` to `14-*` |
| 19 | `decision_traces[]` on other records | triage-decision, task, validation, spec-change, feedback | `decisions/15-*` |
| 20 | Escalation and `decided_by_tier` on gate events | `event.schema.json` | `decisions/16-*` |
| 21 | `gates[].decider`, `decision_points[]` | `decider-policy.schema.json` | [rfc-decision-models.md §5](rfc-decision-models.md#5-configuration) |
| 22 | Reserved `SCN-FACTORY-DECIDE-*` scenarios | prose | — |
| 23 | Finder scoring on the bench | `bench-case.schema.json` (`detection`), `scorecard.schema.json` (`finder_bench`) | [`examples/bench/`](../examples/bench/) |

## Build order

Each step depends only on the steps before it.

### Step 0. Bring the harness schemas up to date

Copy `schema/2026-12-17/*.json` into `factory/schema/2026-12-17/`, and load the three new schema files (`bench-case`, `scorecard`, `decider-policy`).

**Accept when** the harness's own tests pass unchanged, and a test asserts that the two schema folders are byte-identical.

### Step 1. Envelope fields the server fills in (changes 1, 12, 16)

The server stamps `factory_config_revision` on every record it accepts. It stores a producer's `usage` as given. It writes `config_revised` whenever the factory configuration changes, with the new and parent revisions.

**Accept when** every record in a fresh ledger carries `factory_config_revision`; changing one knob writes exactly one `config_revised` whose `parent_revision` is the previous revision; a record whose `usage.cost_usd` is negative is refused.

### Step 2. Server events (changes 2, 3, 7)

The server writes `record_rejected` for every refused publish, `gate_requested` and `gate_resolved` with `gate_kind` and `timed_out`, and `train_departed` for every scheduled train, empty or not.

**Accept when** publishing a validation from the executor that produced the result writes one `record_rejected` naming the independence rule; a gate that times out writes `gate_resolved` with `decision: timeout` and `timed_out: true`; a train with nothing to ship still writes `train_departed` with `release_ids: []`.

### Step 3. Record fields components fill in (changes 4, 5, 6, 8, 10)

Validators report `runs`, `failed_runs` and `flaky` per check, and may publish a second validation with `purpose: audit`. Triage uses the recommended task kinds. The architect links a `spec_change` to the findings it settles. Operators can answer a pulse question as `operator_pulse` feedback.

**Accept when** an audit validation is stored but does not move the task's state; a check that passes on retry is marked `flaky: true`; an `operator_pulse` without `pulse.answer` is refused.

### Step 4. The observer (changes 9, 15)

Add the `observer` role with the grants in [server/](../server/README.md#grants): read the ledger, publish findings and `metric_shift` feedback, nothing else. It computes the catalog in section 3 of the measuring RFC, citing `SCN-FACTORY-*` scenarios for thresholds.

**Accept when** an observer session that tries to claim work, decide a gate or flip a flag gets `forbidden`; running the observer over the example ledger reproduces the scorecard numbers a test computes by hand.

### Step 5. Scorecard and factory-config releases (change 13)

The observer attaches a scorecard to each `train_departed` (schema `scorecard.schema.json`). A change to the factory itself ships as a `release` of kind `factory_config`, behind a flag, with its `config_revision`.

**Accept when** every train's scorecard validates against the schema; a `factory_config` release without `config_revision` is refused; turning its flag off restores the parent configuration revision and writes `config_revised` with `restores_revision`.

### Step 6. The bench and hill climbing (changes 11, 14)

Store bench cases (schema `bench-case.schema.json`), run a candidate configuration against them, and record the result as a validation with a `bench` object. Follow the loop and the limits in sections 4.5 to 4.8 of the measuring RFC.

**Accept when** a candidate that improves the score but breaks a guardrail gets `keep: false`; a factory `task` of kind `factory` without `factory_change` is refused; the loop never changes anything in section 4.8's list.

### Step 7. The decision interface (changes 17, 21)

Write the decider module: load `gates[].decider` and `decision_points[]` against `decider-policy.schema.json`; a TypeSafe-native adapter and a `/v1/decisions` adapter for tier 1 (`decision_model`); the existing coding agent as tier 2 (`llm`) with the added `abstain` option; the answer-to-outcome rules and `on_unsure` handling in section 3 and 4 of the decision-models RFC. Every call produces a `DecisionTrace`.

**Accept when**, with tier 1 and tier 2 stubbed:
- a `choice` answer at or above its threshold decides at tier 1 and the LLM is never called;
- a confidence below the threshold, a `noul` inside the band, a timeout or a malformed answer each fall back to tier 2 with the matching `reason`;
- an LLM answer of `abstain` leads to `on_unsure`;
- `confidence: null` is never treated as high;
- a configuration naming an unknown state source fails to load.

### Step 8. Deciders at automated gates (changes 18, 20)

The automated gate component calls the decider and publishes `gate_decision` with `decision_trace`. When the ladder is not sure and `on_unsure` is `human`, the server writes a second `gate_requested` with `gate_kind: human` and `escalated_from: automated`, and the person's decision carries the trace with `decided_by.tier: human`. `gate_resolved` carries `decided_by_tier`.

**Accept when** the three gate examples in `examples/minimal/decisions/` can be reproduced end to end; a human-tier trace signed by a component is refused (and the reverse); a decider configured on a human gate only adds advice, never a decision; a decider at a gate matching `payments`, `privacy`, `security`, `auth` or `data_loss` is refused at configuration load unless an approved `spec_change` allows it.

### Step 9. Deciders at other decision points (change 19)

Triage, the finder's duplicate check, the validator's criterion check and the retry choice use the decider at the decision points in section 6 of the decision-models RFC, and put their traces in `decision_traces[]`.

**Accept when** the triage example in `examples/minimal/decisions/15-*` can be reproduced; with tier 1 removed from the configuration, triage still works through tier 2 alone.

### Step 10. Decider metrics (change 22)

The observer computes the decider metrics in section 8 of the decision-models RFC (fallback rate per decision point, human escalation rate, calibration, agreement with audits, cost and latency per tier) and adds a "Deciders" block to the scorecard. Thresholds come from `SCN-FACTORY-DECIDE-*` scenarios.

**Accept when** a fixture ledger with known answers gives the expected fallback rate and calibration error; a tier whose fallback rate crosses its threshold produces one observer finding citing the right scenario.

## What is still open

The open questions are kept in each proposal (measuring RFC section 8, decision-models RFC section 11) and summarized in [RFC.md section 10](../RFC.md#10-open-issues). Nothing in this guide depends on how they are answered.
