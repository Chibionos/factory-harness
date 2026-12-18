# Example plugins

Each folder is a plugin built to [plugins/](../../plugins/README.md) (contract `factory-plugin/1`): a `plugin.json`,
a program, and `examples/input.json`, a sample input to try it with.

```
cd missing-alt-text
python run.py < examples/input.json          # one JSON answer on stdout
python ../../../tools/validate.py --plugin .  # manifest, sample input, a real run, the answer checked for its kind
```

| Plugin | Kind | What it does |
|---|---|---|
| [missing-alt-text](missing-alt-text/) | finder | Reports `<img>` tags without alt text, mapped to the scenarios the guidance names. |
