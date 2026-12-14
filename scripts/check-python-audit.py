"""Fail closed on incomplete scans and unapproved dependency findings."""

import datetime
import json
import re
import sys
from pathlib import Path

# Temporary Space-only exception approved on December 14. Gradio requires
# orjson and no patched release was available. Reassess upon a new release.
SPACE_ORJSON_EXCEPTION = {
    "PYSEC-2026-4403",
    "PYSEC-2026-4404",
    "PYSEC-2026-4405",
    "PYSEC-2026-4406",
}


def check(scope, resolved, report, scan_status, today):
    pins = {}
    for line in resolved.splitlines():
        if line.strip() and not line.startswith("#"):
            name, version = line.strip().split("==")
            pins[re.sub(r"[-_.]+", "-", name.lower())] = version
    seen = {}
    findings = []
    waived = []
    for package in report["dependencies"]:
        name = re.sub(r"[-_.]+", "-", package["name"].lower())
        if "skip_reason" in package:
            raise ValueError(f"Incomplete audit for {name}: {package['skip_reason']}")
        seen[name] = package["version"]
        for advisory in package["vulns"]:
            identifier = advisory["id"]
            approved = (
                scope == "space"
                and name == "orjson"
                and seen[name] == "3.13.0"
                and identifier in SPACE_ORJSON_EXCEPTION
                and today <= datetime.date(2026, 12, 21)
            )
            (waived if approved else findings).append(
                f"{name} {seen[name]} {identifier}"
            )
    if not pins or pins != seen or scan_status != int(bool(findings or waived)):
        raise ValueError("Incomplete audit or unexpected scanner status")
    for item in waived:
        print("Space exception through 2026-12-21:", item)
    if findings:
        raise ValueError("Actionable advisories: " + ", ".join(findings))
    print(f"Checked {len(seen)} dependencies for {scope}.")


if __name__ == "__main__":
    scope, resolved, report, status = sys.argv[1:]
    check(
        scope,
        Path(resolved).read_text(),
        json.loads(Path(report).read_text()),
        int(status),
        datetime.datetime.now(datetime.UTC).date(),
    )
