# Run a finder on one file

The [sample page](missing-alt-text/examples/site/index.html) has two images. The logo has an alt attribute. The payment icons don’t. I want one finding that points to the exact line.

![The finder reads a checkout path and reports a missing alt attribute at index.html line 4.](../../assets/finder.svg)

## Try it

From the repo root, run the program on the supplied JSON. The second command also checks the manifest, input and output schemas and needs PyYAML and jsonschema.

```sh
cd examples/plugins/missing-alt-text
python3 run.py < examples/input.json
python3 ../../../tools/validate.py --plugin .
```

The [manifest](missing-alt-text/plugin.json) selects HTML files. The [input](missing-alt-text/examples/input.json) names the checkout scenario in `guidance`. The [program](missing-alt-text/run.py) prints one JSON answer on stdout and a count on stderr. Its signature lets the host identify a repeat.

## Try a different case

In a copy of the fixture, give the second image an alt attribute and rerun. Expect an empty `problems` array. This finder checks attribute presence only. The [assembly validator](../assembly/library/read-label/run.py) checks the actual label.

[Build your own](../../plugins/build.md) · [Assemble both libraries](../assembly/) · [Protocol](../../RFC.md)
