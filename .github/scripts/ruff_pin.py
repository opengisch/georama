"""Checks the ruff of pre-commit is the ruff pinned in pyproject.toml.

pyproject.toml pins ruff exactly (`ruff==X.Y.Z`, the lint-format group) for the CI and the dev
environment, `.pre-commit-config.yaml` names it a second time as the rev of ruff-pre-commit. Both
have to name the same ruff, or a commit formatted by the hook fails the CI or the reverse.

Standard library only, the workflow runs it with the python of the runner.
"""

import argparse
import re
import sys
import tomllib
from pathlib import Path


class RuffPinError(Exception):
    pass


# yaml is not in the standard library, the rev following the ruff-pre-commit repo is enough
PRE_COMMIT_PATTERN = re.compile(r"astral-sh/ruff-pre-commit\s*\n(?:\s*#.*\n)*\s*rev:\s*v?(\S+)")


def pyproject_pin(pyproject: str) -> str:
    groups = tomllib.loads(pyproject).get("dependency-groups", {})
    for dependency in groups.get("lint-format", []):
        matched = re.fullmatch(r"ruff\s*==\s*(\S+)", dependency)
        if matched:
            return matched.group(1)
    raise RuffPinError("no exact ruff pin (ruff==X.Y.Z) in the lint-format group of pyproject.toml")


def pre_commit_rev(pre_commit: str) -> str:
    matched = PRE_COMMIT_PATTERN.search(pre_commit)
    if not matched:
        raise RuffPinError("no ruff-pre-commit rev in .pre-commit-config.yaml")
    return matched.group(1)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=Path.cwd(), help="the georama checkout")
    root = parser.parse_args().root
    try:
        pinned = pyproject_pin((root / "pyproject.toml").read_text())
        rev = pre_commit_rev((root / ".pre-commit-config.yaml").read_text())
    except RuffPinError as error:
        print(f"::error::{error}")
        return 1
    print(f"pyproject.toml: ruff=={pinned}")
    print(f".pre-commit-config.yaml: v{rev}")
    if rev != pinned:
        print(
            f"::error file=.pre-commit-config.yaml::the ruff pin differs, pyproject.toml has "
            f"ruff=={pinned}, .pre-commit-config.yaml has v{rev}"
        )
        return 1
    print(f"ruff pin agrees: {pinned}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
