# Run the reference implementation

Pick the behavior you want to see. The checkout demo simulates a regression across two releases. The [assembly demo](../examples/assembly/) runs plugins that actually edit and check a temporary HTML file. Both use the same Factory Server.

![A regression switches the flag off. The next release ships the fix before the reviewer approves turning the flag back on.](../assets/recovery.svg)

## Run the demo

From the repo root, use Python 3.10 or newer. This demo needs only the standard library.

```sh
python3 reference/run_demo.py
```

Watch the first task go from `closed` to `regressed`. A new task carries the fix. The final rollup shows one regression across two releases. The demo compresses the timing and uses a simulated reviewer. Keep `--demo-reviewer` out of live deployments.

Use `--port` if 8787 is busy, `--ledger` to save records and `--keep-logs` to inspect each process. [Detailed process diagram](diagram.svg).

## Run the pieces yourself

Start the server, then run each client in a separate terminal. Launch the finder last. The gate client waits for your answer on stdin.

```sh
python3 reference/factory_server.py --config examples/minimal/factory.json --port 8787
python3 reference/stubs/architect.py
python3 reference/stubs/triage.py
python3 reference/stubs/executor.py
python3 reference/stubs/validator.py
python3 reference/stubs/gate.py --principal release-manager@example.com
python3 reference/stubs/finisher.py
python3 reference/stubs/finder.py
```

Use `validator.py --fail-first` for a retry, `finder.py --regression` after a release, or `architect.py --once` for the current rollup. Each stub reads `FP_URL` and `FP_TOKEN`. See [deployment](../deploy/) before connecting another machine.

## Files

| Start here | What to look for |
| --- | --- |
| [Server](factory_server.py) · [Validation rules](validation.py) | Records, state transitions, grants, evidence and gates |
| [Client](fp_client.py) · [Stubs](stubs/) | Discovery, sessions, leases and publishing |
| [Checkout demo](run_demo.py) · [Smoke tests](test_smoke.py) | The timeline and assertions about the resulting ledger |
| [Assembly](assembly/) · [Contract tests](assembly/test_assembly.py) | Discovery, settings, advisor calls, execution and failure cases |

## Test

The first command runs the standard library suite. Install jsonschema and PyYAML for the schema checks and the assembly tests.

```sh
python3 -m unittest reference.test_smoke
python3 tools/validate.py
python3 -m unittest reference.assembly.test_assembly
```

## Limits

The server applies a subset of schema checks. Run `python3 tools/validate.py --records path/to/ledger.jsonl` for a checkout demo ledger. Restart archives the ledger and starts fresh. The server has no replay, Server-Sent Events, routing rules or budget enforcement. Reviewer lists and optional tokens stand in for a real identity provider.

[Server contract](../server/) · [Assembly limits](../examples/assembly/README.md#limits) · [Protocol](../RFC.md)
