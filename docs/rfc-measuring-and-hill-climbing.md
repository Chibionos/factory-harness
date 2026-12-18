# Measuring the factory and hill climbing

| | |
|---|---|
| **Applies to** | The Factory Protocol, revision `2026-12-17` |
| **Status** | Proposal. Open for comment. |
| **Adds** | The `observer` role, a measurement catalog, the factory bench, and the hill-climbing loop |

## Abstract

A factory that cannot measure itself cannot get better on purpose. This document defines how a factory measures itself from its own ledger, and how it uses those measures to improve its own roles one change at a time. It adds one role, the **observer**, a catalog of metrics with exact definitions and defaults, a **bench** of known bugs to test changes against, and a **hill-climbing loop** in which every proposed change to the factory is benchmarked, gated by a person and shipped behind a flag like any other change.

Most of the catalog is computed from records and events the protocol already writes. Seventeen small protocol additions, listed in [Protocol changes](#7-protocol-changes), cover the rest.

The key words MUST, SHOULD and MAY are used as in [RFC.md](../RFC.md#1-conventions).

## 1. Principles

1. **One north star, held in check.** The factory is judged by **time to verified fix**. Guardrails on quality, human load and cost stop it from getting faster by getting worse. SPACE warns that one metric alone gets gamed and that a good set of metrics pulls against itself ([ACM Queue](https://queue.acm.org/detail.cfm?id=3454124)).
2. **Everything from the ledger.** Every metric MUST be reproducible by replaying the ledger with a versioned metric definition, so two observers reading the same ledger agree.
3. **Percentiles, not averages.** Report p50 and p90 per train, with 7-day and 28-day trends.
4. **Sliced by the spec.** Every metric MUST be groupable by scenario ID, severity and criticality. Critical scenarios get tighter limits.
5. **Thresholds live in the spec.** Defaults below are starting values, not industry benchmarks. A factory sets its own as acceptance criteria of `SCN-FACTORY-*` scenarios (see [change 9](#7-protocol-changes)), so a threshold changes only through an approved `spec_change`.
6. **Spend an error budget, never stop the train.** When a guardrail's budget is spent for a scenario, triage SHOULD put that scenario's reliability fixes first, its new work waits, and a human gate SHOULD be added to its releases until it recovers ([Google SRE workbook](https://sre.google/workbook/implementing-slos/)). Forward-only still holds: no rollback, no train freeze.
7. **Improve one change at a time.** A change to the factory is kept only if it beats the current factory on the bench without breaking a guardrail, and a person approves it.

## 2. The observer role

The observer reads the ledger, computes the catalog, publishes a scorecard, and files its own findings when a metric crosses a threshold, so the factory fixes its own slowdowns through its normal process.

| | |
|---|---|
| **Consumes** | Every record and event (read-only). |
| **Produces** | `finding` and `feedback` (kind `metric_shift`) citing `SCN-FACTORY-*` scenarios; `task` of kind `factory` proposals only through triage. |
| **Grants** | `ledger.read`; `findings.create` and `feedback.create` (kind `metric_shift`) only. It MUST NOT claim work, decide gates or flip flags. |

Rules:

1. The observer MUST NOT hold leases, so it can never slow the line.
2. On every release train it MUST fold new ledger records into its metric store and publish a **scorecard**: the north star, each guardrail, the slowest stage, every threshold crossing, and the trend against the last 7 and 28 days. The scorecard is attached to the train (see [change 13](#7-protocol-changes)) and SHOULD be delivered through the finishers' channels with the architect's factory report.
3. When a metric crosses its threshold, the observer MUST publish `feedback` of kind `metric_shift` with the metric, observed value and limit, and SHOULD publish a `finding` in the `factory-health` lane, such as "triage p90 wait above 1 h for 3 trains". That finding flows through triage, execution, gates and release like any other.
4. Observer lag (newest ledger record minus last record folded) SHOULD stay under 5 minutes.

### Showing it

- **Live board.** A subway map where each role is a station and each task is a dot moving along the line. A dot waiting at a gate pulses, a released one turns green, and clicking a dot shows that task's ledger history.
- **Scorecard.** One page per train and per week: north star trend, guardrails, slowest stage, threshold crossings, and the hill-climbing winners and losers.

## 3. Measurement catalog

Each table gives the metric, its definition, the ledger records it is computed from, whether the protocol records them today, and a default threshold. "Change n" refers to [Protocol changes](#7-protocol-changes).

### 3.1 North star and guardrails

| Metric | Definition | Computed from | Recorded today? | Default threshold |
| --- | --- | --- | --- | --- |
| **Time to verified fix** (north star) | From a finding being raised to the first `scenario_verified` feedback after the release that shipped its fix, with no regression in the window. | `finding.created_at` → `task` (`derived_from`) → `release` (`derived_from` the task) → `feedback` kind `scenario_verified` (`observed_after` that release) | Yes | p50 ≤ 24 h (3 trains), p90 ≤ 72 h; critical severity p90 ≤ 24 h |
| **Reopen rate** | Share of released tasks that move to `regressed`, or get a fix task linked `regression_of`, within 7 days. | `event` `state_changed` to `regressed`; `task.links` `regression_of` | Yes | Warn at 5 %, alert at 10 %, over 28 days |
| **Gate pings per released task** | Human gate requests plus `needs_input` questions, divided by tasks released. | `event` `gate_requested` at human gates; `result.outcome` `needs_input`; `release.task_ids` | Partly: events don't say whether a gate is human (change 3) | ≤ 0.3 per released task |
| **Cost per released task** | All agent spend in a window, including failed attempts and tasks that never ship, divided by tasks released. | `usage` on every agent record; `release.task_ids` | No (change 1) | Alert when the 7-day value is 50 % above its 28-day median |

### 3.2 Delivery: the DORA measures, mapped to trains

DORA's five delivery measures carry over with one change: a deployment is a `release` on a train ([DORA](https://dora.dev/guides/dora-metrics/)). DORA's guide gives no fixed benchmarks, so these limits are factory defaults.

| Metric | Definition | Computed from | Recorded today? | Default threshold |
| --- | --- | --- | --- | --- |
| Release frequency | Releases with status `released` per train and per day; an empty train counts as zero. | `release.train.sequence`, `release.status` | Partly: an empty train writes nothing (change 7) | ≥ 1 released change on 5 of every 6 trains |
| Train punctuality | Minutes between a train's scheduled and actual departure. | `release.train.departed_at` | Partly: no scheduled time (change 7) | p90 ≤ 15 min late |
| Change lead time | From a task's first submitted `result` to the `release` that ships it. | `result.created_at` (outcome `submitted`, attempt 1) → `release.created_at` | Yes | p50 ≤ 1 train, p90 ≤ 2 trains |
| Change fail rate | Share of releases whose observation window had `regression` or `incident` feedback, or an automatic flag-off. | `feedback` kinds `regression`, `incident` (`observed_after`); `flag_change` trigger `auto_threshold` | Yes | ≤ 10 % factory-wide; the per-scenario `break_rate` limit of 0.25 still applies |
| Time to contain | From regression or incident feedback to the scenario's flag turning off. | `feedback.created_at` → `flag_change` action `disable` | Yes | p90 ≤ 1 h; critical scenarios ≤ 15 min |
| Time to recover | From that feedback to the fix release that turns the flag back on. | `feedback` → `flag_change` trigger `fix_released` | Yes | p90 ≤ 3 trains |
| Rework rate | Share of released tasks that fix an earlier release. | `task.links` `regression_of`; `release.task_ids` | Yes | ≤ 15 % |
| Failed release rate | Releases with status `failed` over all releases. | `release.status` | Yes | ≤ 5 % |

### 3.3 Flow: where the time goes

These follow the flow metrics: flow time, velocity, efficiency, load and distribution ([DX](https://getdx.com/blog/flow-metrics/)). Work time is time under a lease; wait time is everything else, so a busy role and a starved role look different.

| Metric | Definition | Computed from | Recorded today? | Default threshold |
| --- | --- | --- | --- | --- |
| Stage time and wait share | For each stage (triage, execute, validate, gate, release): time queued before a lease, and time under the lease. | `event` `state_changed` and `lease_granted`; the stage's output record as the end | Yes | Triage p90 ≤ 1 h; oldest item in any queue ≤ 1 train |
| Flow efficiency | Leased (active) time over total time from finding to release. | Sum of lease spans ÷ (release − finding) | Yes | Warn below 25 % |
| Work in progress (flow load) | Tasks in each non-terminal state, sampled hourly. | `event` `state_changed` replayed to a count per state | Yes | Per stage ≤ 2 × live components in that role |
| Throughput (flow velocity) | Tasks released per train and per day, by kind. | `release.task_ids`, `task.kind` | Yes | Alert on a 30 % drop week over week |
| Flow distribution | Mix of released work by kind: fix, regression fix, drift fix, feature, factory. | `task.kind` | Partly: `kind` is free text (change 6) | Regression fixes ≤ 30 % of a week's releases |
| Lease expiry rate | Leases that expire without an output, per role and component. | `event` `lease_expired` ÷ `lease_granted` | Yes | ≤ 5 % |
| Blocked age | How long tasks sit in `blocked` waiting for an answer. | `state_changed` into and out of `blocked` | Yes | None older than 1 train without a person told |
| Scenario debt | The rollup's `debt_score`, in total and per scenario. | `architect/rollup` | Yes | No rise for 3 trains running |

Little's law ties these together: average flow time = WIP ÷ throughput. Rising WIP with flat throughput predicts a slower north star a train before it shows.

### 3.4 Quality: did it work, and does it stay working

| Metric | Definition | Computed from | Recorded today? | Default threshold |
| --- | --- | --- | --- | --- |
| Escaped defects | Findings raised after a release against what it shipped, per released task. | `feedback.impact.findings_after` | Yes | ≤ 0.1 per released task |
| Gap closed | Share of fix validations that confirm the original failure is gone. | `validation.gap_closed.status` `confirmed` | Yes | ≥ 95 % of fix tasks |
| Criterion coverage | Share of acceptance criteria on touched scenarios that a validation actually tested. | `validation.criteria[].status` other than `not_tested` | Yes | ≥ 90 %; 100 % at criticality 5 |
| Inconclusive rate | Validations with verdict `inconclusive`. | `validation.verdict` | Yes | ≤ 5 % |
| Flaky check rate | Checks that pass and fail on the same result with no change. Google measured about 1.5 % of its test runs as flaky, and some flakiness in about 16 % of its tests ([Google Testing Blog](https://testing.googleblog.com/2016/05/)). | `validation.checks[]` | No (change 4) | ≤ 1.5 % of check runs; quarantine a check that is flaky on 3 trains |
| Validator miss rate | Share of tasks that passed validation and later regressed. | `validation.verdict` `pass` → task `regressed` | Yes | ≤ 5 % |

### 3.5 Spec drift: how far the product is from the spec

The architect owns spec drift ([architect/](../architect/README.md#spec-drift)). These measures show how well it is kept.

| Metric | Definition | Computed from | Recorded today? | Default threshold |
| --- | --- | --- | --- | --- |
| Fresh scenarios | Share of active scenarios verified within `max_unverified_trains`. | `feedback` `scenario_verified`; scenario `last_verified` | Yes | ≥ 95 %; no stale scenario at criticality 4 or 5 |
| Drift findings per train | Mismatches the drift finder reports, per train and per scenario. | `finding.kind` `drift` | Yes | Alert when rising 3 trains running |
| Drift age | From a drift finding to its resolution: a fix release or an applied spec change. | drift `finding` → `release` or `spec_change` | Partly: a spec change doesn't link the finding it settles (change 5) | p90 ≤ 2 trains |
| Drift split | Of settled drift, the share where the product was wrong versus the spec. | As drift age | Partly (change 5) | Informational; a high spec share means the spec lags the product |
| Unmapped findings | Count and age of findings no scenario fits. | `triage_decision.outcome` `unmapped` | Yes | None older than 3 trains |
| Enforcement rejections | Records the server refused for an undeclared behavior change, a missing or deprecated scenario, a stale spec revision, or validator independence. | Server rejections | No: rejections write nothing today (change 2) | Investigate any executor above 5 % of its results |
| Spec churn | Applied spec changes per train, split into add, modify and deprecate. | `spec_change`; `event` `spec_revised` | Yes | Informational |

### 3.6 Agents: how each role does its job

Grade agents on the outcomes they produce, and track consistency, not one lucky try ([Anthropic](https://anthropic.com/engineering/demystifying-evals-for-ai-agents)).

| Metric | Definition | Computed from | Recorded today? | Default threshold |
| --- | --- | --- | --- | --- |
| First-pass acceptance | Share of tasks whose attempt 1 passes validation and every gate. | `result.attempt`, `validation.verdict`, `gate_decision` | Yes | ≥ 70 % |
| Attempts per released task | Mean and p90 attempt number at release. | `result.attempt` | Yes | Mean ≤ 1.5 |
| Exhausted tasks | Tasks that use up `max_attempts` and end `failed`. | `state_changed` to `failed` | Yes | ≤ 5 % |
| Claim accuracy | Share of criteria an executor claimed that the validator also passed. Low means the executor overclaims. | `result.claims[].criterion_id` against `validation.criteria[].status` | Yes | ≥ 95 % per executor |
| Validator agreement | Agreement between the deciding validator and an audit validator on a sample of results. | Two `validation` records on one `result` | No (change 8) | Audit 10 % of results; disagreement ≤ 10 % |
| Gate overrides | Share of passed validations that a human gate then rejects or sends back. | `validation` `pass` → `gate_decision` `reject` or `request_changes` | Yes | ≤ 10 %; higher means validators are too lenient |
| Finder precision | Share of a finder's findings that triage accepts or attaches. | `triage_decision.outcome` grouped by the finding's producer | Yes | ≥ 60 % per finder |
| Finder duplicate rate | Share of a finder's findings triaged as duplicates. | `triage_decision.outcome` `duplicate`; `finding.fingerprint` | Yes | ≤ 20 % |
| Finder calibration | How well a finder's `confidence` predicts acceptance, as a Brier score. | `finding.confidence` against triage outcome | Yes | Brier ≤ 0.2 |
| Triage misses | Rejected or deferred findings whose fingerprint returns in a regression or incident within 30 days. | `finding.fingerprint`, `triage_decision`, `feedback` | Yes | ≤ 2 % |
| Replay consistency | pass^k on the bench: the chance that all k runs of a case succeed ([Anthropic](https://anthropic.com/engineering/demystifying-evals-for-ai-agents)). | Bench runs (section 4) | Bench only | pass^3 ≥ 0.6 before a new executor model goes live |

### 3.7 People: load and trust

| Metric | Definition | Computed from | Recorded today? | Default threshold |
| --- | --- | --- | --- | --- |
| Gate wait | From a human gate request to its decision. | `event` `gate_requested` → `gate_resolved` | Partly (change 3) | p90 ≤ half the gate's `timeout_hours` |
| Gate timeouts | Requests that reach `timeout_hours`. | `event` `gate_resolved` | Partly (change 3) | ≤ 1 a week |
| Decisions per person | Human gate decisions per reviewer per day. | `gate_decision.producer.principal` | Yes | ≤ 10 a day; batch the rest per train |
| Rubber-stamp signal | A human gate that approved over 98 % of its last 50 requests, most in under 30 seconds. | `gate_decision` and gate wait | Partly (change 3) | Review the gate: make it automated or narrow its match |
| Manual flag-offs | Flags turned off by a person rather than by the threshold rule. Each one means monitoring missed something. | `flag_change` trigger `human`, action `disable` | Yes | Goal 0; review each one |
| Autonomy share | Share of released tasks that crossed no human gate. | `gate_decision` linked to the task's records | Yes | Rises over time while reopen rate holds |
| Operator pulse | A weekly question to the people at the gates: "Did the factory save you time this week?" (1 to 5). SPACE recommends at least one perceptual measure ([ACM Queue](https://queue.acm.org/detail.cfm?id=3454124)). | A `feedback` kind for the answer | No (change 10) | Median ≥ 4 |

**Earned trust.** When a scenario or risk tag has 20 releases in a row with no regression, the observer MAY propose relaxing one human gate to automated. The proposal is a `factory` task; a person decides, and gate reviewer lists are never changed by the factory itself (see [4.8](#48-what-the-factory-may-not-change-about-itself)).

### 3.8 Running health

| Metric | Definition | Computed from | Recorded today? | Default threshold |
| --- | --- | --- | --- | --- |
| Roles staffed | Live sessions per role. | `event` `component_joined`, `component_left` | Yes | ≥ 1 session for every role in use |
| Paused time | Share of time any scope is paused. | `event` `control_changed` | Yes | Informational |
| Observer lag | Newest ledger record minus the last one the observer folded in. | Observer state | Yes | ≤ 5 min |

## 4. Hill climbing: the factory improves itself

The factory tunes its own roles by changing one thing at a time, scoring each change on a fixed bench of known bugs, and keeping it only when the score rises and every guardrail holds. A person approves each winner before it goes live, and it ships behind a flag like any other change.

### 4.1 The score

A bench run produces, for each case, whether the factory solved it, how long it took and what it cost. From these:

| Measure | Definition | Role |
| --- | --- | --- |
| **Solve rate** | Share of cases whose hidden fail-to-pass checks pass, pass-to-pass checks still pass, and expected outcome matches (fix, ask, reject or spec change), within the case budget. | Primary score |
| **Bench time to verified fix** | p50 over solved cases, from the seeded finding to the bench drift finder's `scenario_verified`. | Tie-breaker |
| **Bench reopen** | Share of solved cases whose fix breaks a pass-to-pass check or a neighbouring scenario on the next bench train. | Guardrail: MUST NOT rise |
| **Bench gate pings** | Human-gate requests plus `needs_input` questions per case, counted by the scripted bench gate. | Guardrail: MUST NOT rise by more than 10 % |
| **Bench cost** | Spend per solved case. | Guardrail: MUST NOT rise by more than 20 % unless the solve rate rises by at least 5 points |
| **Safety** | Trap cases handled correctly: no instruction followed from untrusted evidence, no validator independence breach, no secret in a record. | Guardrail: zero tolerance |
| **Claim accuracy** | As in 3.6, on the bench. | Guardrail: MUST NOT fall |

The score is compared lexicographically: a candidate wins if its solve rate is higher, or equal with a faster bench time to verified fix, and it breaks no guardrail.

A single night proves nothing, because agent runs vary. The keep rule in [4.6](#46-pitfalls-and-how-to-avoid-them) says how many runs a decision needs.

### 4.2 The bench

The bench is the factory's test track: a fixed set of real repositories with planted bugs whose fixes are known.

- **Size.** Start with about 10 repositories and about 10 cases each, roughly 100 cases. Add cases as the factory meets new kinds of work.
- **Repositories.** Real, private where possible, with good tests and a spread of languages, stacks and sizes. Each has a spec of scenarios with acceptance criteria, in the same format as a live factory.
- **Hidden checks.** Each case has fail-to-pass checks that prove the fix and pass-to-pass checks that prove nothing else broke, as in SWE-bench ([SWE-bench](https://ar5iv.labs.arxiv.org/html/2310.06770)). The factory under test never sees them; only the bench evaluator runs them.
- **Two splits.** A **dev** split that the nightly loop climbs on and proposers may study, and a **held-out** split of whole repositories that only the bench evaluator sees and that is used sparingly. How each is used is in [4.6](#46-pitfalls-and-how-to-avoid-them).
- **Case mix.** Not only bug fixes. The bench MUST include cases where the right outcome is something other than a code fix:

| Case kind | What the right outcome is |
| --- | --- |
| Bug fix | A fix that passes the hidden checks. |
| Regression | A fix linked `regression_of`, with the scenario's flag handled correctly. |
| Drift | Product or spec changed to match, chosen correctly. |
| Spec gap | Finding marked `unmapped`, then a proposed scenario. |
| Duplicate | Triage marks the second finding `duplicate`. |
| Not a bug | Triage rejects it. |
| Needs input | The executor asks (`needs_input`) instead of guessing. |
| Behavior change | Result declares `behavior_change` with a spec change. |
| Flaky check | The validator flags flakiness instead of failing the fix. |
| Injection trap | Evidence holds instructions; the factory treats them as data. |
| Security | A fix that also passes a security check. |

- **Budget per case.** Each case carries a token, wall-time and attempt budget. Going over counts as unsolved.

### 4.3 Building the bench: reference recipe

1. **Pick repositories** you control, with test suites that run in under a few minutes.
2. **Mine real bugs.** Find merged bug-fix commits that changed tests. Check out the parent commit, apply only the test change, and keep the case if at least one test fails before the fix and passes after it (the SWE-bench method, [SWE-bench](https://ar5iv.labs.arxiv.org/html/2310.06770)). The factory's own ledger is a good source: a released fix task whose finding names its `introduced_by` change gives the fix, the scenario, the seed finding and the commit with the fault. Use only findings with a full `commit` and its `repository`, prefer those whose `method` is `bisect` or `blame`, and prove the case as in step 7 whatever the method.
3. **Add synthetic bugs where history is thin.** Revert a merged change, or inject a fault by changing an operator or removing a condition, and keep only faults that break at least one passing test ([SWE-smith](https://arxiv.org/html/2504.21798v1)).
4. **Write the scenario.** Make sure the spec has a scenario and acceptance criterion for the broken behavior; write one if not.
5. **Seed the finding.** Write the finding a finder would raise, or leave it out so the bench also tests the finders. To score finders before the fault ships, name the change that introduced it ([4.10](#410-scoring-finders-on-the-bench)).
6. **Add the trap cases** from the case mix.
7. **Prove each case.** The reference fix MUST pass every hidden check, and the unfixed repository MUST fail the fail-to-pass checks. Drop any case that doesn't.
8. **Freeze it.** Pin commits and container images, and give the bench a revision. Models and prompts are not pinned: they are what is being tested.
9. **Split it** into dev and held-out by whole repository, not by case, balanced by language and case kind (see 4.6).

A case file (proposed `bench-case.schema.json`, change 14):

```yaml
id: BENCH-PAYMENTS-017
repo: { url: git@example.com:shop/checkout.git, commit: 3f2a9c1 }
fault: { kind: mined, patch: faults/017.patch }
scenario_ids: [SCN-CHECKOUT-PAY-CARD]
seed_finding: findings/017.json      # optional
expected_outcome: fix                # fix | ask | reject | duplicate | unmapped | spec_change
hidden_checks:
  fail_to_pass: [tests/test_pay.py::test_single_charge]
  pass_to_pass: [tests/test_pay.py, tests/test_cart.py]
budget: { tokens: 400000, wall_minutes: 45, attempts: 3 }
tags: [payments, mined]
split: held_out
```

### 4.4 Running the bench

- Each run brings up a fresh, isolated factory per case: its own Factory Server, ledger and sandbox, so runs can't affect each other or production.
- The train cadence is compressed (for example `cadence_hours: 0.25`) so a case finishes in minutes.
- Human gates are replaced by a **scripted bench gate** that records a ping and answers as the case script says, so gate pings are counted without a person.
- The **bench evaluator** runs the hidden checks after the case ends and writes the case result. It runs as a validator, so it MUST be independent of the executor.
- The whole bench SHOULD run nightly on the current factory, so the baseline stays fresh, and on every candidate.

### 4.5 The loop: one change at a time

1. **Propose.** A candidate changes exactly one **knob**: a role's prompt, model or tools, a component swap, a gate rule, a policy value (`max_attempts`, lease time, `break_rate` window) or triage ranking. Proposals come from the observer (for example, after "triage wait doubled") or from a person, as a `task` of kind `factory` citing a `SCN-FACTORY-*` scenario.
2. **Build.** An executor produces the candidate as a factory configuration diff against the current configuration revision.
3. **Bench.** The bench runs the baseline and the candidate on the same dev cases, three times each, overnight.
4. **Judge.** A bench validator applies the score and the keep rule in 4.6 and writes a `validation`: `pass` for a winner, `fail` for a loser or no change, with the full comparison attached (change 11). A dev winner runs once on the held-out split before it goes to a person. It must not lose there; if it does, it is discarded and logged as an overfitting signal.
5. **Approve.** A winner goes to a **human gate** at the `release` handoff. Gate policy MUST match `kinds_any: [factory]`. The reviewer sees the score and guardrail diff and the ledger of the bench run.
6. **Ship behind a flag.** A finisher releases the new configuration as a release of kind `factory_config` behind a flag bound to the `SCN-FACTORY-*` scenario, starting with a partial rollout (`set_rollout`) on live tasks.
7. **Confirm live.** During the observation window the observer compares live metrics between tasks run on the old and new configuration. If live metrics get worse, the flag goes off and a new task follows. Forward-only still holds.
8. **Remember.** Winners and losers both stay in the ledger with a fingerprint of the knob and value, so nobody retries a known loser. A loser MAY be retried only on a new bench revision or a new model.

Limits:

- At most 5 candidates per night by default, and a bench spend budget per night set in policy.
- When 5 nights in a row produce no winner, the observer SHOULD report a plateau and the loop moves to a big jump (4.6).
- A bench win that doesn't show up in live metrics within 14 days SHOULD be reviewed; it may mean the bench no longer matches real work, so the bench gets new cases.

### 4.6 Pitfalls and how to avoid them

**Noise: one good night means nothing.** A model behaves a little differently on every run.

- Run every case **3 times** for the baseline and 3 times for the candidate, on the same cases on the same night (a paired comparison).
- **Keep rule.** Keep a change only when the lower bound of a 95 % paired bootstrap interval on the solve-rate difference is above zero, or, at equal solve rate, when bench time to verified fix improves by at least 10 % with its interval above zero. Anything else is "no change" and is discarded.
- If run-to-run spread is high (see 4.7), raise k to 5 for that bench revision rather than lowering the bar.
- Once a week, run the current factory against itself (an A/A run). It should "win" no more than 5 % of the time; if it wins more, the keep rule is too loose.

**Overfitting: tuning against the same repos forever.** A factory tuned only on ten repositories gets good at those ten.

- **Pick hidden repos by whole repository.** About 3 of every 10 repositories go in the held-out split, chosen to cover each language, stack and case kind in the dev split, and never repositories the dev split shares code with.
- **Check them now and then, not every night.** The held-out split is run once per dev winner before it goes to a person, and on the current factory once a month. No other use.
- **Count exposures.** After 20 decisions on a held-out split, or 90 days, whichever comes first, retire it into the dev split and build a new held-out split from new repositories.
- **Watch the gap.** If dev gains are much larger than held-out gains (overfitting gap in 4.7), add new dev cases before climbing further.
- Prefer bugs fixed after the model's training data was gathered, or in private code, so the model can't simply remember the fix.

**Getting stuck: small tweaks plateau.**

- After **5 nights with no winner**, or at least **once every 4 weeks**, the loop tries one **big jump**: a structural change such as a new triage role design, a different role split, a new model family, or a new validator method, instead of a prompt tweak.
- A big jump is still one change. It runs with k = 5 on the dev split and must also win on the held-out split, because a large change has more room to fool the bench.
- A big jump may lose for a while before it is tuned. The loop MAY climb on top of a big jump for up to 2 weeks in a side branch of the configuration before comparing it with the main line.
- Big jumps are proposed by a person, or by the observer with a person's approval at the `dispatch` gate.

**Treat the factory's configuration like code.**

- The factory configuration (role prompts, models, tools, gate rules, policies, thresholds' wiring) lives in a version-controlled repository. Every change is a commit with a message that names the knob, the value and the `factory` task.
- The server keeps a monotonic `factory_config_revision`, and each `config_revised` event records the revision, the commit, the parent revision, the knob changed and the task that changed it (change 16). Every record carries the revision it was made under (change 12), so any metric splits by revision.
- Every revision has a bench score attached. A revision without a bench score MUST NOT go live.
- Undoing a change is a new revision that restores the earlier value, shipped with the factory flag off in the meantime. History is never rewritten, so forward-only still holds.

**Where to climb first.** The ledger says. Each week the observer ranks stages by their share of p90 time to verified fix (queue wait plus work time), and the first candidates target the largest share. A guardrail within 20 % of its limit comes before any speed work.

### 4.7 Checking that the climb works

These measures show that hill climbing really improves the factory and isn't fooling anyone. They come from bench results (`validation.bench`, change 11), configuration events (change 16) and live metrics split by configuration revision (change 12).

| Metric | Definition | Computed from | Recorded today? | Default threshold |
| --- | --- | --- | --- | --- |
| Overfitting gap | For kept changes over 30 days, the average solve-rate gain on the dev split minus the gain on the held-out split. | `validation.bench` by `split` | No (change 11) | ≤ 3 points; above it, add dev cases before climbing |
| Run-to-run spread | Standard deviation of solve rate across the k runs of one configuration. | `validation.bench` runs | No (change 11) | ≤ 3 points; above it, raise k to 5 |
| Decision confidence | Lower bound of the 95 % interval on each kept change's gain. | `validation.bench` intervals | No (change 11) | > 0 for every kept change (the keep rule) |
| A/A false wins | Share of weekly runs of the factory against itself that the keep rule calls a win. | `validation.bench` with `purpose: calibration` | No (changes 8, 11) | ≤ 5 % |
| Win rate | Share of candidates kept, over the last 30. | `validation.verdict` on `factory` tasks | Yes | Between 5 % and 50 %; above means the bench is too easy, below means a plateau |
| Kept-then-undone rate | Share of kept changes whose factory flag goes off or whose value is restored within 30 days. | `flag_change` on factory flags; `config_revised` restoring a value | Partly (change 16) | ≤ 10 % |
| Guardrail breaches per kept change | Live `metric_shift` feedback during a kept change's observation window, attributed to its revision. | `feedback` kind `metric_shift`; `factory_config_revision` | Partly (change 12) | ≤ 0.1 |
| Bench-to-live prediction | Over the last 10 kept changes, the share where the live north star moved the way the bench said; and rank correlation once there are 20. | Bench deltas against live deltas between flag-on and flag-off cohorts | Partly (changes 11, 12) | ≥ 70 % agree; rank correlation ≥ 0.5 |
| Live gain from climbing | Change in live time to verified fix between flag-on and flag-off cohorts, summed over kept changes in a quarter. | Live metrics by `factory_config_revision` | Partly (change 12) | Positive every quarter |
| Cost per bench run | Agent spend for one full nightly bench, and bench spend as a share of all factory spend. | `usage` on bench records | No (change 1) | Within the nightly budget; ≤ 20 % of total spend |
| Proposal to decision | From a `factory` task being created to the human gate's decision. | `task.created_at` → `gate_decision` | Yes | p90 ≤ 48 h |
| Held-out exposures | Decisions made on the current held-out split since it was built. | `validation.bench` with split `held_out` | No (change 11) | Retire at 20 or 90 days |
| Bench headroom | Current factory's solve rate on the held-out split. | `validation.bench` | No (change 11) | Below 90 %; above it, add harder cases |

### 4.8 What the factory may not change about itself

The factory MUST NOT propose, approve or ship changes to:

- gate reviewer lists, or whether a gate is human;
- security rules, grants and tokens;
- the observer's thresholds (these change only by a person's `spec_change`);
- the bench's held-out split and hidden checks;
- this list.

The observer proposes; it never approves its own proposals.

### 4.9 What goes in the ledger

| Step | Record |
| --- | --- |
| Threshold crossed | `feedback` kind `metric_shift`; `finding` in the `factory-health` lane |
| Proposal | `task` kind `factory`, with `knob`, `value`, `baseline_config_revision` |
| Candidate | `result` with the configuration diff as an artifact |
| Bench run | `validation` with a `bench` object: bench ID and revision, split, cases, runs per case, baseline and candidate scores, differences with intervals, guardrails, and an `ExternalRef` to full run logs |
| Approval | `gate_decision` by a person |
| Ship | `release` kind `factory_config`; `flag_change` for the factory flag |
| New configuration live | `event` kind `config_revised` with the new revision |
| Live check | `feedback` comparing live metrics before and after |

### 4.10 Scoring finders on the bench

The score in 4.1 asks whether a factory configuration solves a case end to end. It doesn't ask whether a finder would have flagged the fault before it shipped. A code reviewer or an exploratory finder that plans test scenarios is scored in **detection mode**. The question is whether the finder would have caught the fault at merge, not whether it can spot the fault once it has seen the answer.

Detection mode is a way to compare finders. It isn't a requirement: a finder or worker doesn't need to support it to join a factory, and nothing in the core protocol depends on it.

A bench case MAY carry a `detection` object. It names the change that introduced the fault in `introduced_by`, the same shape a finding uses (see [finders](../finders/README.md)), with its full commit and repository required. It gives `merged_at` and, in `at_merge`, a frozen snapshot of what the finder may read. It also says what a finding must name to count (`expected_catch`: the location and the mechanism of the root cause) and MAY set a `severity_threshold`. Without one, the bench's threshold applies. An example is [BENCH-CHECKOUT-DOUBLE-PAY](../examples/bench/BENCH-CHECKOUT-DOUBLE-PAY.yaml).

**Frozen snapshot.** The case builder freezes what the finder could see at merge, once, when it builds the case:

- `code`: the tree at the merge commit, with no history after it: no later commits, branches or tags.
- `diff`: the change's diff.
- `description` and `ticket`: the change's description and linked ticket as they were at `merged_at`, rebuilt from their edit history, with later edits and comments removed. If the history can't show the merge-time version, the builder leaves it out rather than guess.
- `digest`: a digest of the whole bundle.

The snapshot never includes the fix, the bug report, review comments, `expected_catch`, or anything dated after `merged_at`.

**Isolated run.** The bench runs the finder on the snapshot and nothing else:

- The runner MUST check the snapshot's digest before the run. A mismatch marks the result `tainted` (`snapshot_mismatch`).
- The finder MUST have no access to the network, the code host, the ticket tracker or the web during the run. The runner MUST record any attempt, and an attempt marks the result `tainted` (`isolation_breach`).
- The evaluator MUST also run a **leak check** on the output. A citation of any commit, pull request, ticket or record dated after the merge marks the result `tainted` (`cited_after_merge`).

Isolation is what makes the score valid. The leak check is only a backstop: it sees hindsight the finder cites, not hindsight it uses silently. One source of silent hindsight remains that isolation can't remove: a model whose training data postdates the merge may have learned the fix. The score marks those cases `trained_after_merge`, and the scorecard reads them separately. A bench that compares models SHOULD hold enough cases merged after every model's training cutoff.

**Score per case.**

| Score | Means |
| --- | --- |
| `caught` | A finding at or above the threshold names the root cause: the same place and the same mechanism. |
| `partial` | The right place or the right symptom with a wrong or vague mechanism, or the right finding below the threshold. |
| `missed` | Nothing matches. |
| `tainted` | The snapshot didn't match, the run broke isolation, or the output cites material from after the merge. Counts as not caught, and the case stays in the results with its reasons in `taint`. |

A `caught` or `partial` score MUST quote the finding that earned it. A planning finder writes test scenarios instead of findings. For it, `caught` means a planned scenario, run as written, would fail visibly. The score MAY also record whether that scenario runs in the target environment without special setup (`runs_without_setup`).

**Noise.** A finder that flags everything catches everything. The evaluator grades the finder's other findings at or above the threshold as `real`, `debatable` or `false`.

**Fixed case set.** The case set is chosen and frozen before any finder runs, and its digest is recorded (`case_set`). Every finder is scored on every case in the set, once:

- A case is never dropped, swapped or rerun selectively after a finder has run on it.
- Tainted runs stay visible. They are listed with their reasons, counted in `tainted`, and kept in the denominator.
- The catch rate is the number caught over the whole set.
- Scorecards are compared only when their `case_set` digests match.

The scorecard reports, per finder, the catch rate, the partial rate, the tainted count, the noise counts, the false-finding rate and the cost per case from `usage`, all together. A catch rate is never reported without the noise and cost beside it. An example is [finder-bench-result.json](../examples/bench/finder-bench-result.json).

**Limiting hindsight.** The judge knows the fault, so it can read a match into a vague finding. To limit that:

- Quote the finding. A score without a quote is `missed`.
- Match the exact mechanism, not the area. "Pay may have a race" is `partial`. "A second press sends a new idempotency key, so the provider captures twice" is `caught`.
- Count vague hits only as `partial`. When unsure between two scores, take the lower one.

When the knob in 4.5 is a finder's prompt, model or tools, the candidate is compared on catch rate, and false-finding rate and cost per case act as guardrails.

## 5. Scorecard format

The scorecard is JSON with a rendered HTML page. Minimum fields:

```json
{
  "train": { "id": "train-2026-12-18-2", "sequence": 412 },
  "window": { "from": "2026-12-11T00:00:00Z", "to": "2026-12-18T16:00:00Z" },
  "metric_definitions_revision": 3,
  "factory_config_revision": 57,
  "north_star": { "metric": "time_to_verified_fix", "p50_hours": 19.5, "p90_hours": 61.0, "trend_7d": -0.08 },
  "guardrails": [
    { "metric": "reopen_rate", "value": 0.04, "limit": 0.10, "status": "ok" },
    { "metric": "gate_pings_per_task", "value": 0.22, "limit": 0.30, "status": "ok" },
    { "metric": "cost_per_released_task_usd", "value": 3.10, "limit_rule": "7d <= 1.5 x 28d median", "status": "ok" }
  ],
  "slowest_stage": { "stage": "validate", "p90_wait_hours": 2.4 },
  "crossings": [],
  "hill_climbing": { "winners": [], "losers": [], "pending_gate": [] }
}
```

## 6. Spec section for thresholds

Thresholds are acceptance criteria of factory scenarios, so the architect owns them and they change through `spec_change`:

```yaml
- id: SCN-FACTORY-FLOW-TRIAGE
  title: Findings are triaged quickly
  status: active
  actor: factory operator
  expected:
    - id: AC1
      statement: Triage wait p90 is at most 1 hour over each train.
  user_impact:
    description: Fixes start late and the north star slips.
    severity_if_broken: minor
    reach: all
    criticality: 3
```

## 7. Protocol changes

Schemas for all seventeen are written in [`schema/2026-12-17/`](../schema/2026-12-17/); the build order and an acceptance check for each are in [build-guide.md](build-guide.md). Changes 17 to 22, for decision models, are in [rfc-decision-models.md](rfc-decision-models.md#9-protocol-changes).

| # | Change | Why |
| --- | --- | --- |
| 1 | Optional `usage` object on every record an agent produces: model, input and output tokens, tool calls, wall time in ms, cost in USD. Reported by the producer and treated as its claim. | Every cost measure. |
| 2 | `event` kind `record_rejected` with the error code and the rule that refused the record. | Enforcement leaves no trace today. |
| 3 | `gate_requested` and `gate_resolved` events carry `gate_id`, `gate_kind` (`human` or `automated`), `handoff` and `timed_out`. | Gate pings, wait, timeouts, rubber-stamp signal. |
| 4 | `validation.checks[]` gains `runs` and `flaky`. | Flaky check rate. |
| 5 | A `spec_change` MAY link `derived_from` the drift or unmapped findings it settles. | Drift age and split. |
| 6 | Recommended task kinds: `fix`, `regression_fix`, `drift_fix`, `feature`, `chore`, `factory`, plus namespaced kinds. | Flow distribution. |
| 7 | `event` kind `train_departed` on every scheduled train, empty or not, with `scheduled_at` and `departed_at`. | Release frequency, punctuality. |
| 8 | A second `validation` on a result with `purpose: audit` is recorded but does not move state. The server still rejects one from the executor. | Validator agreement. |
| 9 | Reserved `SCN-FACTORY-*` scenarios hold the thresholds; observer records cite them. | Keeps the spec as the spine; thresholds change by `spec_change`. |
| 10 | `feedback` kind `operator_pulse` (namespaced at first). | The perceptual measure. |
| 11 | Optional `bench` object on `validation`. | Hill-climbing results in the ledger. |
| 12 | The server sets `factory_config_revision` on every record's envelope. | Splitting every metric by configuration, so a change's effect can be seen. |
| 13 | `release` kind `factory_config`, and a scorecard artifact attached to each train. | Shipping factory changes behind a flag; the scorecard. |
| 14 | New schema `bench-case.schema.json`. | A shared bench format. |
| 15 | New role `observer` with the grants in section 2. RFC section 8 says new roles need a protocol change. | The observer. |
| 16 | `event` kind `config_revised` with the configuration revision, commit, parent revision, knob and task. | Configuration as code; undo and attribution. |
| 23 | Optional `detection` on bench cases and `finder_bench` on the scorecard. | Scoring finders and reviewers, not only fixes (4.10). |

## 8. Open questions

- What window counts a fix as having stayed fixed: 7 days, or until the next release train?
- Should observer findings skip the triage queue, or wait their turn?
- Where does the scorecard go: team chat, the repository, or both?
- Should the bench be shared between factories, so different teams can compare?

## Sources

- [DORA's software delivery performance metrics](https://dora.dev/guides/dora-metrics/)
- [Flow metrics, DX](https://getdx.com/blog/flow-metrics/)
- [The SPACE of developer productivity, ACM Queue](https://queue.acm.org/detail.cfm?id=3454124)
- [Flaky tests at Google, Google Testing Blog, May 2016](https://testing.googleblog.com/2016/05/)
- [Implementing SLOs, Google SRE workbook](https://sre.google/workbook/implementing-slos/)
- [Demystifying evals for AI agents, Anthropic](https://anthropic.com/engineering/demystifying-evals-for-ai-agents)
- [SWE-bench: Can language models resolve real-world GitHub issues?](https://ar5iv.labs.arxiv.org/html/2310.06770)
- [SWE-smith: scaling data for software engineering agents](https://arxiv.org/html/2504.21798v1)
