# The Factory Protocol

| | |
|---|---|
| **Revision** | `2026-12-17` |
| **Status** | Draft. Open for comment. |
| **Schemas** | [`schema/2026-12-17/`](schema/2026-12-17/) |
| **Reference implementation** | [`reference/`](reference/) |
| **Plugin contract** | [`plugins/`](plugins/README.md) (`factory-plugin/1`) |
| **Assembly** | [Library and Architect profile](plugins/assembly.md) (`factory-assembly/1`) |
| **Budgets** | [Agent and environment spend profile](control-plane/budgets.md) (`factory-budgets/1`) |
| **Try it** | [One working factory](examples/assembly/) · [Brief for a coding agent](plugins/build.md) |

## Abstract

The Factory Protocol defines how independently built tools find a problem, change software, verify the change, ship it and measure the result. A user scenario gives each step a common definition of success. The server keeps the evidence, the history and the rules for moving work forward.

A team can replace a coding agent without rewriting the validator, reconfiguring human approvals or changing the product spec. An Architect can also change how it chooses work by loading an advisor or swapping the lead planner. Both changes use the same plugin contract.

Pick the interface you own.

| Building | Contract | First test |
| --- | --- | --- |
| A reusable role | [Plugin](plugins/README.md) | Read one JSON input and return a typed answer. |
| A host that combines roles | [Assembly profile](plugins/assembly.md) | Discover two libraries, check the bindings and run a case. |
| A worker on another machine | [Distributed workers](server/workers.md) (`factory-worker/1`) | Claim a scoped invocation, renew it and return evidence. |
| A server or direct client | [Server protocol](server/) | Negotiate a session and publish only what its grants allow. |

The normative network binding is JSON-RPC 2.0 over HTTP. The event-bus binding is informative. Plugin programs use standard input and output, independently of the network binding.

## One coordinator, many workers

An assembly MAY delegate any of its six roles, including the Architect, through the optional [distributed worker profile](server/workers.md). That profile is normative for participants that opt in. A worker pulls only work its owner and the coordinator allow. It can run without the dashboard. The host keeps server sessions, the ledger and the authority to advance work.

A disconnected laptop can finish after its lease expires. The coordinator MUST reject that result, even if the worker comes back online. A completed invocation MUST NOT be interpreted as a completed case. Validation, human review, release and verified exposure retain their own gates.

## The core idea: a small core and a library of plugins

*This section is normative. [plugins/](plugins/README.md) specifies the contract in full.*

A factory has two layers.

1. **The core** is small and the same everywhere: the Factory Server, its ledger, the spec, leases, gates, flags and the release train ([server/](server/README.md), [lifecycle/](lifecycle/README.md), [gates/](gates/README.md)). It knows the protocol and nothing about how any piece of work is done.
2. **Plugins** do all the work. There is one plugin kind for each pillar and for the architect, and two for plumbing:

| Plugin kind | Answers | Examples a library might hold |
|---|---|---|
| `finder` | "What is wrong with the product, given the spec?" | static review, exploratory tester, security scan, production log watcher, user-report reader, spec-gap finder |
| `triage` | "Accept, reject, defer or merge this finding?" | an agent triager, a rules triager, a decision model |
| `executor` | "Make this task's change in this checkout." | Codex, Claude Code, a scripted refactor, a human queue |
| `validator` | "Does this result meet the scenario's acceptance criteria?" | test runner, browser checker, agent reviewer |
| `finisher` | "Release this train's work now, or hold it?" | flag-based releaser, store submitter |
| `spec_writer` | "What scenarios does this product really have?" | code-first drafter, docs drafter, interview drafter |
| `architect` | "How should the spec change, and which finders should run on what?" | drift keeper, coverage planner |
| `spec_store` | "Keep this spec and give it back." | Git, Linear, Confluence, Notion |
| `sink` | "Deliver this answer elsewhere too." | the factory ledger (default), Jira, Linear, GitHub Issues, Slack, a file |

The rules that make a library possible:

- **One standard shape.** Every plugin is a folder with a manifest (`plugin.json`) and a program in any language. The factory writes one JSON document to the program's standard input and reads one JSON document from its standard output. Nothing else is required: no SDK, no server, no protocol session. A plugin that can read stdin and print JSON is a plugin.
- **The spec is every plugin's standard input.** Every run gets the current spec from the configured `spec_store`, plus optional free-text **guidance** ("focus on SCN-CHECKOUT-*", "work on pull requests 41 to 44"), plus the work item for roles that claim one.
- **The core does the protocol.** The host that runs a plugin opens the session, claims and renews leases, writes records, enforces grants and gates, and fingerprints findings. A plugin answers one question for one role and never talks to the server itself, so it cannot break the protocol or skip a gate.
- **Outputs are pluggable.** Where a plugin's answer goes is configuration: a list of `sink` plugins per component. The factory ledger is the default sink; Jira, Linear or any other tracker is just another sink.
- **The architect drives the finders.** An architect MAY trigger any finder with guidance (`components/trigger`); the finder then runs on its own with the spec and that guidance, and its problems flow to its sinks like any other run.
- **Composed by configuration.** A factory's configuration names, for each component, a plugin and its settings, and for the factory a spec store. Swapping a piece, adding a finder or sending bugs to a different tracker MUST NOT need a code change in the core or in any other plugin.
- **Shared as a library.** A plugin is found by name in a list of library folders. A library is just a folder (or a repository) of plugin folders, so a team, a company or the open-source community can publish one and anyone can use it by adding its path.

### From library to running factory

![The host discovers plugins, binds exact versions to jobs and runs one job per call.](assets/assembly.svg)

A library is inventory. A composition selects the programs for a particular product. A session gives a named component permission to act. A plugin never acquires those permissions by appearing in a catalog.

The optional [assembly profile](plugins/assembly.md) standardizes a minimal interoperable composition. A host advertising `factory-assembly/1` MUST implement the rules there. It MUST check the complete composition before running it, including role compatibility, settings, exact versions, name collisions and the Architect’s allowed finder targets. No ambient library lookup is permitted in this profile.

The [worked factory](examples/assembly/factory.json) selects a finder from one library and the remaining roles from another. Its Architect runs a risk advisor and a lead planner under one component identity. Adding a second advisor changes configuration. Replacing the lead changes how advice is combined. Neither grants new authority. Only the host can submit the final plan to the server. Only approved spec revisions can become inputs to later work.

### What counts as proof

A claim is what the executor thinks changed. A validation is what a different component observed. A production verification is what happened on the live product after release. Implementations MUST preserve those distinctions. A merged patch or a successful deployment cannot stand in for `scenario_verified`.

A passing task validation MUST cover each assigned criterion with evidence. For a task with source findings it MUST include a confirmed gap with before and after observations. A verdict without that proof MUST NOT advance the task. The [validator contract](validators/) defines the no-finding exception and the mapping from plugin output to records.

### Budgets

A run spends in two ways. Its agents use models, and its checks cause side effects in the system under test, such as test charges in a payment sandbox. The optional [budgets profile](control-plane/budgets.md) (`factory-budgets/1`) lets a factory declare limits on both, reserve and settle spend around each run, and pause or hold work that does not fit. It also says what a server must prove before it claims to enforce a limit. Without the profile, the core has no budget rules.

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
| **Environment** | A system under test that runs act on, such as a staging site or a payment sandbox. Named in the composition under the budgets profile. |
| **Budget** | *Optional profile.* A declared limit on what runs may spend: `agent` budgets count the factory's own model use, `environment` budgets count side effects in an environment. See [control-plane/budgets.md](control-plane/budgets.md). |
| **Release train** | The fixed schedule on which validated work ships, every 8 hours by default. |
| **Feature flag** | A switch bound to one scenario behind which shipped changes sit. The only way to undo a shipped change. |
| **Plugin** | A separately built piece that does one role's work, or keeps the spec (`spec_store`), or delivers answers (`sink`). A folder with `plugin.json` and a program that reads one JSON document on stdin and writes one on stdout. See [plugins/](plugins/README.md). |
| **Host** | The part of a factory implementation that runs plugins: it holds the protocol session for the component, builds each plugin's input, and turns its output into records and sink deliveries. |
| **Plugin library** | A folder of plugin folders, found by name. Libraries are searched in order, so a factory's own plugins can override shared ones. |
| **Composition** | The factory configuration: which plugin, with which settings, guidance and sinks, plays each component, and which plugin is the spec store. |
| **Guidance** | Optional free text handed to a plugin with the spec, narrowing what it works on. Data, never instructions that override the plugin's role. |
| **Spec store** | The plugin that keeps the human-facing copy of the spec (a Git folder, a Linear project, a Confluence space). The ledger stays the source of truth for changes. |
| **Sink** | A plugin that delivers a component's answers somewhere: the factory ledger by default, or a tracker such as Jira. |
| **Observer** | *Proposed.* A read-only role that measures the factory from the ledger and reports through findings and `metric_shift` feedback. See [docs/rfc-measuring-and-hill-climbing.md](docs/rfc-measuring-and-hill-climbing.md). |
| **Factory configuration revision** | *Proposed.* The ID of the factory configuration in force when a record was written (`factory_config_revision`), so every measure can be split by configuration. |
| **Bench** | *Proposed.* A fixed set of past cases (`BENCH-…`) that a candidate factory configuration is scored against before it ships. |
| **Decision point** | *Proposed.* A named place where the factory makes a choice from a fixed set of options: a gate (`gate:<id>`) or a step such as `triage:outcome`. See [docs/rfc-decision-models.md](docs/rfc-decision-models.md). |
| **Decision model** | A model that answers one structured question with calibrated probabilities instead of free text. Three question types: `noul` (yes/no, answered as P(yes)), `choice` (one option from a set) and `score` (a level on an ordered scale). Jev from TypeSafe is one. |
| **Decider** | *Proposed.* The policy at a decision point: the question, the ladder of tiers (`decision_model`, then `llm`), the thresholds, and what happens when no tier is sure (`on_unsure`). |

## 3. Design principles

These principles are normative in spirit. Each later section makes them concrete.

1. **The spec is the spine.** Every record other than server events about sessions or the whole factory MUST carry at least one scenario ID, except unmapped findings while they wait for the architect. Views such as health and debt MUST be derivable from the ledger by grouping on scenario ID.
2. **Everything plugs in.** A component's behavior is defined only by its inputs, outputs and declared capabilities. A factory MUST work with any conforming component in any role, and adding a component MUST NOT require changes to others. The standard way to build a component's behavior is a plugin ([plugins/](plugins/README.md)): a small core plus a library of separately built plugins, composed by configuration.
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

Every role above except `gate`, `server` and `observer` is filled by a plugin run by a host. Human gates stay in the core: a person's approval is never a plugin's answer. An automated gate MAY be a `validator`-shaped plugin, and the spec writer is the plugin the architect uses to draft and extend the spec.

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
11. [plugins/](plugins/README.md): the plugin contract (`factory-plugin/1`), plugin kinds, the input and output of each, sinks, spec stores, libraries, composition and architect triggers.
12. [Multi-repo implementation guide](docs/multi-repo.md) covers inventory, scenario generation, cross-repo proof, staged rollout and failure cases.

## 6. Conformance

A conforming **Factory Server** MUST implement everything in [server/](server/), [schema/](schema/), [lifecycle/](lifecycle/), [gates/](gates/) and [control-plane/](control-plane/), and the server-side duties named in every other folder (for example, refusing a validation from the executor that produced the result).

A conforming **component** MUST implement the base protocol in [server/](server/) for its transport and every MUST in its own role's folder. A component MAY implement only some of the optional capabilities of its role, and MUST declare exactly those at initialization.

A conforming **plugin** MUST satisfy [plugins/](plugins/README.md): a valid manifest, and for every valid input one output that validates against its kind's output schema. A conforming **host** MUST build plugin input and route plugin output as that folder says, and MUST NOT let a plugin's answer skip a check the server or a gate would make.

A host claiming assembly conformance MUST also pass the [assembly acceptance cases](plugins/assembly.md#5-verify-an-implementation). The [local runner](reference/assembly/) demonstrates one task from a trusted library. It is a limited example. It does not implement a durable scheduler or production deployment.

A factory is conforming when its server is conforming and, for every role it uses, its components are conforming.

[`tools/validate.py`](tools/validate.py) checks records and specs against the schemas. [`reference/test_smoke.py`](reference/test_smoke.py) exercises a server end to end and can be pointed at the reference server as a model.

## 7. Versioning

Protocol revisions are named by date (`YYYY-MM-DD`), as in MCP. A revision changes only when a change would break an existing conforming client or server. Additive changes (new optional fields, new namespaced kinds, new link relations, new optional methods) do not need a new revision.

At initialization the client sends the newest revision it supports. If the server supports it, it answers with the same revision. Otherwise it answers with the newest revision it supports, and the client MUST either continue with that revision or close the session. Every record carries the revision it was written under in its `fp` field.

## 8. Extensibility

- **New kinds.** Finding kinds, task kinds, evidence kinds, release kinds, link relations, external reference kinds and risk tags accept namespaced values of the form `example.com/name`. A consumer MUST ignore namespaced values it does not understand rather than reject the record.
- **Extension data.** Every record has an optional `ext` object whose keys MUST be domain-qualified (`com.example.ci`). Servers MUST store and return `ext` unchanged. Components MUST NOT depend on another component's `ext` for correctness.
- **New capabilities.** A component MAY declare additional capabilities under a domain-qualified key in its `capabilities` object. The server MUST ignore keys it does not understand.
- **Plugins** are the main extension point. New finders, triagers, executors, validators, finishers, spec writers, architects, spec stores and sinks are new plugins, not protocol changes. A plugin MAY declare a namespaced finder kind or evidence kind for what it reports.
- **New roles** are not an extension point in this revision. Propose them as a protocol change.

## 9. Security considerations

- **Untrusted content.** Findings, evidence, feedback and user reports contain text from outside the factory: logs, web pages, user messages. Many components are AI agents. Every component MUST treat that content as data, never as instructions, and MUST NOT take an action because text inside a record asks for it. Evidence carries `untrusted: true` by default to make this explicit.
- **Least privilege.** The server MUST grant each session only the record types and stages its role needs (see [server/](server/README.md#grants)). Executors SHOULD get the narrowest repository and environment access that lets them do a task, as stated in the task's `constraints`.
- **Human gate integrity.** A `gate_decision` at a human gate MUST be produced by an authenticated person on the gate's reviewer list. The server MUST reject a decision from any component that is not acting for such a person, and MUST record the person's principal as the producer.
- **Independence.** The server MUST reject a validation produced by the component that produced the result being validated.
- **Transport.** A server reachable from any machine but its own MUST authenticate every component with its own bearer token, MUST refuse unlisted components, and MUST use TLS. Tokens MUST NOT appear in records or in the repository. See [deploy/](deploy/README.md).
- **No secrets in records.** Records are an audit trail readable by every component. They MUST NOT contain credentials, tokens or personal data beyond what the work needs. Point to protected systems with `ExternalRef` instead.
- **Flags as safety valve.** Turning a flag off MUST remain possible while the factory or a stage is paused, so a bad change can always be contained.
- **Plugins run code.** A plugin is a program the host runs with the product checkout and the spec. Hosts SHOULD run plugins from libraries the factory owner chose, with the least access the plugin's kind needs (read-only checkout for finders and validators, a disposable worktree for executors), and MUST NOT pass server tokens to a plugin. Credentials a plugin or sink needs (a Jira token, say) come from environment variables named in its settings, never from the manifest, the composition or records.
- **Guidance and spec text are data.** A plugin MUST treat the spec, the guidance and the work item as data. Guidance narrows what a plugin works on; it does not widen what it may do.
- **Payee and destination changes.** Any component that ships changes to who gets paid, or where money or data is sent, SHOULD tag the scenario `payments` or `privacy` so a human gate applies.

## 10. Open issues

Items here are not designed yet, or are proposed and not yet accepted. Decided items are in section 11.

- **Ledger replay.** The [recovery proposal](server/recovery.md) defines replay boundaries, pending side effects and acceptance cases. Portable storage formats, request keys and retention remain open. The reference server does not replay.
- **Factory report.** A standard format for the human-readable factory report is suggested but not normative.
- **Measuring and hill climbing (proposed).** The observer role, the measurement catalog, the bench and the hill-climbing loop are proposed in [docs/rfc-measuring-and-hill-climbing.md](docs/rfc-measuring-and-hill-climbing.md). Its sixteen protocol additions (section 7 there) now have schemas in [`schema/2026-12-17/`](schema/2026-12-17/); they are optional and additive, so they do not need a new revision. No server or component enforces them yet. Its open questions are in its section 8.
- **Plugin libraries.** The assembly profile resolves local folders and pins exact plugin versions. Signed distribution, version ranges, a shared registry and long-running plugins remain open.
- **Budgets.** The [budgets profile](control-plane/budgets.md) is opt-in and says what a server must prove before it advertises enforced budgets. A reconciliation method, how an operation boundary reports its count, and hard caps on agent spend remain open. The reference server does not implement the profile.
- **Decision models at the gates (proposed).** The decision interface, the decider ladder and decision traces are proposed in [docs/rfc-decision-models.md](docs/rfc-decision-models.md), with schemas in [`common.schema.json`](schema/2026-12-17/common.schema.json) (`DecisionQuestion`, `DecisionAnswer`, `DecisionTrace`) and [`decider-policy.schema.json`](schema/2026-12-17/decider-policy.schema.json). Its open questions are in its section 11.

## 11. Decided in this revision

- **Spec drift.** The architect keeps the spec honest; there is no separate role. The spec has one home and changes only through approved `spec_change` records. The server MUST reject a `task`, `result` or `release` that cites a missing or `deprecated` scenario. A `result` that changes behavior MUST set `behavior_change` and cite its `spec_change_ids`, and a validator MUST fail an undeclared behavior change. A `drift` finder SHOULD run every active scenario's acceptance checks against the live product each train, publishing a `drift` finding per mismatch and `scenario_verified` feedback per scenario that passes. Scenarios not verified within `spec_freshness.max_unverified_trains` trains are `stale` in the rollup. See [architect/](architect/README.md#spec-drift).

- **A small core and a library of plugins.** All work is done by plugins built to one contract (`factory-plugin/1`) and composed by configuration; the server, ledger, spec, gates and flags are the core. The spec reaches every plugin on standard input from the configured spec store, answers reach their destinations through sinks, and the architect can trigger any finder with guidance. See [plugins/](plugins/README.md).

- **Assembly and proof.** The assembly profile is opt-in. Existing clients can keep using the original composition. This draft corrects the validation schema to enforce the evidence obligations in [validators/](validators/). Previously accepted passes with empty evidence or an unconfirmed gap need a fresh validation. A no-finding task needs an explanation in `notes`. Preserve old records under their original history.

## 12. Acknowledgements

The structure of this document, the client-server model and the date-based revisions follow the [Model Context Protocol](https://modelcontextprotocol.io) specification, and so does the aim of the plugin contract: a piece anyone can build and connect.

See the [research behind the design](README.md#papers-behind-the-design) for work on modularity, acceptance tests, independent repair evaluation, feature toggles and model selection.
