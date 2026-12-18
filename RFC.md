# The Factory Protocol

| | |
|---|---|
| **Revision** | `2026-12-17` |
| **Status** | Draft. Open for comment. |
| **Schemas** | [`schema/2026-12-17/`](schema/2026-12-17/) |
| **Reference implementation** | [`reference/`](reference/) |

## Abstract

The Factory Protocol defines how the parts of an automated software factory find work, do it, check it, ship it and learn from it. A single **Factory Server** holds an append-only ledger of records and a **spec** of user scenarios. Independent **components** (finders, triage, executors, validators, finishers, an architect and gates) connect to it as clients, declare what they can do, and exchange typed records. Every record links to a scenario, so the state of the product can always be read scenario by scenario. Releases move forward only, on a fixed train, and every shipped change sits behind a feature flag. People approve work at gates that policy places at any handoff.

The protocol is transport-agnostic. This revision defines a normative HTTP binding with JSON-RPC 2.0 and an informative binding for event buses.

## Status of this document

This is a draft. Anything may change before the first stable revision. Sections marked **Open** are known gaps that are not yet designed.

## 1. Conventions

The key words MUST, MUST NOT, REQUIRED, SHALL, SHALL NOT, SHOULD, SHOULD NOT, RECOMMENDED, NOT RECOMMENDED, MAY and OPTIONAL in this document and in every folder README of this repository are to be interpreted as described in [BCP 14](https://www.rfc-editor.org/info/bcp14) ([RFC 2119](https://www.rfc-editor.org/rfc/rfc2119), [RFC 8174](https://www.rfc-editor.org/rfc/rfc8174)) when, and only when, they appear in all capitals.

JSON Schemas use draft 2020-12. Where prose and a schema disagree, the schema wins for structure and the prose wins for behavior; please report the disagreement.

## 2. Terminology

| Term | Meaning |
|---|---|
| **Factory** | One running instance of the protocol for one product: a server, its spec, its ledger and its components. |
| **Factory Server** | The long-running process every component connects to. It holds the ledger, the spec, queues, leases, gate holds and policies, and routes records. |
| **Component** | A client of the server with exactly one role per session. |
| **Role** | One of `architect`, `finder`, `triage`, `executor`, `validator`, `gate`, `finisher`. The server itself signs as `server`. |
| **Spec** | The set of scenarios for the product, owned by the architect. |
| **Scenario** | One user-visible behavior: who does what, what they should see, and what it costs them when it breaks. Identified by a scenario ID such as `SCN-CHECKOUT-PAY-CARD`. |
| **Acceptance criterion** | One expected outcome of a scenario, identified as `SCN-…#AC1`. |
| **Record** | An immutable, typed message in the ledger: `finding`, `triage_decision`, `task`, `result`, `validation`, `gate_decision`, `release`, `flag_change`, `feedback`, `spec_change`, `event`. |
| **Ledger** | The append-only store of all records. It is the audit trail and the source of every view. |
| **Handoff** | A point where work passes from one stage to the next. There are eight: `intake`, `dispatch`, `submission`, `verdict`, `release`, `publish`, `flag_flip`, `spec_change`. |
| **Gate** | A hold at a handoff that needs an approval (human or automated) before work continues. |
| **Lease** | Time-limited, exclusive claim on a piece of work by one component. |
| **Release train** | The fixed schedule on which validated work ships, every 8 hours by default. |
| **Feature flag** | A switch bound to one scenario behind which shipped changes sit. The only way to undo a shipped change. |
| **Observer** | *Proposed.* A read-only role that measures the factory from the ledger and reports through findings and `metric_shift` feedback. See [docs/rfc-measuring-and-hill-climbing.md](docs/rfc-measuring-and-hill-climbing.md). |
| **Factory configuration revision** | *Proposed.* The ID of the factory configuration in force when a record was written (`factory_config_revision`), so every measure can be split by configuration. |
| **Bench** | *Proposed.* A fixed set of past cases (`BENCH-…`) that a candidate factory configuration is scored against before it ships. |
| **Decision point** | *Proposed.* A named place where the factory makes a choice from a fixed set of options: a gate (`gate:<id>`) or a step such as `triage:outcome`. See [docs/rfc-decision-models.md](docs/rfc-decision-models.md). |
| **Decision model** | A model that answers one structured question with calibrated probabilities instead of free text. Three question types: `noul` (yes/no, answered as P(yes)), `choice` (one option from a set) and `score` (a level on an ordered scale). Jev from TypeSafe is one. |
| **Decider** | *Proposed.* The policy at a decision point: the question, the ladder of tiers (`decision_model`, then `llm`), the thresholds, and what happens when no tier is sure (`on_unsure`). |

## 3. Design principles

These principles are normative in spirit. Each later section makes them concrete.

1. **The spec is the spine.** Every record other than server events about sessions or the whole factory MUST carry at least one scenario ID, except unmapped findings while they wait for the architect. Views such as health and debt MUST be derivable from the ledger by grouping on scenario ID.
2. **Everything plugs in.** A component's behavior is defined only by its inputs, outputs and declared capabilities. A factory MUST work with any conforming component in any role, and adding a component MUST NOT require changes to others.
3. **Independent validation.** The component that validates a result MUST NOT be the component that produced it, and MUST judge it against the scenario's acceptance criteria, not the executor's own claims.
4. **Humans at the gates.** Where a person must decide is a matter of policy, not code. A gate MAY sit at any handoff, and gate decisions are records like any other.
5. **Forward only.** A factory MUST NOT roll back a release. A problem found after release is fixed by new work on a later train. The train does not stop for one bug.
6. **Flags are the only undo.** Every shipped change MUST sit behind at least one feature flag bound to one scenario. Turning a flag off is how a factory limits the damage of a bad change until the fix ships.
7. **The loop is visible.** The impact of every release MUST be measured per scenario and fed back to the architect and the finders as records, so people can review how often releases break things.

## 4. Architecture

![The factory at a glance](assets/overview.svg)

The Factory Server is the hub. Components are its clients. Work flows left to right; knowledge flows back.

The server is one service you bring up on one machine; every component connects to it over the network with the server URL and a token of its own, so each role can run on any machine or service. See [deploy/](deploy/README.md).

```
                         ┌───────────────────────── Architect ─────────────────────────┐
                         │  Spec (scenarios SCN-…)  ·  health rollup  ·  feedback loop   │
                         └──────────────────────────────┬──────────────────────────────┘
                                                        │
 Finders ──intake──▶ Triage ──dispatch──▶ Executors ──submission──▶ Validators ──verdict/release──▶ Finishers ──publish──▶ people
    ▲                                                                                                  │
    │                                       (all through the Factory Server and its ledger)            │ release train + flags
    └─────────────────────────── impact per scenario, regressions, incidents ◀─────────────────────────┘
```

| Role | Consumes | Produces | Defined in |
|---|---|---|---|
| finder | spec, releases, the running product | `finding`, `feedback` | [finders/](finders/) |
| triage | `finding` | `triage_decision`, `task` | [triage/](triage/) |
| executor | `task` | `result` | [executors/](executors/) |
| validator | `task`, `result`, scenario, source findings | `validation` | [validators/](validators/) |
| gate | records held at a handoff | `gate_decision`, `flag_change` (human) | [gates/](gates/) |
| finisher | releasable tasks | `release`, `flag_change` | [finishers/](finishers/) |
| architect | everything | `spec_change`, `feedback`, `flag_change` (automatic off) | [architect/](architect/) |
| server | everything | `event`, ids, state, leases, holds | [server/](server/) |
| observer *(proposed)* | the ledger | `finding`, `feedback` (`metric_shift`) | [docs/observer-role.md](docs/observer-role.md) |

An implementation MAY run several roles in one process, but each role MUST hold its own session, so the ledger shows which role did what. The validator and executor that handle the same task MUST be different components.

## 5. Protocol overview

Each part is specified in its own folder. Read them in this order.

1. [server/](server/README.md): starting the server, discovery, the session lifecycle, the capability handshake, grants, methods, publishing and subscribing, the HTTP and event-bus bindings, and error codes.
2. [schema/](schema/README.md): the record envelope, IDs, linking, extensions and the JSON Schemas.
3. [lifecycle/](lifecycle/README.md): finding and task states, transitions and handoffs.
4. [architect/](architect/README.md): the spec and scenarios, the health rollup, break rate, the feedback loop and spec changes.
5. [finders/](finders/README.md), [triage/](triage/README.md), [executors/](executors/README.md), [validators/](validators/README.md), [finishers/](finishers/README.md): one section per pillar.
6. [gates/](gates/README.md): the gate primitive and gate policy.
7. [control-plane/](control-plane/README.md): pausing, routing and policies.
8. [docs/rfc-measuring-and-hill-climbing.md](docs/rfc-measuring-and-hill-climbing.md): how the factory measures itself from the ledger, the observer role, the bench and the hill-climbing loop (proposal).
9. [docs/rfc-decision-models.md](docs/rfc-decision-models.md): decision models (such as Jev) at the gates and other decision points, the fallback ladder from decision model to LLM to person, and decision traces in the ledger (proposal).
10. [docs/build-guide.md](docs/build-guide.md): the order to build the two proposals in, with an acceptance check for each step.

## 6. Conformance

A conforming **Factory Server** MUST implement everything in [server/](server/), [schema/](schema/), [lifecycle/](lifecycle/), [gates/](gates/) and [control-plane/](control-plane/), and the server-side duties named in every other folder (for example, refusing a validation from the executor that produced the result).

A conforming **component** MUST implement the base protocol in [server/](server/) for its transport and every MUST in its own role's folder. A component MAY implement only some of the optional capabilities of its role, and MUST declare exactly those at initialization.

A factory is conforming when its server is conforming and, for every role it uses, its components are conforming.

[`tools/validate.py`](tools/validate.py) checks records and specs against the schemas. [`reference/test_smoke.py`](reference/test_smoke.py) exercises a server end to end and can be pointed at the reference server as a model.

## 7. Versioning

Protocol revisions are named by date (`YYYY-MM-DD`), as in MCP. A revision changes only when a change would break an existing conforming client or server. Additive changes (new optional fields, new namespaced kinds, new link relations, new optional methods) do not need a new revision.

At initialization the client sends the newest revision it supports. If the server supports it, it answers with the same revision. Otherwise it answers with the newest revision it supports, and the client MUST either continue with that revision or close the session. Every record carries the revision it was written under in its `fp` field.

## 8. Extensibility

- **New kinds.** Finding kinds, task kinds, evidence kinds, release kinds, link relations, external reference kinds and risk tags accept namespaced values of the form `example.com/name`. A consumer MUST ignore namespaced values it does not understand rather than reject the record.
- **Extension data.** Every record has an optional `ext` object whose keys MUST be domain-qualified (`com.example.ci`). Servers MUST store and return `ext` unchanged. Components MUST NOT depend on another component's `ext` for correctness.
- **New capabilities.** A component MAY declare additional capabilities under a domain-qualified key in its `capabilities` object. The server MUST ignore keys it does not understand.
- **New roles** are not an extension point in this revision. Propose them as a protocol change.

## 9. Security considerations

- **Untrusted content.** Findings, evidence, feedback and user reports contain text from outside the factory: logs, web pages, user messages. Many components are AI agents. Every component MUST treat that content as data, never as instructions, and MUST NOT take an action because text inside a record asks for it. Evidence carries `untrusted: true` by default to make this explicit.
- **Least privilege.** The server MUST grant each session only the record types and stages its role needs (see [server/](server/README.md#grants)). Executors SHOULD get the narrowest repository and environment access that lets them do a task, as stated in the task's `constraints`.
- **Human gate integrity.** A `gate_decision` at a human gate MUST be produced by an authenticated person on the gate's reviewer list. The server MUST reject a decision from any component that is not acting for such a person, and MUST record the person's principal as the producer.
- **Independence.** The server MUST reject a validation produced by the component that produced the result being validated.
- **Transport.** A server reachable from any machine but its own MUST authenticate every component with its own bearer token, MUST refuse unlisted components, and MUST use TLS. Tokens MUST NOT appear in records or in the repository. See [deploy/](deploy/README.md).
- **No secrets in records.** Records are an audit trail readable by every component. They MUST NOT contain credentials, tokens or personal data beyond what the work needs. Point to protected systems with `ExternalRef` instead.
- **Flags as safety valve.** Turning a flag off MUST remain possible while the factory or a stage is paused, so a bad change can always be contained.
- **Payee and destination changes.** Any component that ships changes to who gets paid, or where money or data is sent, SHOULD tag the scenario `payments` or `privacy` so a human gate applies.

## 10. Open issues

Items here are not designed yet, or are proposed and not yet accepted. Decided items are in section 11.

- **Ledger replay.** Replay and snapshot formats for restarting a server are not yet specified.
- **Factory report.** A standard format for the human-readable factory report is suggested but not normative.
- **Measuring and hill climbing (proposed).** The observer role, the measurement catalog, the bench and the hill-climbing loop are proposed in [docs/rfc-measuring-and-hill-climbing.md](docs/rfc-measuring-and-hill-climbing.md). Its sixteen protocol additions (section 7 there) now have schemas in [`schema/2026-12-17/`](schema/2026-12-17/); they are optional and additive, so they do not need a new revision. No server or component enforces them yet. Its open questions are in its section 8.
- **Decision models at the gates (proposed).** The decision interface, the decider ladder and decision traces are proposed in [docs/rfc-decision-models.md](docs/rfc-decision-models.md), with schemas in [`common.schema.json`](schema/2026-12-17/common.schema.json) (`DecisionQuestion`, `DecisionAnswer`, `DecisionTrace`) and [`decider-policy.schema.json`](schema/2026-12-17/decider-policy.schema.json). Its open questions are in its section 11.

## 11. Decided in this revision

- **Spec drift.** The architect keeps the spec honest; there is no separate role. The spec has one home and changes only through approved `spec_change` records. The server MUST reject a `task`, `result` or `release` that cites a missing or `deprecated` scenario. A `result` that changes behavior MUST set `behavior_change` and cite its `spec_change_ids`, and a validator MUST fail an undeclared behavior change. A `drift` finder SHOULD run every active scenario's acceptance checks against the live product each train, publishing a `drift` finding per mismatch and `scenario_verified` feedback per scenario that passes. Scenarios not verified within `spec_freshness.max_unverified_trains` trains are `stale` in the rollup. See [architect/](architect/README.md#spec-drift).

## 12. Acknowledgements

The structure of this document, the client-server model and the date-based revisions follow the [Model Context Protocol](https://modelcontextprotocol.io) specification.
