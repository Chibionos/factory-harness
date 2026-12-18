# Finishers

The second train shipped the fix. Card payments are still off. That’s deliberate. In this example a reviewer has to approve enabling the flag separately.

![Card payments stay off through the second release until the flag gate clears.](../assets/recovery.svg)

The finisher takes validated tasks, ships them on a train and tells the affected people what changed. The [release record](../examples/minimal/records/07-release.json) links the tasks, validations, flags and notes.

[Protocol](../RFC.md) · [Detailed diagram](diagram.svg) · [Next · Production feedback](../architect/README.md#the-feedback-loop)

## Decide whether to ship

The [sample finisher](../examples/assembly/library/local-release/run.py) can hold a release through configuration. The host releases its claim on hold. On release, the host still has to enforce the gates and record the outcome. Only the simulation uses a local release record in place of a deployment.

## The release train

Ship a new fix on a later train. Never roll back a released train.

- Releases leave on a fixed schedule, every `release_train.cadence_hours` (default **8 hours**). Each departure is a **train** with an `id` and a `sequence` number that only goes up.
- A finisher claims `releasable` tasks (`work/claim stage=release`), bundles them onto the next train and ships them.
- A bug found after a release is fixed by a new task on a later train. The train does not stop or reverse for one bug.
- If a train can't ship (the deploy fails), the release is `failed` and its tasks return to `releasable` for the next train.
- A server MUST reject a release whose train `sequence` is not higher than every earlier train's.

## Feature flags

Flags are the factory's **only undo**.

- Every shipped change MUST sit behind at least one feature flag, and every flag MUST be bound to exactly one scenario. A release lists its flags and their state.
- When it ships a scenario for the first time, the finisher creates its flag: a `flag_change` with action `create`, trigger `release`.
- If a released change causes harm, the architect turns the flag off (`disable`, trigger `auto_threshold`), or a person does through a gate client (trigger `human`). Only that one feature goes dark; the train keeps running.
- When a later train ships the fix, the finisher turns the flag back on: `enable`, trigger `fix_released`, linked to that release. A `flag_flip` gate (recommended for high-risk scenarios) can make a person approve that.
- Eight hours is the default cadence. A fix can miss a train or wait longer for review. Disabling a flag cannot undo an external side effect such as an earlier charge.
- Every flip is a record, followed by `feedback` of kind `flag_flipped`, so it shows up in the loop.

| Who | May publish |
|---|---|
| finisher | `create` (trigger `release`), `enable` (trigger `fix_released`, only after a release that ships the fix) |
| architect | `disable` (trigger `auto_threshold`, only when a `flags.auto_disable` rule is crossed, naming the threshold) |
| a listed reviewer, through a gate client | any action, trigger `human` |

A flag can also be set to a partial rollout (`set_rollout`, `rollout_percent`).

### Structure of a flag change

Schema: [`flag-change.schema.json`](../schema/2026-12-17/flag-change.schema.json).

```json
{
  "type": "flag_change",
  "scenario_ids": ["SCN-CHECKOUT-PAY-CARD"],
  "links": [{ "rel": "derived_from", "id": "fbk_01JFQ7…" }],
  "body": {
    "flag_key": "checkout-pay-card",
    "action": "disable",
    "trigger": "auto_threshold",
    "threshold": { "metric": "regressions", "observed": 1, "limit": 1 },
    "reason": "A major regression on card payments after train 2. Off until the fix ships."
  }
}
```

## What a finisher MUST do

1. **Ship only what is ready.** Release only tasks it holds a `release` lease on, which means they passed validation and every gate up to `release`.
2. **Publish a release record** with the tasks and validations it ships, its `train`, its `flags`, and one human-readable **note per scenario**. Notes are written for people, not machines.
3. **Ask before telling the world.** Before any announcement outside the factory, call `gates/check` with handoff `publish` and the release ID, and announce only when it is `clear`.
4. **Deliver to the right audiences.** Each audience gets only what matters to it: the team chat gets every release, a changelog gets user-facing notes, customers hear only about what affects them. Record each delivery and its status in `deliveries`.
5. **Open the observation window.** `observation_window_hours` (default 72) says how long finders and the architect watch the released scenarios before the task closes.

## Structure of a release

Schema: [`release.schema.json`](../schema/2026-12-17/release.schema.json).

```json
{
  "type": "release",
  "scenario_ids": ["SCN-CHECKOUT-PAY-CARD"],
  "links": [
    { "rel": "derived_from", "id": "tsk_01JFQ6W0M3A9S7D2F4G6H8J0KM" },
    { "rel": "derived_from", "id": "val_01JFQ6Y8…" }
  ],
  "body": {
    "task_ids": ["tsk_01JFQ6W0M3A9S7D2F4G6H8J0KM"],
    "validation_ids": ["val_01JFQ6Y8…"],
    "kind": "deploy",
    "status": "released",
    "train": { "id": "train-2026-12-17-1", "sequence": 1, "cadence_hours": 8, "departed_at": "2026-12-17T16:00:00Z" },
    "flags": [{ "flag_key": "checkout-pay-card", "scenario_id": "SCN-CHECKOUT-PAY-CARD", "state": "on" }],
    "notes": [{ "scenario_id": "SCN-CHECKOUT-PAY-CARD", "note": "Pressing Pay twice no longer charges you twice." }],
    "deliveries": [
      { "audience": "team", "channel": "team-chat", "status": "delivered" },
      { "audience": "customers", "channel": "changelog", "status": "delivered" }
    ],
    "observation_window_hours": 72
  }
}
```

## Impact and the loop

After each train, the architect publishes `feedback` with the **impact per scenario**: findings after the release, incidents, flags turned off and the scenario's **break rate** (the share of its recent releases that broke something). Finishers and finders subscribe to it. This is how the team sees whether releases are breaking things too often, without stopping the train. See [architect/](../architect/README.md#the-feedback-loop).

## Capabilities

```json
"capabilities": {
  "finisher": {
    "release_kinds": ["deploy", "merge"],
    "channels": ["team-chat", "changelog"],
    "flag_provider": "example.com/flags"
  }
}
```

## Inputs and outputs

| In | Out |
|---|---|
| Releasable tasks (`work/claim stage=release`), their validations, the spec, flag state (`flags/list`). | A `release` per train, `flag_change` records, announcements to audiences. |

Template: [`reference/stubs/finisher.py`](../reference/stubs/finisher.py).
