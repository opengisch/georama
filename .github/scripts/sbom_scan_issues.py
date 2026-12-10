"""Keeps one GitHub issue per scanned image in step with its latest Trivy report.

A target with HIGH or CRITICAL findings gets its issue opened or its body replaced by the report,
a clean target gets its issue closed. Issues of targets no longer scanned (the release left the
supported ones, the pin moved to another image) are closed too. A target without a report (no
SBOM asset, failed scan) keeps its issue as it is, nothing is known about it.
"""

import argparse
import json
import subprocess
import sys
from pathlib import Path

LABEL = "security-scan"


def gh(*arguments: str) -> str:
    return subprocess.run(["gh", *arguments], capture_output=True, text=True, check=True).stdout


def title(target: dict) -> str:
    return f"Vulnerabilities in {target['name']}"


def findings(report: Path) -> int:
    results = json.loads(report.read_text()).get("Results") or []
    return sum(len(result.get("Vulnerabilities") or []) for result in results)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--targets", required=True, help="json list of {name, slug}, every scanned target"
    )
    parser.add_argument(
        "--reports", type=Path, required=True, help="holds <slug>.json and <slug>.md per report"
    )
    arguments = parser.parse_args()

    gh(
        "label",
        "create",
        LABEL,
        "--color",
        "B60205",
        "--force",
        "--description",
        "HIGH or CRITICAL findings of the scheduled image scan",
    )
    open_issues = {
        issue["title"]: str(issue["number"])
        for issue in json.loads(
            gh(
                "issue",
                "list",
                "--label",
                LABEL,
                "--state",
                "open",
                "--limit",
                "1000",
                "--json",
                "number,title",
            )
        )
    }

    for target in json.loads(arguments.targets):
        number = open_issues.pop(title(target), None)
        report = arguments.reports / f"{target['slug']}.json"
        if not report.exists():
            print(f"{target['name']}: no report, issue left as it is")
            continue
        body = str(arguments.reports / f"{target['slug']}.md")
        if findings(report):
            if number:
                gh("issue", "edit", number, "--body-file", body)
                print(f"{target['name']}: issue #{number} updated")
            else:
                url = gh(
                    "issue",
                    "create",
                    "--title",
                    title(target),
                    "--label",
                    LABEL,
                    "--body-file",
                    body,
                )
                print(f"{target['name']}: issue {url.strip()} opened")
        elif number:
            gh(
                "issue",
                "close",
                number,
                "--comment",
                "The latest scan has no HIGH or CRITICAL findings anymore.",
            )
            print(f"{target['name']}: issue #{number} closed, clean")

    for issue_title, number in open_issues.items():
        gh(
            "issue",
            "close",
            number,
            "--comment",
            "No supported release runs this image anymore, it is no longer scanned.",
        )
        print(f"{issue_title}: issue #{number} closed, no longer scanned")
    return 0


if __name__ == "__main__":
    sys.exit(main())
