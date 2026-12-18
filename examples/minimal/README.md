# Follow one double charge

Start with the [payment scenario](spec.yaml). Find `SCN-CHECKOUT-PAY-CARD#AC1` and follow the IDs below. The same shop also has scenarios for exporting personal data and searching for products.

![The checkout finding leads to independent validation and a flagged release.](../../assets/sample.svg)

## Read the evidence

| Question | Records to compare |
| --- | --- |
| What broke ? | [Finding](records/01-finding.json) and [task](records/02-task.json) |
| Why take it now ? | [Triage decision](records/03-triage-decision.json) and its ranking inputs |
| Did the patch work ? | [Executor claims](records/04-result.json) and [validator observations](records/05-validation.json) |
| Who let it ship ? | [Approval](records/06-gate-decision.json), [release](records/07-release.json) and [flag](records/11-flag-change.json) |
| What happened next ? | [Proposed spec change](records/08-spec-change.json), [feedback](records/09-feedback.json) and [server event](records/10-event.json) |

These files illustrate record types. They are individual examples, so use the [demo](../../reference/) for a chronological ledger. The [decision traces](decisions/) illustrate a separate proposal.

## Using it as a starting point

Copy this folder. Replace the shop scenarios with one real user flow. Give it a stable ID, steps, acceptance criteria, impact and risk tags. Set reviewers, gates and thresholds in [factory.yaml](factory.yaml). Keep [factory.json](factory.json) and [spec.json](spec.json) in sync with their YAML equivalents. The standard library server uses JSON.

From the repo root, with PyYAML and jsonschema installed, check the bundled examples and start the server.

```sh
python3 tools/validate.py
python3 reference/factory_server.py --config examples/minimal/factory.json
```

[Records and schemas](../../schema/) · [Run a plugin library](../assembly/) · [Protocol](../../RFC.md)
