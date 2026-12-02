"""C-ORF-v3 runner boundaries and the gate on its return stage.

v3 corrects one mapping defect. The 2015 boundary must be enforced before any
data is loaded; the pre-approval gate on the return stage was removed when the
v3 pre-registration was approved on 2026-09-11.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
RUNNER = ROOT / "scripts/run_orf_v3.py"


def run(*args):
    return subprocess.run([sys.executable, str(RUNNER), *args],
                          capture_output=True, text=True, cwd=ROOT)


@pytest.mark.parametrize("day", ["2015-01-01", "2019-12-31", "2021-12-31",
                                 "2024-12-31"])
def test_v3_refuses_any_end_reaching_validation_or_holdout(day):
    out = run("--end", day)
    assert out.returncode == 2, out.stderr
    assert "REFUSED" in out.stderr
    assert "Fama-French" not in out.stderr, "it loaded data before refusing"


def test_v3_return_stage_is_approved_and_no_longer_blocks():
    """Approved 2026-09-11. Asserted without running the pipeline -- a real
    invocation takes ~110 s and is not a unit test."""
    out = run("--help")
    assert out.returncode == 0, out.stderr
    assert "portfolio" in out.stdout
    src = (ROOT / "scripts/run_orf_v3.py").read_text(encoding="utf-8")
    assert "BLOCKED" not in src and "return 3" not in src


def test_v3_refusal_precedes_the_stage_gate():
    out = run("--end", "2021-12-31", "--stage", "portfolio")
    assert out.returncode == 2, out.stderr
    assert "REFUSED" in out.stderr
