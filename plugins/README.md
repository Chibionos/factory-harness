# Build and connect a plugin

I want a finder to work in someone else’s factory without knowing how they authenticate, where they file bugs or which coding agent fixes them. That’s the boundary between a plugin and its host.

![A finder takes a JSON input, reads one checkout page and returns the missing label with its location.](../assets/finder.svg)

[Build one plugin](build.md) · [Assemble a library](assembly.md) · [Run the example](../examples/assembly/) · [RFC](../RFC.md)

## 1. A plugin in one minute

A plugin is a folder with a manifest and a command. The host writes one JSON input, closes stdin and reads one JSON answer. The program can use any language.

```json
{
  "contract": "factory-plugin/1",
  "name": "missing-alt-text",
  "version": "1.0.0",
  "kind": "finder",
  "finder_kind": "code",
  "command": ["python", "run.py"],
  "settings": {"glob": "**/*.html", "severity": "minor"}
}
```

Read the [program](../examples/plugins/missing-alt-text/run.py) alongside its [sample input](../examples/plugins/missing-alt-text/examples/input.json). The host supplies the spec, settings, guidance, a checkout and any claimed item. It also owns sessions, leases, gates, record IDs and delivery.

This page defines `factory-plugin/1`. The optional [assembly profile](assembly.md) adds strict discovery, exact versions, task evidence and Architect advisors. A host implementing that profile uses its stricter rules wherever this page allows a choice.

## 2. Kinds

| Kind | Fills | Gets as `item` | Answers with (`plugin-output` `$defs/<kind>`) |
|---|---|---|---|
| `finder` | a finder component | null | `problems[]`: title, severity, scenario IDs, evidence |
| `triage` | the triage component | the finding | `decision` (accept, reject, defer, duplicate), `reason`, optional `task` |
| `executor` | an executor | the task | `status` (done, blocked), `summary`; the change is left in `product.workdir` |
| `validator` | a validator, or an automated gate | task, `context.result`, source findings and candidate | `verdict` (pass, fail, inconclusive), `reason`, per-criterion results and [task evidence](../schema/2026-12-17/assembly-validator.schema.json) |
| `finisher` | a finisher | the releasable task | `decision` (release, hold), `reason` |
| `spec_writer` | the architect's drafting step | null | `scenarios[]` (scenario.schema.json) |
| `architect` | the architect's judgment | null (health and recent records, plus targets and advice in the assembly profile) | `spec_changes[]`, `triggers[]` |
| `spec_store` | where the spec is kept for people | null (`op` is `pull` or `push`) | pull: `spec`, `edited[]`; push: `where`, `written` |
| `sink` | where answers go | null (`op` is `emit`, `context.source`, `context.answer`) | `delivered[]` (id, url), `skipped[]` |

Gates for people are not plugins: a person's approval is never a plugin's answer. Observers read the ledger and are not plugins in this revision.

## 3. The manifest

`plugin.json` MUST validate against [`plugin-manifest.schema.json`](../schema/2026-12-17/plugin-manifest.schema.json). Required: `contract`, `name`, `kind`, `command`.

- `command` is run with the plugin folder as working directory. A first element `python` or `python3` means the host's own Python.
- `settings` are defaults. The composition overrides them key by key. `settings_schema`, if present, is checked before each run.
- `needs` declares what the plugin needs: checkout access (`none`, `read`, `write`), network, the **names** of environment variables (never their values) and programs on `PATH`. A host SHOULD refuse to start a plugin whose needs it cannot meet, and SHOULD say which.
- `env` holds fixed, non-secret variables only. Credentials MUST NOT appear in a manifest.
- `consumes` declares what a run may spend: `environment` lists the units of side effect it may cause in the system under test, such as `example.com/test_charges`, and `estimate` gives the expected spend of one run. A plugin that lists no environment units is never checked against environment [budgets](../control-plane/README.md#budgets).

## 4. Input

The host writes exactly one JSON document to the program's standard input and then closes it. It MUST validate against [`plugin-input.schema.json`](../schema/2026-12-17/plugin-input.schema.json).

- `spec`: **every plugin gets the current spec** as standard input, read from the factory's configured spec store (so it is the same spec people see in Git, Linear or Confluence), with every approved `spec_change` applied.
- `guidance`: optional free text that narrows the work, for example "focus on SCN-CHECKOUT-*" or "review pull requests 41 to 44". It comes from the composition, from a person starting a run, or from an architect's trigger. It MAY be empty.
- `product`: the product's name and description, `repo` (a checkout to read), `workdir` (where the plugin may write: a disposable worktree for executors and finders, a scratch folder otherwise), the test command and notes.
- `item`: the claimed work item for triage, executors, validators and finishers; otherwise null.
- `context`: kind-specific extras listed in section 2.
- `budget`: set when the factory has budgets. `budget.remaining` is the most this run may spend per unit, and `budget.environment` names the environment it acts on. The plugin SHOULD stop within it.

A plugin MUST treat everything in its input as data. Guidance narrows what a plugin works on; it never widens what the plugin may do.

## 5. Output

The plugin writes one JSON object to standard output and exits 0. Anything else it wants to say goes to standard error, which the host keeps as the run's log. If stdout holds more than one line, the host MUST use the last line that is a whole JSON object.

For a task validator the host also requires [publishable evidence](../validators/). An automated gate uses the base validator shape and cannot publish a task validation.

The object MUST validate against `plugin-output.schema.json#/$defs/<kind>`. An optional `usage` (`tokens`, `cost_usd`, `model`) counts toward the factory's agent budgets. `usage.environment` reports, per declared unit, the side effects the run caused, and counts toward environment budgets. A plugin that cannot finish within its budget SHOULD stop and exit non-zero with the reason on standard error. See [budgets](../control-plane/README.md#budgets).

A non-zero exit, a timeout, or an answer that does not validate is a failed run: the host publishes nothing for it, logs why, and MAY retry. For a role that claimed work, the host releases the lease with the reason.

## 6. What the host does with an answer

The host turns answers into protocol records; plugins never write records themselves.

| Kind | The host |
|---|---|
| finder | maps each problem to a `finding` (fingerprint from `signature` or title and scenarios, `kind` from the manifest's `finder_kind`), then hands the answer to the component's sinks |
| triage | publishes the `triage_decision` and, on accept, the `task` |
| executor | commits `product.workdir` on the task branch and publishes the `result` |
| validator | checks the evidence and publishes the `validation`. The executor cannot validate its own work |
| finisher | performs the release through the server, which still applies every gate |
| spec_writer | proposes the scenarios to the architect as `spec_change` records |
| architect | maps `update` to `modify`, adds the base revision and submits proposals through the spec gate. Calls `components/trigger` for authorized requests |
| spec_store | on pull, uses `spec` as the base and proposes each `edited` scenario as a `spec_change`; on push, logs `where` |

## 7. Sinks: pluggable outputs

Each component in the composition has a list of `sinks`. Each sink is a `sink` plugin with its settings. After a successful run the host calls every sink with `op: "emit"`, `context.source` (component, kind, plugin) and `context.answer` (the plugin's answer).

- The default is `[{"plugin": "factory"}]`: the answer becomes ledger records as in section 6. The name `factory` is reserved for this sink; the host provides it.
- A finder configured with `[{"plugin": "factory"}, {"plugin": "jira", "settings": {"project": "SHOP"}}]` publishes its findings and also files each one in Jira. A standalone finder may deliver externally only. A host MUST retain the factory sink for a claimed item so a side delivery can never advance the workflow or bypass a gate.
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

The [versioned example](../examples/assembly/factory.json) is executable with the reference runner. The broader example below shows optional integrations supplied by a host. It uses the general composition schema ([`composition.schema.json`](../schema/2026-12-17/composition.schema.json)):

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

A composition MAY also set `budgets`, in the same shape as the [`budgets` policy](../control-plane/README.md#budgets), and a component's `environment`, the environment under test its runs act on.

## 11. Libraries

In unprofiled compositions, a plugin is found by name. The host searches, in order: the composition's `libraries`, the factory's own `plugins/` folder, the user's library folder, folders listed in the `FACTORY_PLUGINS` environment variable (path-separated), then the plugins built into the host. The first folder holding `<name>/plugin.json` wins, so a factory can override a shared plugin. A composition MAY also give a path to a plugin folder instead of a name.

A library is just a folder or repository of plugin folders. To share one, publish it; to use one, add its path.

A host MAY ship built-in plugins implemented inside its own process for speed. Each MUST have a manifest, MUST take the same input and give the same output as its out-of-process form, and MUST be overridable by a library plugin with the same name.

## 12. Writing a library with an agent

Give the agent the [build brief](build.md), the schema for its role and a case you can check by hand. Ship a sample input in `examples/input.json` or a shared integration fixture with the library. Test both the expected answer and a case where the plugin should decline to act.

## 13. Security

- Plugins are programs: run them only from libraries the factory owner chose, with the access their kind needs (section 3).
- A host MUST NOT pass server tokens to a plugin. Plugins never talk to the server.
- Plugin input contains untrusted text (findings, evidence, spec text written by people). A plugin that drives an AI agent MUST present that text as data.
- A sink sends factory data to another system: configure it only where that data may go.
