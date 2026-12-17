# Minimal example

A small, complete factory definition for an imaginary shop, used by the reference server and the validation tool.

| File | What it is |
|---|---|
| [`spec.yaml`](spec.yaml) / [`spec.json`](spec.json) | The spec: three scenarios. `SCN-CHECKOUT-PAY-CARD` (risk: payments), `SCN-ACCOUNT-EXPORT-DATA` (risk: privacy) and `SCN-SEARCH-FIND-PRODUCT`. |
| [`factory.yaml`](factory.yaml) / [`factory.json`](factory.json) | The factory configuration: server, policies (train every 8 hours, flag auto-disable rules, break-rate alert), reviewers, gates (human gate at release for high-risk scenarios, at `flag_flip` for turning risky flags back on, and on every spec change) and allowed components. |
| [`records/`](records/) | One record of every type, telling one story on `SCN-CHECKOUT-PAY-CARD`: a double-charge finding, its task and triage decision, the result, the validation, the human gate decision, the release on a train, a spec change, feedback, a server event and the flag being created. |

The YAML and JSON files hold the same content. The reference server reads JSON so it needs nothing beyond Python; YAML is easier for people to read.

Check everything against the schemas:

```sh
python3 tools/validate.py
```

## Using it as a starting point

1. Copy this folder.
2. Replace the scenarios with your product's. Give each a stable ID, the steps, what the user should see (`expected`), the user impact and risk tags.
3. Adjust gates and policies.
4. Start the server with your config, then connect your components.
