# Gates

A payment fix can pass every test and still need a reviewer. Put that decision in policy so swapping the validator leaves the approval rule intact.

![The example policy holds payments for a reviewer. Work without matching tags skips that particular gate.](../assets/gate.svg)

Compare the [policy](../examples/minimal/factory.yaml) with a [reviewer’s decision](../examples/minimal/records/06-gate-decision.json). A human gate names who can approve, how many approvals count and what happens if nobody answers.

[Protocol](../RFC.md) · [Detailed diagram](diagram.svg) · [Next · Release](../finishers/)

## The eight handoffs

| Handoff | Holds | Typical use |
|---|---|---|
| `intake` | a finding before triage sees it | Findings from untrusted sources, such as public user reports. |
| `dispatch` | a new task before executors can claim it | Large or risky work: a person agrees it's worth doing. |
| `submission` | a result before validation | Rare. Spot-checking an executor. |
| `verdict` | a passing validation before it is accepted | Double-checking validators while you build trust in them. |
| `release` | accepted work before it can ride a train | **Recommended** for scenarios tagged `payments`, `privacy`, `security`, `auth`, `data_loss`. |
| `publish` | a finisher's announcement to people outside the factory | Customer-facing notes. |
| `flag_flip` | a feature flag changing state | **Recommended** for turning a flag back on in high-risk scenarios. |
| `spec_change` | a change to the spec | **Recommended** for every spec change. |

For `publish`, the finisher carries out the handoff itself, so it MUST call `gates/check` and MUST NOT announce until the answer is `clear`. For all other handoffs the server enforces the gate.

## Gate policy

```yaml
gates:
  - id: human-release-high-risk
    handoff: release
    kind: human                    # human | automated
    when:
      risk_tags_any: [payments, privacy, security, auth, data_loss]
      # also: kinds_any, severity_at_least, scenario_ids, evidence_level_below
    reviewers: [release-manager@example.com]
    quorum: 1                      # approvals needed
    timeout_hours: 24
    on_timeout: hold               # hold | reject
    on_reject: cancel              # cancel | return
```

| Field | Meaning |
|---|---|
| `id` | Name of the gate. Appears in every request and decision. |
| `handoff` | Where it sits. |
| `kind` | `human`: a person decides. `automated`: a gate component decides by its own checks. |
| `when` | Match rules, all of which must hold. `risk_tags_any` matches the risk tags of the subject's scenarios (and a task's own tags). `kinds_any` matches a finding's or task's kind, or a flag change's action. `severity_at_least` matches a finding's severity. `scenario_ids` matches listed scenarios. `evidence_level_below` matches a finding whose [evidence level](../finders/README.md#evidence-levels) is weaker than the one named, or that has none. It never matches other subjects. An empty `when` matches everything at that handoff. |
| `reviewers` | For human gates, who may decide. |
| `quorum` | How many approvals are needed. |
| `timeout_hours`, `on_timeout` | What happens when nobody decides in time: keep holding, or reject. |
| `on_reject` | `cancel` the subject, or `return` it for changes. |

When several gates match one move, the subject MUST pass all of them.

A server MUST refuse to start with a gate whose `when` names a rule it does not implement, or a value it does not know (such as an unknown evidence level). Ignoring a rule would apply a different policy from the one configured. A server lists the rules it implements in `server_capabilities.gate_when_rules` ([server](../server/README.md#the-capability-handshake)). A server built before this rule existed may ignore `when` keys it doesn't know, so a deployment that relies on a newer rule, such as `evidence_level_below`, SHOULD check that every server it runs lists that rule before turning the policy on.

A factory can use `evidence_level_below` at `intake` to ask for stronger proof. This gate holds `code_only` findings, and findings with no level, for a person:

```yaml
  - id: human-intake-code-only
    handoff: intake
    kind: human
    when: { evidence_level_below: consistent }
    reviewers: [release-manager@example.com]
```

With `when: { severity_at_least: major, evidence_level_below: reproduced }` instead, a major or critical finding waits for a person unless it was reproduced. A person can approve it or reject it.

## Read the example policy

A payments task reaches `release`. One listed reviewer must approve it. If nobody answers within 24 hours the task stays on hold. The [example configuration](../examples/minimal/factory.yaml) also has a separate rule for turning the payment flag back on. A release approval cannot satisfy that second request.

## How a gate works

1. A move crosses a handoff. The server checks every gate at that handoff.
2. If one matches, the server MUST put the subject in `awaiting_gate`, remember where it was going, write a `gate_requested` event and send `notifications/gate/requested`.
3. A gate component claims the request (`work/claim stage=review`) or lists open ones (`gates/pending`), shows it to a person or runs its checks, and publishes a `gate_decision`.
4. The server applies the decision:

| Decision | Subject |
|---|---|
| `approve` | Moves on to where it was going, once `quorum` approvals are in. |
| `request_changes` | A task goes to `changes_requested`. |
| `reject` | Per `on_reject`: `cancel` (terminal) or `return` (to `changes_requested`). A rejected flag change leaves the flag as it was. |

## Who may decide

- At a **human** gate, the `gate_decision` MUST come from an authenticated person on the gate's `reviewers` list. The gate component publishes on that person's behalf (`as_principal` in the reference binding) and the server records the person, not the component, as the producer. The server MUST reject decisions from anyone else.
- At an **automated** gate, a gate component with a declared check decides. Its decision is a record like any other.
- *Proposed:* an automated gate MAY declare a `decider`: a decision model (such as Jev) answers first, an LLM answers when it is not sure, and the gate escalates to a person or holds when neither is sure. The decision then carries a `decision_trace` saying which tier decided. At a human gate it can only advise. At an automated gate for a high-risk tag, using a decider requires explicit approval through a spec change. See [docs/rfc-decision-models.md](../docs/rfc-decision-models.md).
- No component may decide at a gate on its own work.

## Structure of a gate decision

Schema: [`gate-decision.schema.json`](../schema/2026-12-17/gate-decision.schema.json).

```json
{
  "type": "gate_decision",
  "scenario_ids": ["SCN-CHECKOUT-PAY-CARD"],
  "links": [{ "rel": "gates", "id": "tsk_01JFQ6W0M3A9S7D2F4G6H8J0KM" }],
  "body": {
    "gate_id": "human-release-high-risk",
    "handoff": "release",
    "subject_id": "tsk_01JFQ6W0M3A9S7D2F4G6H8J0KM",
    "decision": "approve",
    "reason": "Checked the sandbox run: one capture per order.",
    "conditions": ["Roll the flag out to 10% first."]
  }
}
```

## Capabilities of a gate component

```json
"capabilities": { "gate": { "kinds": ["human"], "channels": ["web-console", "team-chat"], "handoffs": ["release", "flag_flip", "spec_change"] } }
```

A human gate component is how people take part: a console, a chat bot or a review page. It MAY also let a listed reviewer flip a flag by hand (`flag_change` with trigger `human`).

Template: [`reference/stubs/gate.py`](../reference/stubs/gate.py).
