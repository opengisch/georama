"""Keeps one GitHub issue per scanned image in step with its latest Trivy report.

A target with HIGH or CRITICAL findings that have a fix gets its issue opened, any other
target gets its issue closed. Issues of targets no longer scanned (a newer release came out,
the pin moved to another image) are closed too.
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


def fixable_findings(report: Path) -> int:
    results = json.loads(report.read_text()).get("Results") or []
    return sum(
        1
        for result in results
        for vulnerability in result.get("Vulnerabilities") or []
        if vulnerability.get("FixedVersion")
    )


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
        "Fixable HIGH or CRITICAL findings of the scheduled image scan",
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
        if fixable_findings(report):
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
                "The latest scan has no fixable HIGH or CRITICAL findings anymore.",
            )
            print(f"{target['name']}: issue #{number} closed, nothing to fix")

    for issue_title, number in open_issues.items():
        gh(
            "issue",
            "close",
            number,
            "--comment",
            "The latest release no longer runs this target, it is no longer scanned.",
        )
        print(f"{issue_title}: issue #{number} closed, no longer scanned")
    return 0


if __name__ == "__main__":
    sys.exit(main())
