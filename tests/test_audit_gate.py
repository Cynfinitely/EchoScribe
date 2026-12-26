import datetime
import runpy
from pathlib import Path

import pytest

check = runpy.run_path(
    str(Path(__file__).resolve().parents[1] / "scripts/check-python-audit.py")
)["check"]
pins = "pillow==13.0.0"
report = {
    "dependencies": [
        {"name": "pillow", "version": "13.0.0", "vulns": [{"id": "CVE-2026-137940"}]}
    ]
}


def test_approved_scope_and_deadline():
    check("space", pins, report, 1, datetime.date(2027, 1, 2))
    with pytest.raises(ValueError):
        check("backend", pins, report, 1, datetime.date(2027, 1, 2))
    with pytest.raises(ValueError):
        check("space", pins, report, 1, datetime.date(2027, 1, 3))


def test_incomplete_or_failed_scan_blocks():
    for incomplete, status in [({"dependencies": []}, 0), (report, 2)]:
        with pytest.raises(ValueError):
            check("space", pins, incomplete, status, datetime.date(2026, 12, 14))


@pytest.mark.parametrize(
    "name,version,identifier",
    [
        ("pillow", "13.0.1", "CVE-2026-137940"),
        ("pillow", "13.0.0", "another-advisory"),
        ("orjson", "3.13.0", "PYSEC-2026-4403"),
    ],
)
def test_other_findings_block(name, version, identifier):
    dependency = {"name": name, "version": version, "vulns": [{"id": identifier}]}
    with pytest.raises(ValueError, match="Actionable"):
        check(
            "space",
            f"{name}=={version}",
            {"dependencies": [dependency]},
            1,
            datetime.date(2026, 12, 26),
        )
