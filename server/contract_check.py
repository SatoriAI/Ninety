"""Compare the running app's schema with `server/openapi.yaml`. Never writes the file."""

import difflib
import sys
from pathlib import Path
from typing import Any

import yaml

from server.api.app import create_app

CONTRACT = Path(__file__).with_name("openapi.yaml")


def as_lines(schema: dict[str, Any]) -> list[str]:
    return yaml.safe_dump(schema, sort_keys=True).splitlines()


def main() -> int:
    contract = yaml.safe_load(CONTRACT.read_text())
    served = create_app().openapi()
    if served == contract:
        return 0
    diff = difflib.unified_diff(
        as_lines(contract), as_lines(served), "server/openapi.yaml", "the app", lineterm=""
    )
    print("The app does not serve the contract:", *diff, sep="\n")
    return 1


if __name__ == "__main__":
    sys.exit(main())
