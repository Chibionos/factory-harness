import argparse
import json
import subprocess
from pathlib import Path

from jsonschema import SchemaError, ValidationError

from reference.fp_client import FPError
from .catalog import Assembly, describe, discover
from .demo import demo


def main():
    parser = argparse.ArgumentParser(description="Inspect plugin libraries or run a local factory simulation.")
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("catalog").add_argument("libraries", nargs="+", type=Path)
    for action in ("check", "demo"):
        commands.add_parser(action).add_argument("path", type=Path)
    args = parser.parse_args()
    try:
        if args.action == "catalog":
            result = list(describe(discover(args.libraries)))
        else:
            assembly = Assembly(args.path)
            result = {name: b.manifest["name"] for name, b in assembly.components.items()}
            if args.action == "demo":
                result = demo(assembly)
        print(json.dumps(result, indent=2))
    except (ValueError, OSError, SchemaError, ValidationError, subprocess.SubprocessError, FPError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
