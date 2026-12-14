import datetime
import runpy
from pathlib import Path

import pytest

check = runpy.run_path(
    str(Path(__file__).resolve().parents[1] / "scripts/check-python-audit.py")
)["check"]
pins = "orjson==3.13.0"
report = {
    "dependencies": [
        {"name": "orjson", "version": "3.13.0", "vulns": [{"id": "PYSEC-2026-4403"}]}
    ]
}


def test_approved_scope_and_deadline():
    check("space", pins, report, 1, datetime.date(2026, 12, 21))
    with pytest.raises(ValueError):
        check("backend", pins, report, 1, datetime.date(2026, 12, 21))
    with pytest.raises(ValueError):
        check("space", pins, report, 1, datetime.date(2026, 12, 22))


def test_incomplete_or_failed_scan_blocks():
    for incomplete, status in [({"dependencies": []}, 0), (report, 2)]:
        with pytest.raises(ValueError):
            check("space", pins, incomplete, status, datetime.date(2026, 12, 14))
