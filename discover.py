"""Build a ranking pool from one Java file, without compiling it or running anything."""
import argparse
import json
from pathlib import Path
import re
from rank import IDENT, selectors

# Intentionally narrow. This only covers ordinary, non-parameterized JUnit methods.
TEST = re.compile(
    r"^\s*@Test\b\s*(?:@[\w.]+(?:\([^\n]*\))?\s*)*"
    r"(?:(?:public|protected|final)\s+)*void\s+(" + IDENT + r")\s*\(\s*\)", re.MULTILINE)


def discover(code, class_name):
    package = re.search(r"^\s*package\s+([\w.$]+)\s*;", code, re.MULTILINE)
    if not package or not re.search(r"\bclass\s+" + re.escape(class_name) + r"\b", code):
        raise ValueError("Expected a package and a class matching the Java filename")
    methods = TEST.findall(code)
    if len(methods) != len(re.findall(r"^\s*@Test\b", code, re.MULTILINE)):
        raise ValueError("Unsupported @Test signature. Inspect the class before ranking.")
    pool = {"selector_prefix": package[1] + "." + class_name, "methods": methods}
    selectors(pool)
    return pool


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path, help="One Java file in a reviewed checkout")
    args = parser.parse_args()
    try:
        pool = discover(args.file.read_text(encoding="utf-8"), args.file.stem)
    except (OSError, ValueError) as ex:
        parser.error(str(ex))
    print(json.dumps({"source": args.file.name, **pool}, indent=2))


if __name__ == "__main__":
    main()
