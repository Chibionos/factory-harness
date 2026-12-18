# Factory Protocol

**An open protocol for running a software factory: pluggable finders, executors, validators and finishers, one server they all plug into, and one scenario spec that everything links to.**

![The factory at a glance](assets/overview.svg)

Status: **Draft**, revision `2026-12-17`. Comments and pull requests are welcome, see [CONTRIBUTING.md](CONTRIBUTING.md).

## The idea in one minute

A software factory turns "something is wrong or missing" into "the fix is live and the right people know", with as little hand-holding as possible. The Factory Protocol defines the pieces and how they talk:

- **Finders** look for work: code problems, bugs found by exploring what was just merged, and incidents in production.
- **Triage** removes duplicates and ranks what's left by user impact.
- **Executors** do the work to a set standard.
- **Validators** check the work independently, against the scenario it is meant to serve, and confirm it closed a real gap.
- **Finishers** (the filter) ship validated work on a release train and tell the right people.
- The **Architect** sits over all of it. It owns the **spec**, a list of user scenarios, and shows the health and debt of every scenario.
- **Gates** let a person (or an automated check) approve work at any handoff, for example anything touching payments or privacy.

All of these are clients of one **Factory Server**, the way tools plug into an MCP server. You bring the server up, and each piece connects, says what it can do, and starts working. Adding a new finder or swapping an executor changes nothing else.

**The core idea: a small core and a library of plugins.** The server, ledger, spec and gates are a small core. Every other piece (finders, triage, executors, validators, finishers, the spec writer, the architect, where the spec is kept and where bugs are filed) is a **plugin**: a folder with a `plugin.json` and a program in any language that reads one JSON document (the spec, optional guidance, the work item) and prints one answer. Plugins are built separately in this one standard way and put together with configuration alone, so anyone can build one, share a library of them, and connect it, the way anyone can build and connect an MCP server. See [plugins/](plugins/README.md).

## Seven principles

1. **The spec is the spine.** Every scenario has an ID (`SCN-CHECKOUT-PAY-CARD`). Every finding, task, result, validation, release, flag and piece of feedback links to one. The architect's view is just a rollup by scenario.
2. **Everything plugs in.** Each piece is a client with a declared role and capabilities. The protocol fixes the inputs and outputs, not the implementation.
3. **Nobody marks their own homework.** Validators are independent of executors and judge against the scenario's acceptance criteria.
4. **Humans step in where it matters.** A gate can sit at any of eight handoffs, chosen by policy, not by code.
5. **Forward only.** Releases ride a train (every 8 hours by default). Nothing is rolled back. A bug found after release is fixed on the next train.
6. **Flags are the only undo.** Every shipped change sits behind a feature flag tied to one scenario. A bad bug turns one feature off, never the train.
7. **The loop is visible.** The impact of every release is measured per scenario and fed back to the architect and the finders, so everyone can see when things break too often.

## How the repo is organized

Read [RFC.md](RFC.md) first. It is the normative core and links to every part. Each folder covers one concept, with its own README and diagram.

| Folder | What it defines |
|---|---|
| [server/](server/) | The Factory Server: startup, discovery, sessions, the capability handshake, methods, publish and subscribe, transport bindings, errors |
| [schema/](schema/) | The record envelope, IDs, linking and the JSON Schemas for every message |
| [lifecycle/](lifecycle/) | States of a finding and a task, and the eight handoffs |
| [architect/](architect/) | The spec (scenarios), the health rollup, the feedback loop, flags at the scenario level |
| [finders/](finders/) | How to build a finder and what a finding must contain |
| [triage/](triage/) | Removing duplicates, mapping to scenarios and ranking by impact |
| [executors/](executors/) | Claiming tasks, leases and what a result must contain |
| [validators/](validators/) | Independent checking against acceptance criteria |
| [gates/](gates/) | The gate primitive: human or automated approval at any handoff |
| [finishers/](finishers/) | The release train, feature flags, release notes and telling the right people |
| [control-plane/](control-plane/) | Pausing, routing and policies |
| [plugins/](plugins/) | The plugin contract: how every piece is built, given the spec and guidance, wired with sinks and spec stores, and composed by configuration |
| [deploy/](deploy/) | Bringing a factory up with one command, a durable ledger, a token per component, TLS, and roles running on any machine |
| [reference/](reference/) | A runnable reference server and one stub client per role |
| [examples/minimal/](examples/minimal/) | A sample spec, factory config and one record of every type |
| [examples/plugins/](examples/plugins/) | Example plugins, each with a sample input |
| [docs/implementing-with-claude.md](docs/implementing-with-claude.md) | How to hand this protocol to Claude and get a working factory for your team |

## Try it

You need Python 3.10 or newer. The reference server uses only the standard library.

```sh
python3 reference/run_demo.py
```

This brings up a Factory Server on `localhost:8787`, connects one stub client per role, and runs a finding all the way through triage, execution, validation, a human gate, release on a train and feedback. In a second act a regression turns a flag off, and the fix rides the next train and turns it back on.

To run the server on its own and plug your own pieces in:

```sh
python3 reference/factory_server.py --config examples/minimal/factory.json --port 8787
python3 reference/stubs/finder.py --url http://127.0.0.1:8787
```

To check the examples against the schemas (needs `jsonschema` and `PyYAML`):

```sh
python3 tools/validate.py
```

## Open questions

- **Ledger replay.** How a server restarts from its ledger and snapshots is not specified yet.

Spec drift, once open, is now handled by the architect: one home for the spec, server checks, declared behavior changes, a drift finder every train and a freshness date per scenario. See [architect/](architect/README.md#spec-drift).

## License

Apache License 2.0. See [LICENSE](LICENSE).
