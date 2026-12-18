# Factory Harness

**One living spec guides every agent and every release.**

![The spec guides discovery, triage, fixes, verification, and release. Production feedback informs approved spec revisions for the next cycle.](assets/workflow.svg)

[Demo](#run-the-demo) · [Example spec](examples/assembly/spec.json) · [Build your own](#build-your-own) · [RFC](RFC.md)

The spec describes what users do and what should happen. One coding agent writes a fix. Another checks it against the same scenario.

After each release, the [Architect](architect/README.md#the-feedback-loop) compares production behavior with the spec. Regressions go back to triage. If a scenario is missing or outdated, the Architect proposes a revision. **The next cycle starts with the latest approved spec.**

## Run the demo

With [uv](https://docs.astral.sh/uv/getting-started/installation/) installed, run this from any directory.

```sh
uvx git+https://github.com/chibionos/factory-harness
```

**Which cards can I use if I can’t see the checkout image?**

The demo finds a missing label, adds “Visa and Mastercard” to a temporary copy of the page, and checks the result. Look for **PASS**. The release is simulated.

## Build your own

Start with two files. [`spec.json`](examples/assembly/spec.json) says what the user should experience. [`factory.json`](examples/assembly/factory.json) picks the program for each job.

[Follow the checkout example](examples/assembly/) · [Write a plugin](plugins/build.md) · [Connect multiple repos](docs/multi-repo.md) · [Run distributed workers](server/workers.md)

## Architecture

The [host](plugins/assembly.md) runs the plugins. The [Factory Server](server/) applies approved spec changes and records every handoff. A stable scenario ID ties the original report to the fix, the independent check, and the production result.

![The plugin host runs the Architect and five roles. The host and approval gates connect to one Factory Server that holds the scenario spec, work queues, and ledger.](assets/architecture.svg)

[Detailed diagram](assets/overview.svg) · [Configure the Architect](architect/README.md#configure-or-replace-the-architect) · [Approval gates](gates/) · [Protocol draft](RFC.md)

<details>
<summary><strong>Design notes and research</strong></summary>

## Papers behind the design

- [Parnas](https://www.cs.lafayette.edu/~gexia/cs301/resources/parnas.html) explains why modules should hide decisions that are likely to change.
- [Bjarnason et al.](https://mrksbrg.com/wp-content/uploads/preprints/2016_IST_TCsasReqts.pdf) describe how teams use tests to express requirements.
- [Smith et al.](https://www.cs.cmu.edu/~clegoues/docs/smith15fse.pdf) show how automated repairs can overfit a test suite.
- [Rahman et al.](https://users.encs.concordia.ca/~pcr/paper/Rahman2016MSR.pdf) study how teams use feature toggles after release.

The [measurement proposal](docs/rfc-measuring-and-hill-climbing.md) draws on [SWE-bench](https://arxiv.org/pdf/2310.06770) and [SPACE](https://www.microsoft.com/en-us/research/publication/the-space-of-developer-productivity-theres-more-to-it-than-you-think/). The [decision model proposal](docs/rfc-decision-models.md) explores routing work across models, as in [FrugalGPT](https://arxiv.org/abs/2305.05176).

</details>

[Open questions](RFC.md#10-open-issues) · [Contributing](CONTRIBUTING.md) · [Apache 2.0](LICENSE)
