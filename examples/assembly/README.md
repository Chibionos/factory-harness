# Assemble a factory

This factory takes a finder from [one library](../plugins/) and the rest of its plugins from [another](library/). The job is small enough to check by hand. One image in the [checkout page](../plugins/missing-alt-text/examples/site/index.html) has no text alternative.

![Discover manifests, bind exact versions and run one job per call.](../../assets/assembly.svg)

## Run the example

From the repository root, use Python 3.10 or newer with `jsonschema` installed.

```sh
python3 -m reference.assembly catalog examples/plugins examples/assembly/library
python3 -m reference.assembly check examples/assembly/factory.json
python3 -m reference.assembly demo examples/assembly/factory.json
```

`catalog` reads manifests. `check` resolves [the composition](factory.json) and validates settings. Neither starts a plugin. `demo` runs local programs with your account's permissions. Review any new library before running it.

## Follow the records

1. The [risk advisor](library/risk-scan/) sees the accessibility tag in the [spec](spec.json). The [lead Architect](library/coverage-plan/) requests a scan from the component named `html`.
2. The [finder](../plugins/missing-alt-text/) reports the missing attribute. [Triage](library/accept-mapped/) accepts the mapped finding. The host creates a task for `SCN-CHECKOUT-CARD-LABEL#AC1`.
3. The [executor](library/label-cards/) edits a temporary copy. A separate [validator](library/read-label/) parses the HTML in both copies and records the observed values.
4. The [finisher](library/local-release/) chooses whether to release. Look for `"outcome": "simulated release"` and the `release` and `flag_change` records in stdout. The original page stays untouched.

## Change one thing

Copy `factory.json` beside the original. Edit one entry at a time and run the demo with the copy.

| Change | Expected result |
| --- | --- |
| Set the Architect's `settings.limit` to `0` or its `advisors` to `[]` | No scan and no findings |
| Set the advisor's `settings.target` to `patch` | Plan rejected before dispatch |
| Give the executor `"settings": {"label": "wrong"}` | The validator fails the patch |
| Give the finisher `"settings": {"hold": true}` | The task stays out of the release |
| Set any version to `9.9.9` | Binding fails before any command runs |

## Limits

This is a one-task simulation on a temporary loopback server. It loads the example spec and the [minimal gate policy](../minimal/factory.json), handles the first mapped finding, supports accept or reject, and records a simulated train and flag. It never deploys or announces anything. The temporary ledger disappears on exit. Save stdout to keep the trace.

The runner uses trusted local code. A scratch directory and a minimal process environment do not sandbox filesystem or network access. It has no continuous scheduler, package installer, remote credentials, live observation, durable replay or production isolation. For long-running jobs, the host must renew leases and isolate workloads.

[Assembly rules](../../plugins/assembly.md) · [Build a plugin](../../plugins/build.md) · [Protocol](../../RFC.md)
