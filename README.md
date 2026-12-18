# Factory Protocol

I want to swap the agent that writes a fix without changing how we prove it works or who gets to ship it.

Factory Protocol is an open draft for running a software factory. Plugins find bugs, fix them, check the fixes and ship them. One server keeps the history of each user scenario, from the first bug report to what happened in production.

[Read the RFC](RFC.md) · [Run the demo](#run-the-demo) · [Assemble a factory](#assemble-a-factory)

## I hit Pay twice. How many times did you charge me ?

An agent opens a PR for a double charge. CI passes. I still want to see what happened to the money.

The [checkout spec](examples/minimal/spec.yaml) gives us a test. Press Pay twice on the same order. Check that the payment provider captured the amount on the button exactly once.

![For the same order, pressing Pay twice produces two charges before the fix and one after it.](assets/checkout.svg)

The [executor](executors/) submits the patch. An [independent validator](validators/) checks the original payment logs and replays the double press on the patched build. The same scenario ID ties the [original finding](examples/minimal/records/01-finding.json), the [proposed fix](examples/minimal/records/04-result.json) and the [before and after evidence](examples/minimal/records/05-validation.json) together.

## Run the demo

Run this from the repo root with Python 3.10 or newer. No packages to install.

```sh
python3 reference/run_demo.py
```

A local server and seven stub clients simulate two releases, including reviewer approvals. Watch what happens **after the first task closes**.

A retry after a timeout charges the customer again. The architect disables the card payment flag. Triage opens a new task for the regression.

![The flag is on for train 1, switches off at the regression, stays off when train 2 ships the fix and comes back on after approval.](assets/recovery.svg)

The [example policy](examples/minimal/factory.yaml) requires separate approvals to ship the fix and to turn card payments back on.

Releases go out on a [fixed schedule](finishers/), every eight hours by default. The protocol rules out rollbacks. Every change ships behind a scenario flag. Turning it off can prevent another double charge. It can’t refund the last one.

## How the pieces fit

![The architect maintains the spec. Finders, triage, executors, validators and finishers share one Factory Server. Gates control handoffs and production feedback goes back to the architect and finders.](assets/overview.svg)

The [server](server/) records each handoff in an append-only ledger. Policy decides which of the [eight handoffs](lifecycle/) need a [human or automated check](gates/).

The [architect](architect/) owns the spec and groups the records by scenario. For card payments, I can see what’s broken, how often releases broke it and when we last checked it in production. If the spec and the product disagree, the architect decides which one needs to change.

## Assemble a factory

The [working example](examples/assembly/) uses two plugin libraries. An Architect advisor spots an accessibility scenario. The lead picks a finder. The finder spots a missing image label, an executor adds it and a separate validator reads the HTML before and after.

![The host reads manifests, binds exact plugin versions and runs one job per call.](assets/assembly.svg)

With `jsonschema` installed, check the bindings and run the example from the repo root.

```sh
python3 -m reference.assembly check examples/assembly/factory.json
python3 -m reference.assembly demo examples/assembly/factory.json
```

The patch is real. It lives in a temporary copy. The release is simulated. Try changing the executor’s label to the wrong value in [factory.json](examples/assembly/factory.json). The validator should stop the release.

To change how the factory picks work, [configure the Architect](architect/README.md#configure-or-replace-the-architect). Swap the lead or add advisors. The host checks the final plan against the allowed finder names.

## Build a plugin

A plugin is a `plugin.json` and a program in any language. Read one JSON document from stdin. Write one answer to stdout.

Run the [same finder](examples/plugins/missing-alt-text/) on its own from the repo root. This input maps the issue to the card payment scenario.

```sh
cd examples/plugins/missing-alt-text
python3 run.py < examples/input.json
```

![The finder reads the spec, guidance and checkout path, spots a missing alt attribute on the card icons and reports index.html line 4 against the checkout scenario.](assets/finder.svg)

Under the [plugin contract](plugins/), the host handles sessions, leases and delivery. To send the same finding to an issue tracker, add a sink in configuration.

Give a coding agent the [plugin brief](plugins/build.md). It includes a working implementation for each assembly role and a failure case to test. The [local host](examples/assembly/README.md#limits) runs one case at a time.

## What’s open

The [2026-12-17 draft](RFC.md#10-open-issues) supports exact plugin versions. Signed distribution and [recovery after a restart](server/recovery.md) are still open. These two proposals are still under discussion.

- [Measuring and hill climbing](docs/rfc-measuring-and-hill-climbing.md) tracks the time from a bug report to a verified fix in production. We’d test one change at a time on past cases, check it on held-out cases and have a person review regressions, cost and reviewer load before rollout.
- The [decision model proposal](docs/rfc-decision-models.md) records which model made each call and how confident it was. Uncertain answers can go to an LLM and then a person. At a human gate, a model can only advise.

## Papers behind the design

- [Parnas](https://www.cs.lafayette.edu/~gexia/cs301/resources/parnas.html) argues for hiding design decisions that are likely to change. The plugin contract keeps the choice of agent out of the server.
- [Bjarnason et al.](https://mrksbrg.com/wp-content/uploads/preprints/2016_IST_TCsasReqts.pdf) studied how teams use tests to describe requirements. The checkout spec pairs each expectation with a way to observe it.
- [Smith et al.](https://www.cs.cmu.edu/~clegoues/docs/smith15fse.pdf) show how automated repairs can overfit the tests used to generate them. That’s why I want independent evidence.
- [Rahman et al.](https://users.encs.concordia.ca/~pcr/paper/Rahman2016MSR.pdf) describe disabling faulty features after release. The eight-hour cadence and the rule against rollbacks are our design choices.

The proposed benchmark follows [SWE-bench](https://arxiv.org/pdf/2310.06770) in checking both fixes and regressions. [SPACE](https://www.microsoft.com/en-us/research/publication/the-space-of-developer-productivity-theres-more-to-it-than-you-think/) explains why speed alone is a poor measure of productivity. [FrugalGPT](https://arxiv.org/abs/2305.05176) explores the cost and accuracy tradeoffs of routing requests across models, an idea the decision proposal applies to automated gates.

## Repo guide

| I want to | Start here |
| --- | --- |
| Connect several repos | [Build order, evidence and failure cases](docs/multi-repo.md) |
| Implement the protocol | [RFC](RFC.md) · [Schemas](schema/) · [Sample records](examples/minimal/) · [Implementation walkthrough](docs/implementing-with-claude.md) |
| Follow a bug through the factory | [Finders](finders/) · [Triage](triage/) · [Executors](executors/) · [Validators](validators/) · [Finishers](finishers/) |
| Compose a factory | [Library contract](plugins/assembly.md) · [Coding agent brief](plugins/build.md) · [Example](examples/assembly/) |
| Run a factory | [Reference server](reference/) · [Deployment](deploy/) · [Controls](control-plane/) |
| Work on the proposals | [Build guide](docs/build-guide.md) · [Decision examples](examples/minimal/decisions/) |

[Contributing](CONTRIBUTING.md) · [Apache 2.0](LICENSE)
