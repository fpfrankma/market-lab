"""C-ORF-v2 runner boundaries, and the gate on the return stage.

v2 is a correctness rerun of a frozen calibration. Until its pre-registration is
approved the return stage must be unreachable, and the 2015 boundary must hold
exactly as it did for v1.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
RUNNER = ROOT / "scripts/run_orf_v2.py"


def run(*args):
    return subprocess.run([sys.executable, str(RUNNER), *args],
                          capture_output=True, text=True, cwd=ROOT)


@pytest.mark.parametrize("day", ["2015-01-01", "2019-12-31", "2021-12-31",
                                 "2024-12-31"])
def test_v2_refuses_any_end_reaching_validation_or_holdout(day):
    out = run("--end", day)
    assert out.returncode == 2, out.stderr
    assert "REFUSED" in out.stderr
    assert "Fama-French" not in out.stderr, "it loaded data before refusing"


def test_v2_return_stage_is_approved_and_no_longer_blocks():
    """The stage was approved on 2026-09-10. This asserts the gate is gone
    WITHOUT running the pipeline -- invoking it for real takes ~110 s and is not
    a unit test."""
    out = run("--help")
    assert out.returncode == 0, out.stderr
    assert "portfolio" in out.stdout
    src = (ROOT / "scripts/run_orf_v2.py").read_text(encoding="utf-8")
    assert "BLOCKED" not in src, "the approved return stage still has a gate"
    assert "return 3" not in src


def test_v2_refusal_precedes_the_stage_gate():
    """A forbidden end must be refused even when the stage would also block, so
    the boundary cannot be reached by argument ordering."""
    out = run("--end", "2021-12-31", "--stage", "portfolio")
    assert out.returncode == 2, out.stderr
    assert "REFUSED" in out.stderr
