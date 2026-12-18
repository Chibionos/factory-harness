# Reference implementation

![The reference server and its stub clients](diagram.svg)

A small, runnable Factory Server and one stub client per role, written with only the Python standard library. It is a model of the protocol, not a production system: use it to see the factory move, to test a component you are writing, or as a starting point for your own server.

## Run the demo

```sh
python3 reference/run_demo.py
```

This starts a Factory Server on `127.0.0.1:8787` with [`examples/minimal/factory.json`](../examples/minimal/factory.json), connects the seven stubs (architect, finder, triage, executor, validator, gate, finisher), and runs two acts:

1. **Happy path.** A finding on card payments is triaged, fixed, validated, held at the human release gate (the stub approves as a clearly labelled demo reviewer), released on train 1 behind a new flag, watched, and closed.
2. **Roll forward.** A production finder reports a regression after release. The architect turns the scenario's flag off by itself; the train keeps going. The fix flows through on train 2, and the finisher turns the flag back on after a human gate at `flag_flip`.

It prints a timeline and the final rollup with health, break rate and flags, and exits 0. Options: `--port`, `--ledger`, `--keep-logs`.

## Run the pieces yourself

```sh
# the server
python3 reference/factory_server.py --config examples/minimal/factory.json --port 8787

# then, each in its own terminal
python3 reference/stubs/architect.py
python3 reference/stubs/triage.py
python3 reference/stubs/executor.py
python3 reference/stubs/validator.py
python3 reference/stubs/gate.py --principal release-manager@example.com   # answers y/n on stdin
python3 reference/stubs/finisher.py
python3 reference/stubs/finder.py                                          # publishes one finding
```

Every stub takes `--url` (default `$FP_URL`, else `http://127.0.0.1:8787`) and sends `$FP_TOKEN` as its bearer token, so the same stub runs on any machine. The server refuses to listen beyond localhost until every component has its own token; see [deploy/](../deploy/README.md). Other useful flags: `finder.py --regression`, `validator.py --fail-first` (shows a retry), `architect.py --once` (prints the rollup and exits).

## Files

| File | What it is |
|---|---|
| [`factory_server.py`](factory_server.py) | The server: HTTP binding, sessions, grants, ledger (JSONL), state machine, gates, leases, flags, trains, rollup, control plane. |
| [`fp_client.py`](fp_client.py) | A tiny client: discover, initialize, call, poll events, heartbeat, close. Copy it to start a component. |
| [`stubs/`](stubs/) | One short stub per role. Each one is a template. |
| [`run_demo.py`](run_demo.py) | The one-command demo. |
| [`test_smoke.py`](test_smoke.py) | End-to-end tests of the server, including error codes, gates, leases, pauses, spec changes, flags and trains. |

## Test

```sh
python3 -m unittest reference/test_smoke.py
```

## Limits

- Validation is lighter than the JSON Schemas. Check ledgers fully with `python3 tools/validate.py --records <ledger.jsonl>`.
- No ledger replay on restart, no Server-Sent Events, no routing rules, budgets are reported but not enforced.
- Human reviewers are checked against a list in the config, with an optional token. A real deployment authenticates people through its identity provider.
- The `--demo-reviewer` server option lets the stub gate approve without a person. Never use it outside a demo.
