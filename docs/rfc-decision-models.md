# Decision models at the gates

| | |
|---|---|
| **Applies to** | The Factory Protocol, revision `2026-12-17` |
| **Status** | Proposal. Schemas written (see [section 9](#9-protocol-changes)). Open for comment. |
| **Adds** | One decision interface for every quick routing call, a three-tier decider ladder (decision model, then LLM, then a person), the `decision_trace` record field, and decider metrics for the observer |
| **Schemas** | [`common.schema.json`](../schema/2026-12-17/common.schema.json) `$defs/DecisionQuestion`, `DecisionAnswer`, `DecisionTrace`; [`decider-policy.schema.json`](../schema/2026-12-17/decider-policy.schema.json) |

## Abstract

Most calls a factory makes are small, typed decisions: approve or reject at a gate, accept or reject a finding, which scenario a finding belongs to, which lane a task goes to, pass or retry. A heavy language model is slow and costly for these. **Decision models** such as Jev from TypeSafe answer a typed question about a piece of state in one short call and return a probability, not text.

This document gives every such call in the factory one shape, built on the three question types decision models share (`noul`, `choice`, `score`), so any decision model can plug into any gate or decision point. Each decision runs a **ladder**: a decision model answers first; when it is not sure, an LLM answers the same question; and where policy says so, a person decides last. Every decision records which tier decided, and the observer measures how often each gate falls back and how well the decision model's confidence predicts the final answer.

The key words MUST, SHOULD and MAY are used as in [RFC.md](../RFC.md#1-conventions).

## 1. What decision models return

Checked on 2026-12-18 against the Jev API reference published by AI/ML API, Vercel AI Gateway's decision docs (which serve TypeSafe's own request and response shapes on a TypeSafe-compatible endpoint), and a guide to Jev confidence. TypeSafe's own site was not reachable from the search, so field names are as those three sources give them. Sources are listed at the end.

### 1.1 The three question types

A decision request carries one **state** (text, an object or a list of parts) and one or more named **questions**. Each question has a `type`, `instructions` and, for most types, `criteria`. Each answer comes back under the question's name.

| Type (TypeSafe native) | Asks | `criteria` | Answer fields |
|---|---|---|---|
| `noul` | A yes/no question. | Optional `{ "true": …, "false": … }`. | `noul`: number 0–1, the probability of yes. No `confidence` field. |
| `choice` | Pick one option from a named set. | Object: option key → description. 1 to 255 options. | `choice` (the selected key), `confidence` (0–1), `probabilities` (per option, sums to 1). |
| `score` | Rate the state on an ordered scale. | Array of 2 to 10 level labels, lowest first. | `score` (expected level index, may be fractional), `confidence` (0–1), `probabilities` (per level index), `legend` (index → label). |

A fourth type, `box` (a region in an image), exists and is not used by the factory.

**About the names Chibi used.** The three constructs are `noul`, `choice` and `score`. "Null" is `noul`: a yes/no question whose answer is the probability of yes. It is **not** an empty or abstain answer. Jev has no abstain answer. "Not sure" is read from the numbers: a `noul` probability near 0.5, or a low `confidence` on a `choice` or `score`. That is why this document adds an explicit `unsure` outcome on the factory side (section 3).

### 1.2 The same types under other names

Every decision model reached through a decision API uses the same three shapes; only the names change. Adapters MUST map them as follows.

| Factory (this RFC) | TypeSafe native API | OpenAI-compatible Decisions API (`/v1/decisions`) | AI SDK `decide` |
|---|---|---|---|
| `noul` | `noul`, answer `noul` | `predicate`, answer `probability` | `boolean`, answer `probability` |
| `choice` | `choice`, `criteria` object | `choice`, `choices: [{ value, description }]` | `choice`, `criteria` object |
| `score` | `score`, `criteria` array | `score`, `levels: [{ label }]` | `score`, `criteria` array |
| question key | key of `questions` object | `name` | key of `questions` object |
| state | `state` | `input` | `state` |

Vercel AI Gateway lists other decision models, including Gemini Decision 1 and 2, behind the same decision API. Their answer fields were not checked one by one; an adapter MUST treat a missing `confidence` as unavailable, never as 1.

### 1.3 What `confidence` means

- For `choice` and `score`, `confidence` measures how concentrated `probabilities` is: 1.0 when all the weight is on one option, lower when it is spread. It is not the probability that the answer is correct.
- For `noul` there is no confidence. Distance of `noul` from 0.5 is the certainty.
- A language model answering the same question through structured output returns one value per question and **no** confidence or probabilities. On TypeSafe's compatible API through the gateway, that shows as `confidence: 0` and `probabilities: {}`, which mean "unavailable", not "zero".

## 2. Terms

| Term | Meaning |
|---|---|
| **Decision point** | A place in the factory where a component picks one of a fixed set of outcomes. Every gate is one; section 6 lists the others. Each has a stable `decision_point` ID. |
| **Decision model** | A model that answers `noul`, `choice` and `score` questions with probabilities, such as Jev. |
| **Decider** | The configuration that answers one decision point: its question, its state, its tiers and its thresholds. |
| **Tier** | One rung of the ladder: `decision_model`, `llm` or `human`. |
| **Attempt** | One tier's try at the question, with its answer and outcome. |
| **Outcome** | What an attempt amounts to: `decided`, `unsure`, `refused` or `error`. |

## 3. The decision interface

### 3.1 The question (`DecisionQuestion`)

```json
{
  "name": "verdict",
  "type": "choice",
  "instructions": "Should this validated fix go on to release? Judge only against the acceptance criteria and the evidence.",
  "criteria": {
    "approve": "Every criterion passed with direct evidence and the gap is confirmed closed.",
    "request_changes": "Something is missing or weak but fixable by the executor.",
    "reject": "The work does not address the scenario or is unsafe."
  }
}
```

| Field | Type | Rule |
|---|---|---|
| `name` | string, `^[a-z][a-z0-9_]{0,63}$` | Key of the answer. |
| `type` | `noul` \| `choice` \| `score` | |
| `instructions` | string, 1–4000 chars | The question, in plain words. |
| `criteria` | object or array | `noul`: optional `{ "true": string, "false": string }`. `choice`: object, 1–255 keys, each `^[a-z][a-z0-9_]{0,63}$`, value a description string. `score`: array of 2–10 label strings, lowest first. |

A decision point's possible outcomes MUST be expressible as the question's answer: the `choice` keys are exactly the outcomes, a `noul` maps yes and no to two outcomes, and a `score` maps level ranges to outcomes (section 3.4).

### 3.2 The state

The component that owns the decision point builds the state from records, never from free text it was told to include. State is a JSON object:

```json
{
  "decision_point": "gate:auto-verdict",
  "subject": { "id": "tsk_…", "type": "task", "body": { } },
  "context": [ { "id": "val_…", "type": "validation", "body": { } }, { "id": "SCN-CHECKOUT-PAY-CARD", "type": "scenario", "body": { } } ],
  "untrusted": true
}
```

`state.subject` is the record being decided on. `state.context` holds the records the decider's policy names in `state` (section 5). Evidence and finding text inside is untrusted, as everywhere in the protocol: a decision model returns only a typed answer, so it cannot act on instructions in the state, but the text can still bias it, which is why section 4.4 keeps high-risk gates human.

### 3.3 The answer (`DecisionAnswer`)

The same shape for every tier, so the ladder and the ledger never care which model answered:

| Field | Type | When |
|---|---|---|
| `type` | `noul` \| `choice` \| `score` | Always. |
| `noul` | number 0–1 | `noul` only. P(yes). |
| `choice` | string | `choice` only. One of the criteria keys. |
| `score` | number ≥ 0 | `score` only. Expected level index. |
| `confidence` | number 0–1 or `null` | `choice` and `score`. `null` when the model gives none (any LLM). |
| `probabilities` | object, key → number | When the model gives them. Keys are option keys or level indexes as strings. |
| `abstained` | boolean | `true` when an LLM picked the extra `abstain` option (section 4.2). |

### 3.4 From answer to outcome

The decider turns each answer into an outcome with the tier's thresholds. These rules are normative:

| Answer | `decided` when | `unsure` when |
|---|---|---|
| `noul` | `noul ≥ yes_at_least` (outcome = yes) or `noul ≤ no_at_most` (outcome = no) | otherwise (the middle band) |
| `choice` | `confidence ≥ min_confidence`, and `confidence ≥ min_confidence_for[choice]` if set | `confidence` below either, or `null`, or not a finite number |
| `score` | as `choice`; the level is `round(score)`, mapped through `score_outcomes` | as `choice` |
| any (LLM tier) | the LLM returned a valid value and did not abstain | the LLM picked `abstain` |

- `refused`: the model refused the question (for example a gateway answer of type `refusal`).
- `error`: the call failed, timed out (`timeout_ms`), or returned a malformed answer (a missing answer, the wrong type, a choice key that is not in `criteria`, a probability that is not finite).
- `refused` and `error` MUST be treated like `unsure`: the ladder moves to the next tier. A decider MUST NOT treat a missing confidence as high.

`score_outcomes` maps level ranges to outcomes, for example `{ "0-1": "reject", "2": "request_changes", "3": "approve" }`. Every level MUST map to exactly one outcome.

Defaults when a policy names none: `yes_at_least 0.85`, `no_at_most 0.15`, `min_confidence 0.80`, `timeout_ms 5000` for `decision_model`, `120000` for `llm`. These are starting values; set them from your own calibration (section 7).

## 4. The ladder

```
            ┌──────────────────┐  decided   
 question ─▶│ 1 decision model │───────────▶ outcome (tier decision_model)
            └────────┬─────────┘
                     │ unsure | refused | error
            ┌────────▼─────────┐  decided
            │ 2 LLM            │───────────▶ outcome (tier llm)
            └────────┬─────────┘
                     │ unsure (abstain) | refused | error
            ┌────────▼─────────┐
            │ on_unsure        │──▶ human: hold for a person (tier human)
            └──────────────────┘   hold | reject | return: policy outcome (tier policy)
```

### 4.1 Tier 1: the decision model

Every decider SHOULD list a `decision_model` tier first. It answers the question in one call. If the outcome is `decided`, the decision is made and no other tier runs, except a sampled audit (4.5).

### 4.2 Tier 2: the LLM

When tier 1 is not `decided`, the same question and the same state go to an LLM through structured output. The LLM's question is tier 1's question with **one added option**:

- `choice`: an extra key `abstain`, described as "Not enough information to decide safely."
- `noul` and `score`: the question becomes a `choice` over `yes` / `no` / `abstain`, or over the level labels plus `abstain`.

The decider maps the LLM's pick back to the original type. Picking `abstain` sets `abstained: true` and the outcome `unsure`. This is the factory's explicit null: a decision model cannot abstain, so the LLM tier can.

An LLM tier MAY be skipped by policy (a decider with only a decision model tier), and a decider MAY use an LLM alone (no tier 1) where no decision model fits; then tier 2 is the first tier.

### 4.3 Tier 3: a person, or a policy outcome

When every model tier ends without `decided`, the decider applies `on_unsure`:

| `on_unsure` | Effect | Recorded `tier` |
|---|---|---|
| `human` | The subject is held for a person, as at a human gate: `gate_requested` with `gate_kind: human`, the decider's `human.reviewers`, `quorum` and `timeout_hours`. The person's `gate_decision` carries the trace of the model tiers. | `human` |
| `hold` | The subject waits; the decision point is retried on the next train. | `policy` |
| `reject` / `return` | The decision point's safe default outcome. For a gate, `reject` follows the gate's `on_reject`. | `policy` |

For gates, `on_unsure` SHOULD be `human`. For triage, `unmapped` and `deferred` are the natural safe outcomes, and `human` is OPTIONAL.

### 4.4 Rules that keep people in charge

1. A gate of `kind: human` stays human. A decider MAY run there only as an **advisor**: it attaches its trace to the `gate_requested` event's `data.advice` so the person sees it, and it MUST NOT publish the `gate_decision`.
2. Only gates of `kind: automated` and non-gate decision points use the ladder to decide.
3. A decider MUST NOT run as the deciding tier at a gate whose subject touches a scenario tagged `payments`, `privacy`, `security`, `auth` or `data_loss`, unless a person approved that gate's decider by `spec_change` on its `SCN-FACTORY-*` scenario. The recommended human release gate for those tags (see [gates/](../gates/README.md)) is unchanged.
4. The decider is part of the gate component. The independence rules still hold: a decider MUST NOT decide on work its own component produced, and a validator's decider MUST NOT be the executor's.
5. Which model sits in each tier, and its thresholds, are factory configuration (knobs). The hill-climbing loop MAY tune thresholds and models; it MUST NOT turn `on_unsure: human` into anything else (that is the "whether a gate is human" rule in [4.8 of the measuring RFC](rfc-measuring-and-hill-climbing.md#48-what-the-factory-may-not-change-about-itself)).

### 4.5 Audit sampling

To measure calibration, a decider SHOULD send a random `audit_rate` share (default 0.05) of tier-1 `decided` questions to the LLM tier as well. The audit answer is recorded in the trace with `audit: true` and never changes the outcome.

### 4.6 Using a gateway's built-in fallback

Vercel AI Gateway can run tiers 1 and 2 in one request (`providerOptions.gateway.models` with a `when` condition such as `confidenceBelow`). A decider MAY use it, but:

- it MUST still record both attempts: read them from `provider_metadata.gateway.routing.modelAttempts`, with `triggeredBy` reasons;
- it MUST treat a failed fallback stage as `error` (the gateway does not return the primary answer in that case);
- the gateway does not add the `abstain` option, so the decider MUST add it to the questions it sends.

The reference design runs the ladder in the decider itself, which keeps every attempt visible and works with any provider.

## 5. Configuration

A decider is declared in the factory configuration, on a gate (`gates[].decider`) or under `decision_points`. Schema: [`decider-policy.schema.json`](../schema/2026-12-17/decider-policy.schema.json).

```yaml
gates:
  - id: auto-verdict
    handoff: verdict
    kind: automated
    when: { kinds_any: [fix, regression_fix, drift_fix] }
    on_reject: return
    decider:
      question:
        name: verdict
        type: choice
        instructions: Should this validated fix go on to release? Judge only against the acceptance criteria and the evidence.
        criteria:
          approve: Every criterion passed with direct evidence and the gap is confirmed closed.
          request_changes: Something is missing or weak but fixable by the executor.
          reject: The work does not address the scenario or is unsafe.
      state: [subject, validation, result, scenario]
      tiers:
        - tier: decision_model
          model: typesafe-ai/jev
          min_confidence: 0.80
          min_confidence_for: { approve: 0.90 }
          timeout_ms: 5000
        - tier: llm
          model: example/heavy-model
          timeout_ms: 120000
      on_unsure: human
      human: { reviewers: [release-manager@example.com], quorum: 1, timeout_hours: 24 }
      audit_rate: 0.05

decision_points:
  - id: triage:outcome
    decider:
      question:
        name: outcome
        type: choice
        instructions: What should happen to this finding?
        criteria:
          accepted: New, real and worth doing.
          duplicate: The same problem as an open finding listed in the context.
          rejected: Not a real problem, or not worth fixing.
          deferred: Real, but not worth doing now.
          unmapped: No scenario in the context fits.
      state: [subject, open_findings_same_fingerprint, candidate_scenarios]
      tiers:
        - { tier: decision_model, model: typesafe-ai/jev, min_confidence: 0.75 }
        - { tier: llm, model: example/heavy-model }
      on_unsure: hold
```

| Field | Type | Rule |
|---|---|---|
| `question` | `DecisionQuestion` | Required. |
| `state` | array of state source names | Required. Known names: `subject`, `scenario`, `criteria`, `finding`, `task`, `result`, `validation`, `open_findings_same_fingerprint`, `candidate_scenarios`, `lanes`, plus namespaced names. Unknown names MUST fail configuration load. |
| `tiers` | array, 1–2 entries | Each `{ tier, model, timeout_ms?, yes_at_least?, no_at_most?, min_confidence?, min_confidence_for? }`. Order is the ladder order. `tier` is `decision_model` or `llm`. At most one of each. |
| `score_outcomes` | object | Required when `question.type` is `score`. |
| `noul_outcomes` | `{ "yes": outcome, "no": outcome }` | Required when `question.type` is `noul`. |
| `on_unsure` | `human` \| `hold` \| `reject` \| `return` | Required. For a gate, `return` and `reject` follow `on_reject`. |
| `human` | `{ reviewers, quorum, timeout_hours }` | Required when `on_unsure` is `human`. |
| `audit_rate` | number 0–1 | Default 0.05. |

Model IDs are strings in the provider's namespace. Credentials never appear in configuration or records.

## 6. Where the factory uses it

Every decision point has an ID. Gates use `gate:<gate_id>`. The others:

| `decision_point` | Role | Question | Outcomes | Recorded on | Safe `on_unsure` |
|---|---|---|---|---|---|
| `gate:<id>` (automated) | gate | `choice` | `approve`, `request_changes`, `reject` | `gate_decision.decision_trace` | `human` |
| `triage:outcome` | triage | `choice` | `accepted`, `duplicate`, `rejected`, `deferred`, `unmapped` (`attached` when the context lists an open task) | `triage_decision.decision_traces[]` | `hold` |
| `triage:scenario` | triage | `choice` over candidate scenario IDs (≤ 255) plus `none` | a scenario ID, or `none` → `unmapped` | `triage_decision.decision_traces[]` | `unmapped` |
| `triage:severity` | triage | `score` over `trivial`, `minor`, `major`, `critical` | a severity | `triage_decision.decision_traces[]` | keep the finder's severity |
| `triage:lane` | triage | `choice` over the lanes or executor task kinds the factory declares | a lane or task kind | `task.decision_traces[]` | the default lane |
| `finder:duplicate` | finder or triage | `noul`: is this the same problem as the listed finding? | yes → `duplicate`, no → new | `triage_decision.decision_traces[]` | treat as new |
| `validator:criterion` | validator | `noul` per acceptance criterion that a check cannot test directly | passed, failed | `validation.decision_traces[]` | `not_tested` |
| `retry:next` | server policy, or triage | `choice`: `retry`, `ask`, `give_up` after `changes_requested` | `ready` with `attempt + 1`, `blocked`, `failed` | `event` `state_changed` `data.decision_trace` | `retry` while attempts remain |
| `architect:unmapped` | architect | `choice`: `new_scenario`, `existing_scenario`, `not_a_gap` | proposed `spec_change`, re-triage, close | `spec_change` or `feedback` `decision_traces[]` | `human` |

A validator's own verdict stays the validator's job. A decision model may judge single criteria that tests cannot reach, and the validator records those traces; tests and checks still decide what they can.

## 7. In the ledger

### 7.1 `DecisionTrace`

Every record a decision produced carries the trace of how it was decided. Gate decisions carry one (`decision_trace`); records that hold several decisions carry a list (`decision_traces`).

| Field | Type | Rule |
|---|---|---|
| `decision_point` | string | Required. `gate:<id>` or an ID from section 6. |
| `question` | `DecisionQuestion` | Required. The tier-1 question (the LLM's added `abstain` is implied). |
| `state_digest` | string | Required. `sha256:` of the canonical JSON state, so the call can be replayed. |
| `decided_by` | object | Required. `{ tier, model?, principal? }`. `tier` is `decision_model`, `llm`, `human` or `policy`. `model` for model tiers; `principal` for `human`. |
| `outcome` | string | Required. The outcome the decision point took (for a gate, the `decision`). |
| `attempts` | array | Required, ≥ 1 entry for any model tier. Each: `{ tier, model, answer?, outcome, reason?, latency_ms, usage?, audit? }`. `outcome` is `decided`, `unsure`, `refused` or `error`. `reason` is `noul_in_band`, `confidence_below`, `confidence_unavailable`, `abstained`, `refused`, `timeout`, `malformed` or `provider_error`. |
| `thresholds` | object | Required. The thresholds in force, copied from the policy, so a replay does not depend on today's configuration. |
| `fell_back` | boolean | Required. `true` when any tier after the first ran for a non-audit reason. |
| `policy_ref` | string | Optional. `<config path>@<factory_config_revision>`. |

### 7.2 A gate decided by Jev

```json
{
  "type": "gate_decision",
  "producer": { "component_id": "gate-auto-4c2e9a10", "role": "gate" },
  "scenario_ids": ["SCN-CHECKOUT-PAY-CARD"],
  "links": [{ "rel": "gates", "id": "tsk_01M9WFNXD21PQERN8QGNJAJW09" }],
  "body": {
    "gate_id": "auto-verdict",
    "handoff": "verdict",
    "subject_id": "tsk_01M9WFNXD21PQERN8QGNJAJW09",
    "decision": "approve",
    "reason": "Decision model: approve at confidence 0.96 (threshold 0.90 for approve).",
    "decision_trace": {
      "decision_point": "gate:auto-verdict",
      "question": { "name": "verdict", "type": "choice", "instructions": "…", "criteria": { "approve": "…", "request_changes": "…", "reject": "…" } },
      "state_digest": "sha256:9f1c…",
      "decided_by": { "tier": "decision_model", "model": "typesafe-ai/jev" },
      "outcome": "approve",
      "fell_back": false,
      "thresholds": { "min_confidence": 0.8, "min_confidence_for": { "approve": 0.9 } },
      "attempts": [
        { "tier": "decision_model", "model": "typesafe-ai/jev", "outcome": "decided", "latency_ms": 412,
          "answer": { "type": "choice", "choice": "approve", "confidence": 0.96, "probabilities": { "approve": 0.973, "request_changes": 0.025, "reject": 0.002 } } }
      ]
    }
  }
}
```

Full, schema-valid records (decided by Jev, a fallback to the LLM, an escalation to a person, a triage decision with two traces, and the `gate_resolved` event) are in [`examples/minimal/decisions/`](../examples/minimal/decisions/). `tools/validate.py` checks them, with negative checks for the producer rules.

### 7.3 The same decisions as a ledger trace

One line per record, as a server's ledger would hold them (envelopes trimmed to the fields that matter here):

```jsonl
{"type":"event","body":{"kind":"gate_requested","subject_id":"tsk_A","data":{"gate_id":"auto-verdict","gate_kind":"automated","handoff":"verdict"}}}
{"type":"gate_decision","producer":{"component_id":"gate-auto-4c2e9a10","role":"gate"},"body":{"gate_id":"auto-verdict","decision":"approve","decision_trace":{"decided_by":{"tier":"decision_model","model":"typesafe-ai/jev"},"fell_back":false}}}
{"type":"event","body":{"kind":"gate_resolved","subject_id":"tsk_A","data":{"gate_id":"auto-verdict","gate_kind":"automated","handoff":"verdict","decision":"approve","decided_by_tier":"decision_model","timed_out":false}}}
{"type":"event","body":{"kind":"gate_requested","subject_id":"tsk_B","data":{"gate_id":"auto-verdict","gate_kind":"automated","handoff":"verdict"}}}
{"type":"gate_decision","producer":{"component_id":"gate-auto-4c2e9a10","role":"gate"},"body":{"gate_id":"auto-verdict","decision":"request_changes","decision_trace":{"decided_by":{"tier":"llm","model":"example/heavy-model"},"fell_back":true,"attempts":[{"tier":"decision_model","outcome":"unsure","reason":"confidence_below"},{"tier":"llm","outcome":"decided"}]}}}
{"type":"event","body":{"kind":"gate_requested","subject_id":"tsk_C","data":{"gate_id":"auto-verdict","gate_kind":"human","handoff":"verdict","escalated_from":"automated"}}}
{"type":"gate_decision","producer":{"principal":"release-manager@example.com"},"body":{"gate_id":"auto-verdict","decision":"approve","decision_trace":{"decided_by":{"tier":"human","principal":"release-manager@example.com"},"fell_back":true}}}
```

### 7.4 Events

- `gate_requested` and `gate_resolved` carry `data.gate_kind`. When an automated gate escalates to a person, the server writes a second `gate_requested` with `gate_kind: human` and `escalated_from: automated`, so the human gate wait and gate pings count it (measuring RFC, change 3).
- `gate_resolved` carries `data.decided_by_tier`.
- Decision traces are inside records, not separate events, so each decision has one home.

## 8. What the observer measures

Per `decision_point`, per model and per `factory_config_revision`, computed from `decision_trace` fields. These extend [section 3.6 of the measuring RFC](rfc-measuring-and-hill-climbing.md#36-agents-how-each-role-does-its-job).

| Metric | Definition | Default threshold |
|---|---|---|
| **Fallback rate** | Share of decisions with `fell_back: true`. | Informational per gate; alert when it doubles week over week. Above 40 % for 3 trains, propose retuning the tier-1 question or threshold. |
| **Human escalation rate** | Share of decisions with `decided_by.tier: human` at automated gates. Counted in gate pings. | ≤ 10 % per gate |
| **Tier-1 decided share** | 1 − fallback rate. The work the decision model saves. | Informational |
| **Tier-1 agreement** | On audited decisions, share where tier 1 and the LLM picked the same outcome. | ≥ 95 % |
| **Tier-1 calibration** | Expected calibration error of tier-1 `confidence` (or `noul` distance from 0.5) against the final outcome, using audited and escalated decisions as labels, in 10 bins. Brier score for `noul`. | ECE ≤ 0.05; Brier ≤ 0.1 |
| **Overturned decisions** | Tier-1 or LLM decisions later reversed: a gate approval whose task regresses within 7 days, a triage rejection whose fingerprint returns (triage misses), a person reversing on a later gate. | ≤ 2 % per decision point |
| **Abstain rate** | Share of LLM attempts with `reason: abstained`. | Informational; a high rate means the state lacks what the question needs |
| **Error rate** | Share of attempts with outcome `error`, by `reason`. | ≤ 1 % |
| **Decision latency** | p50 and p90 of summed attempt `latency_ms`, by tier that decided. | Tier 1 p90 ≤ 2 s |
| **Decision cost** | Summed attempt `usage.cost_usd` per decision, and the cost saved against all-LLM (count of tier-1 decisions × mean LLM cost). | Informational |

Thresholds are acceptance criteria of `SCN-FACTORY-DECIDE-*` scenarios, owned by the architect, as for every observer threshold.

The thresholds (`min_confidence`, `yes_at_least`, `no_at_most`) and the tier models are hill-climbing knobs. The bench (measuring RFC, section 4.2) SHOULD include decision cases with known outcomes, so a threshold change is scored on solve rate, fallback rate and overturned decisions together.

## 9. Protocol changes

Continuing the numbering of the measuring RFC's [section 7](rfc-measuring-and-hill-climbing.md#7-protocol-changes):

| # | Change | Schema |
|---|---|---|
| 17 | `$defs/DecisionQuestion`, `DecisionAnswer`, `DecisionAttempt` and `DecisionTrace`. | `common.schema.json` |
| 18 | Optional `decision_trace` on `gate_decision`. A trace whose `decided_by.tier` is `human` requires a human producer; a model or policy tier requires a component producer. | `gate-decision.schema.json` |
| 19 | Optional `decision_traces[]` on `triage_decision`, `task`, `validation`, `spec_change` and `feedback`. | those schemas |
| 20 | `gate_requested` and `gate_resolved` `data` gain `escalated_from`, `advice` and `decided_by_tier`. `state_changed` `data` MAY carry `decision_trace`. | `event.schema.json` |
| 21 | `gates[].decider` and `decision_points[]` in the factory configuration. | `decider-policy.schema.json` |
| 22 | Reserved `SCN-FACTORY-DECIDE-*` scenarios hold decider thresholds. | prose (scenario IDs) |

All are additive: a component that ignores them still conforms.

## 10. Harness follow-ups

Not done here; the harness is being changed separately.

1. A decider module in `factory/` that runs the ladder: TypeSafe-native and `/v1/decisions` adapters for tier 1, the existing local coding agent as tier 2 with the added `abstain` option, and `on_unsure` handling.
2. The automated gate component calls the decider and publishes `gate_decision` with `decision_trace`; human gates attach advice only.
3. Triage uses `triage:outcome` and `triage:scenario` through the decider before falling back to its agent prompt.
4. The server writes the escalation `gate_requested` (`gate_kind: human`, `escalated_from`) and `decided_by_tier` on `gate_resolved`.
5. The observer computes the section 8 metrics and adds a "Deciders" block to the scorecard.
6. Load `decider-policy.schema.json` when reading the factory configuration, and refuse a decider at a high-risk gate without its `spec_change`.
7. Copy the updated schemas from `schema/2026-12-17/` into `factory/schema/2026-12-17/`.

## 11. Open questions

- Should a decider be a separate role, so one decision service serves every component, or stay inside each component as here? Kept inside for now: no new role, and independence is easy to check.
- Should a tier-1 `decided` answer with high confidence at a gate skip the audit sample for low-risk scenarios entirely, to save cost?
- How should calibration labels be weighted when the LLM, not a person, is the label?

## Sources

- [Jev API reference, AI/ML API](https://docs.aimlapi.com/api-references/decision-models/typesafe/jev.md): `noul`, `choice`, `score`, `box`; answer fields.
- [AI Gateway Decision, Vercel](https://vercel.com/docs/ai-gateway/modalities/decision): the shared decision API, name mapping and the TypeSafe-compatible API.
- [AI Gateway Decision Fallbacks, Vercel](https://vercel.com/docs/ai-gateway/models-and-providers/decision-fallbacks): `confidenceBelow`, `probabilityBetween`, trigger reasons, LLM fallbacks without confidence.
- [How to use Jev confidence scores](https://flaviocopes.com/jev-confidence.md): what `confidence` measures; `noul` bands; no abstain output.
