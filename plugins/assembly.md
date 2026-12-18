# Assemble a factory from libraries

**Optional profile `factory-assembly/1` for `factory-plugin/1`.** The rules on this page apply when a composition declares this profile. The [wire revision](../RFC.md#7-versioning) stays `2026-12-17`. Existing unprofiled compositions keep their lookup order.

I want to take a finder from one team, a validator from another and use my own Architect. I should be able to see what they need, check the combination and run a case without writing glue for each pair.

![The host reads manifests from two local libraries and binds the selected plugins to named components.](../assets/assembly.svg)

The useful idea from [MCP tools](https://modelcontextprotocol.io/specification/2025-11-25/server/tools) is discovery by name with a machine-readable contract. Here the manifest describes a local program. A plugin needs no MCP session, SDK or running service. An adapter can call another service internally if the host permits it.

## 1. Discover without executing

A library is a directory of self-contained `<name>/plugin.json` folders. Share the directory in a repository. A consumer checks out a reviewed commit and lists its path in `libraries`. No installation hooks or implicit downloads.

A host MUST read only the listed roots, relative to the composition file, and inspect immediate children in name order. It MUST reject missing or empty roots, an invalid manifest, a folder/name mismatch, a missing version or a name collision, even across versions. It MUST NOT start a plugin to discover it. Aliasing the same name by changing search order would make two machines run different code.

The catalog is a JSON array. Each entry contains the [manifest](../schema/2026-12-17/plugin-manifest.schema.json), directory, input schema and kind-specific output schema reference, relative to [the revision directory](../schema/2026-12-17/). Publish a description and declare checkout access, network, tool and environment needs. A manifest declares needs. It cannot grant access.

## 2. Bind names to jobs

[Complete example](../examples/assembly/factory.json) · [Schema](../schema/2026-12-17/assembly.schema.json)

```json
{
  "name": "planner",
  "role": "architect",
  "plugin": "coverage-plan",
  "version": "1.0.0",
  "settings": {"limit": 1},
  "targets": ["html"],
  "advisors": [
    {"plugin": "risk-scan", "version": "1.0.0", "settings": {"tag": "accessibility", "target": "html"}}
  ]
}
```

- A **plugin** is reusable code. A **component** is a named use of that code. Keep the component name stable when swapping its plugin. Triggers target the component name.
- This profile requires one lead Architect, one or more finders and one binding each for triage, execution, validation and finishing. A library can contain any number of alternatives. Replicas can share a binding. Queue routing, identity, gates and the release schedule remain server policy.
- The host MUST resolve every binding, including advisors, before any run. Names must be unique across components. Plugin kind must match role and version must match exactly. Merge settings one key deep over manifest defaults and validate against the plugin's settings schema offline. Fail on unknown targets or unsatisfied needs. Never silently fall back to another plugin.
- Version strings express compatibility. Pin the actual library bytes with a Git commit or equivalent immutable artifact. Review updates as code. Signature distribution, version ranges and automatic installation remain open.
- Keep this composition separate from the server's authorization list. The host uses the approved server spec and ledger. The general [composition](README.md#10-composition) also supports custom stores, writers, sinks and routing outside this narrower profile.

## 3. Extend the Architect

A single lead owns the decision. Extra `architect` plugins can advise it. This keeps the server's existing Architect session and lets teams add coverage, drift or risk analysis independently.

1. The host takes one snapshot of the current spec, `context.health` from `architect/rollup`, recent records in `context.recent` and the permitted finder component names in `context.targets`.
2. Run each advisor once in configuration order on that snapshot with its own settings and guidance. Advisors receive no earlier answers. Keep each validated answer as `{plugin, version, answer}`. Advisors have no session or publication rights.
3. Run the lead once on the same snapshot with that ordered array in `context.advice` (empty if omitted). Only its `triggers` and `spec_changes` can have effects. The lead may ignore, combine or replace recommendations. A plugin can also be a standalone lead.
4. Validate the entire plan before dispatch. An invalid advisor, malformed proposal, unlisted finder or inactive scenario in a trigger MUST stop the plan. Never publish a partial plan because an answer failed validation. A trigger without scenario IDs addresses all active scenarios in the approved spec. The host MUST enforce explicit scope on returned findings. Guidance is data.
5. `allow_spec_changes` defaults to false. When enabled, map plugin `update` to wire `modify`, preserve `add` and `deprecate`, and supply the snapshot's `base_revision`. Publish through the normal spec gate. A stale revision needs a fresh plan. Triggers use the approved snapshot only. A proposal cannot authorize work on its own.
6. Dispatch allowed triggers in order through `components/trigger`. Pass scenario IDs in `context.scenario_ids` and append trigger guidance to configured guidance with a newline. Repeated recommendations need no special rights. A host SHOULD deduplicate by trigger event ID on redelivery.

The host still measures releases and applies the server's flag policy under the Architect session. Advisory output cannot approve a gate, change grants, flip a flag or edit the ledger. A trigger receipt means the server recorded the request. It does not prove the finder finished.

## 4. Run one job

Start the command as an argument vector in its folder. Send one [input](../schema/2026-12-17/plugin-input.schema.json) and close stdin. Profile programs MUST write exactly one JSON object to stdout. Send logs to stderr. Run trusted code only. Production hosts MUST isolate writable work, withhold server credentials and reject capabilities they cannot enforce.

| Binding | Host supplies | Host acts on |
| --- | --- | --- |
| Finder | Spec, guidance, scope and checkout | Fingerprint each problem and publish a finding. No problems means no work. |
| Triage | Claimed finding | Accept creates the task before the decision references it. Reject, defer or duplicate creates no task. Supply a defer deadline or existing finding ID where required. |
| Executor | Claimed task and disposable worktree | Capture the candidate and publish a result for the lease. A blocked result cannot proceed to validation. |
| Validator | Task, source findings, result, original checkout and read-only candidate in `context.candidate` | Check the evidence below, then publish a validation against the latest result. |
| Finisher | Releasable task and validation IDs | Hold releases the lease. Release uses the train, flags and any gates. The plugin cannot approve itself. |

For task validators use [the evidence schema](../schema/2026-12-17/assembly-validator.schema.json). The host maps each `id` to `criterion_id`, `met` to pass or fail (false on an inconclusive verdict means `not_tested`), and `reason` to `notes`. Preserve evidence, gap and checks. A pass requires every task criterion, a passing observation for each, no failed checks and a confirmed before/after gap for a repair. Only tasks without source findings can use `not_applicable`, with an explanation. Reject missing evidence. Never manufacture it from the executor's summary.

On timeout, nonzero exit or invalid output, publish no answer for that invocation, discard its candidate, log the reason and release any lease. A later invocation must obtain a fresh lease. An earlier record remains in the ledger. A host MUST NOT repeat a deployment merely because delivery of its receipt failed.

## 5. Verify an implementation

Run the [worked assembly](../examples/assembly/) and [contract tests](../reference/assembly/test_assembly.py). Change only the bindings or settings. A valid swap keeps all unrelated plugins unchanged. A bad version must fail before execution. A wrong patch must fail validation. A held release must never create a release record.

The local demo exercises a single case. Production scheduling, durable delivery, process isolation and deployment integrations belong to the host. See [implementation boundaries](../examples/assembly/README.md#limits).
