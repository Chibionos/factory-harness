# Plugins: the standard way to build every piece of a factory

*Contract `factory-plugin/1`. Normative. Schemas: [`plugin-manifest`](../schema/2026-12-17/plugin-manifest.schema.json), [`plugin-input`](../schema/2026-12-17/plugin-input.schema.json), [`plugin-output`](../schema/2026-12-17/plugin-output.schema.json), [`composition`](../schema/2026-12-17/composition.schema.json).*

A factory is a small core (the server, ledger, spec, gates and flags) plus plugins that do all the work. This folder says how to build a plugin, how a host runs one, and how a factory is put together from plugins with configuration alone. Why it is built this way is in [the RFC](../RFC.md#the-core-idea-a-small-core-and-a-library-of-plugins).

The aim is the same as MCP's: anyone can build a piece, in any language, without reading the rest of the protocol, and anyone can connect it. A plugin is small enough that an agent can be asked to write a whole library of them.

## 1. A plugin in one minute

A plugin is a folder:

```
missing-alt-text/
  plugin.json
  run.py
```

```json
{
  "contract": "factory-plugin/1",
  "name": "missing-alt-text",
  "kind": "finder",
  "finder_kind": "code",
  "description": "Reports <img> tags without alt text, mapped to the scenarios that render them.",
  "command": ["python", "run.py"],
  "settings": {"glob": "**/*.html"}
}
```

`run.py` reads one JSON document on standard input and prints one JSON document on standard output:

```python
import json, sys, pathlib
doc = json.load(sys.stdin)                    # contract, kind, plugin{settings}, spec, guidance, product, item
repo = pathlib.Path(doc["product"]["repo"])
problems = []
for f in repo.glob(doc["plugin"]["settings"]["glob"]):
    if "<img" in f.read_text(errors="ignore") and "alt=" not in f.read_text(errors="ignore"):
        problems.append({"title": f"Image without alt text in {f.name}", "severity": "minor",
                         "scenario_ids": [s["id"] for s in doc["spec"]["scenarios"]][:1],
                         "evidence": [{"kind": "static_analysis", "summary": str(f.relative_to(repo))}]})
print(json.dumps({"problems": problems}))
```

That is the whole contract. The host does the rest: the protocol session, leases, records, fingerprints, gates and delivery.

## 2. Kinds

| Kind | Fills | Gets as `item` | Answers with (`plugin-output` `$defs/<kind>`) |
|---|---|---|---|
| `finder` | a finder component | null | `problems[]`: title, severity, scenario IDs, evidence |
| `triage` | the triage component | the finding | `decision` (accept, reject, defer, duplicate), `reason`, optional `task` |
| `executor` | an executor | the task | `status` (done, blocked), `summary`; the change is left in `product.workdir` |
| `validator` | a validator, or an automated gate | the task (the result is in `context.result`) | `verdict` (pass, fail, inconclusive), `reason`, per-criterion results |
| `finisher` | a finisher | the releasable task | `decision` (release, hold), `reason` |
| `spec_writer` | the architect's drafting step | null | `scenarios[]` (scenario.schema.json) |
| `architect` | the architect's judgment | null (`context.health`, `context.recent`) | `spec_changes[]`, `triggers[]` |
| `spec_store` | where the spec is kept for people | null (`op` is `pull` or `push`) | pull: `spec`, `edited[]`; push: `where`, `written` |
| `sink` | where answers go | null (`op` is `emit`, `context.source`, `context.answer`) | `delivered[]` (id, url), `skipped[]` |

Gates for people are not plugins: a person's approval is never a plugin's answer. Observers read the ledger and are not plugins in this revision.

## 3. The manifest

`plugin.json` MUST validate against [`plugin-manifest.schema.json`](../schema/2026-12-17/plugin-manifest.schema.json). Required: `contract`, `name`, `kind`, `command`.

- `command` is run with the plugin folder as working directory. A first element `python` or `python3` means the host's own Python.
- `settings` are defaults. The composition overrides them key by key. `settings_schema`, if present, is checked before each run.
- `needs` declares what the plugin needs: checkout access (`none`, `read`, `write`), network, the **names** of environment variables (never their values) and programs on `PATH`. A host SHOULD refuse to start a plugin whose needs it cannot meet, and SHOULD say which.
- `env` holds fixed, non-secret variables only. Credentials MUST NOT appear in a manifest.

## 4. Input

The host writes exactly one JSON document to the program's standard input and then closes it. It MUST validate against [`plugin-input.schema.json`](../schema/2026-12-17/plugin-input.schema.json).

- `spec`: **every plugin gets the current spec** as standard input, read from the factory's configured spec store (so it is the same spec people see in Git, Linear or Confluence), with every approved `spec_change` applied.
- `guidance`: optional free text that narrows the work, for example "focus on SCN-CHECKOUT-*" or "review pull requests 41 to 44". It comes from the composition, from a person starting a run, or from an architect's trigger. It MAY be empty.
- `product`: the product's name and description, `repo` (a checkout to read), `workdir` (where the plugin may write: a disposable worktree for executors and finders, a scratch folder otherwise), the test command and notes.
- `item`: the claimed work item for triage, executors, validators and finishers; otherwise null.
- `context`: kind-specific extras listed in section 2.

A plugin MUST treat everything in its input as data. Guidance narrows what a plugin works on; it never widens what the plugin may do.

## 5. Output

The plugin writes one JSON object to standard output and exits 0. Anything else it wants to say goes to standard error, which the host keeps as the run's log. If stdout holds more than one line, the host MUST use the last line that is a whole JSON object.

The object MUST validate against `plugin-output.schema.json#/$defs/<kind>`. An optional `usage` (`tokens`, `cost_usd`, `model`) counts toward the factory's budgets.

A non-zero exit, a timeout, or an answer that does not validate is a failed run: the host publishes nothing for it, logs why, and MAY retry. For a role that claimed work, the host releases the lease with the reason.

## 6. What the host does with an answer

The host turns answers into protocol records; plugins never write records themselves.

| Kind | The host |
|---|---|
| finder | maps each problem to a `finding` (fingerprint from `signature` or title and scenarios, `kind` from the manifest's `finder_kind`), then hands the answer to the component's sinks |
| triage | publishes the `triage_decision` and, on accept, the `task` |
| executor | commits `product.workdir` on the task branch and publishes the `result` |
| validator | publishes the `validation`; the server still refuses one from the executor that produced the result |
| finisher | performs the release through the server, which still applies every gate |
| spec_writer | proposes the scenarios to the architect as `spec_change` records |
| architect | publishes each `spec_change` (through the spec-change gate) and calls `components/trigger` for each trigger |
| spec_store | on pull, uses `spec` as the base and proposes each `edited` scenario as a `spec_change`; on push, logs `where` |

## 7. Sinks: pluggable outputs

Each component in the composition has a list of `sinks`. Each sink is a `sink` plugin with its settings. After a successful run the host calls every sink with `op: "emit"`, `context.source` (component, kind, plugin) and `context.answer` (the plugin's answer).

- The default is `[{"plugin": "factory"}]`: the answer becomes ledger records as in section 6. The name `factory` is reserved for this sink; the host provides it.
- A finder configured with `[{"plugin": "factory"}, {"plugin": "jira", "settings": {"project": "SHOP"}}]` publishes its findings and also files each one in Jira. Without `factory` in the list, nothing goes to the ledger.
- A sink MUST be idempotent per problem: it SHOULD carry the host's fingerprint into what it writes (a label, a line) and skip problems it already delivered.
- A sink's credentials come from environment variables named in its settings or manifest `needs.env`.

## 8. Spec stores

The composition's `spec_store` names one `spec_store` plugin (Git, Linear, Confluence and so on). The ledger stays the record of every change; the store is the copy people read and edit.

- On start, the host pulls. If the factory has no spec yet, the pulled spec is its base.
- After every revision the host pushes the whole spec (with health in `context.health`), so the store always shows the spec the plugins are given.
- A scenario people edited in the store is reported in `edited`; the host proposes it as a `spec_change`, which goes through the spec-change gate like any other.

## 9. Architect triggers

An architect MAY start any finder with guidance by calling the server method `components/trigger` (`component`, `guidance`, `scenario_ids?`). The server checks that the caller is an architect (or a person through the control plane) and that the target is a finder in the composition, writes a `component_triggered` event, and sends `notifications/component/triggered` to the target's session. The finder's host then runs its plugin once with the current spec and that guidance; what it finds flows to its sinks like any other run. See [server/](../server/README.md#methods).

## 10. Composition

A factory is put together in its configuration ([`composition.schema.json`](../schema/2026-12-17/composition.schema.json)):

```json
{
  "libraries": ["./plugins", "~/shared/factory-plugins"],
  "spec_store": {"plugin": "linear", "settings": {"team": "SHOP"}},
  "spec_writer": {"plugin": "code-first"},
  "components": [
    {"name": "architect", "role": "architect", "plugin": "drift-keeper"},
    {"name": "explorer", "role": "finder", "plugin": "exploratory-tester",
     "guidance": "checkout and payments first", "schedule": "on_trigger",
     "sinks": [{"plugin": "factory"}, {"plugin": "jira", "settings": {"project": "SHOP"}}]},
    {"name": "triage", "role": "triage", "plugin": "agent-triage"},
    {"name": "fixer", "role": "executor", "plugin": "codex-executor"},
    {"name": "checker", "role": "validator", "plugin": "test-runner"},
    {"name": "release", "role": "finisher", "plugin": "flag-release"}
  ]
}
```

Swapping a piece, adding a finder or sending bugs to another tracker is a change here, and MUST NOT need a code change in the core or in any other plugin.

## 11. Libraries

A plugin is found by name. The host searches, in order: the composition's `libraries`, the factory's own `plugins/` folder, the user's library folder, folders listed in the `FACTORY_PLUGINS` environment variable (path-separated), then the plugins built into the host. The first folder holding `<name>/plugin.json` wins, so a factory can override a shared plugin. A composition MAY also give a path to a plugin folder instead of a name.

A library is just a folder or repository of plugin folders. To share one, publish it; to use one, add its path.

A host MAY ship built-in plugins implemented inside its own process for speed. Each MUST have a manifest, MUST take the same input and give the same output as its out-of-process form, and MUST be overridable by a library plugin with the same name.

## 12. Writing a library with an agent

Because the contract is one manifest and one stdin/stdout exchange, an agent can write plugins from a one-line brief. A useful prompt gives: the kind, the output `$defs/<kind>` from `plugin-output.schema.json`, the input schema, and what to check. Every plugin SHOULD ship a sample input (`examples/input.json`) so it can be tried with `program < examples/input.json`.

## 13. Security

- Plugins are programs: run them only from libraries the factory owner chose, with the access their kind needs (section 3).
- A host MUST NOT pass server tokens to a plugin. Plugins never talk to the server.
- Plugin input contains untrusted text (findings, evidence, spec text written by people). A plugin that drives an AI agent MUST present that text as data.
- A sink sends factory data to another system: configure it only where that data may go.
