"""Set or list fault flags in the lab's flagd file. flagd reloads the file when it changes."""

import json
import sys
from pathlib import Path

FLAGS = Path(__file__).parent / "run" / "flagd" / "demo.flagd.json"


def main(args: list[str]) -> str:
    if not FLAGS.exists():
        return f"error: {FLAGS} does not exist; run `make lab` first"
    data = json.loads(FLAGS.read_text())
    flags = data["flags"]
    if not args:
        return "\n".join(f"{key}: {flag['defaultVariant']}" for key, flag in flags.items())
    if len(args) != 2:
        return "error: usage: set_flag.py [KEY VARIANT]"
    key, variant = args
    if key not in flags:
        return f"error: unknown flag {key!r}"
    if variant not in flags[key]["variants"]:
        return f"error: {key} has variants {', '.join(flags[key]['variants'])}"
    before, flags[key]["defaultVariant"] = flags[key]["defaultVariant"], variant
    # Written in place: replacing the file would break the watch flagd holds on it.
    FLAGS.write_text(json.dumps(data, indent=2) + "\n")
    return f"{key}: {before} -> {variant}"


if __name__ == "__main__":
    message = main(sys.argv[1:])
    print(message)
    sys.exit(message.startswith("error"))
