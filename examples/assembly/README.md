# Fix a missing checkout label

A customer using a screen reader needs to know which cards the shop accepts. The [checkout page](../plugins/missing-alt-text/examples/site/index.html) shows the card logos but leaves out their names.

Here’s the entire fix.

```diff
- <img src="card-icons.png">
+ <img src="card-icons.png" alt="Visa and Mastercard">
```

## Try it

With [uv](https://docs.astral.sh/uv/getting-started/installation/) installed, run this anywhere.

```sh
uvx git+https://github.com/chibionos/factory-harness
```

Look for **PASS**. One program edits a temporary copy. A second reads both versions and checks the exact label. The demo simulates a release and discards the copy.

## How does the factory know what to do?

[`spec.json`](spec.json) sets the goal. Someone reading the checkout page without images should find the words **Visa and Mastercard**.

[`factory.json`](factory.json) picks a program for each job. Each program is a plugin. To use a different tool for writing fixes, change the executor and keep the same spec and independent check.

| Job | What happens in this example |
| --- | --- |
| [Architect](library/coverage-plan/) | An [advisor](library/risk-scan/) spots the accessibility tag in the spec. The Architect asks for an HTML check. |
| [Finder](../plugins/missing-alt-text/) | Finds the missing label on line 4. |
| [Triage](library/accept-mapped/) | Opens a task because the issue matches the checkout scenario. |
| [Executor](library/label-cards/) | Adds the card names to the image. |
| [Validator](library/read-label/) | Checks that the original label was missing and the new one names both cards. |
| [Finisher](library/local-release/) | Records a simulated release if the check passes. |

If the executor wrote just “Cards”, the page would have a label but the customer still wouldn’t know which cards work. The validator would stop the release.

## Limits

The demo runs trusted local programs with your account’s permissions. It handles one finding and stores the run history temporarily. It never deploys the page.

[How to choose plugins](../../plugins/assembly.md) · [Configure the Architect](../../architect/README.md#configure-or-replace-the-architect) · [Follow a regression across two releases](../../reference/)
