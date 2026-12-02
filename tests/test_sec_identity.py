"""SEC fair access: every request to sec.gov declares a real contact.

SEC asks automated clients to declare a User-Agent with a contact
(https://www.sec.gov/os/accessing-edgar-data). Config.sec_user_agent() is the
one place that header is built, and it refuses to run without a contact. These
tests keep it the only place: several one-off scripts once sent an anonymous
"research tool" agent when the contact was unset.

Static, no network, no database.
"""

from __future__ import annotations

import dataclasses
import re
from pathlib import Path

import pytest

from marketlab.config import Config, ConfigError

ROOT = Path(__file__).resolve().parent.parent


def _config(contact: str) -> Config:
    return dataclasses.replace(Config.load(env_file=ROOT / "no-such.env"), contact=contact)


@pytest.mark.parametrize("contact", ["", "you@example.com", "someone@example.com"])
def test_user_agent_refuses_a_missing_or_placeholder_contact(contact):
    with pytest.raises(ConfigError):
        _config(contact).sec_user_agent()


def test_user_agent_carries_the_contact():
    ua = _config("data-team@company.test").sec_user_agent()
    assert "data-team@company.test" in ua
    assert ua.startswith("market-lab")


def _python_files():
    for sub in ("marketlab", "scripts"):
        yield from sorted((ROOT / sub).rglob("*.py"))


def test_every_module_that_calls_sec_gov_uses_the_declared_identity():
    """A module that both names sec.gov and imports an HTTP client must build its
    User-Agent through Config.sec_user_agent()."""
    offenders = []
    for path in _python_files():
        if path.name == "config.py":
            continue
        src = path.read_text(encoding="utf-8")
        talks_to_sec = "sec.gov" in src
        does_http = re.search(r"^\s*import requests\b|^\s*from requests\b", src, re.M)
        uses_client = "EdgarClient(" in src
        if talks_to_sec and (does_http or uses_client):
            if "sec_user_agent(" not in src:
                offenders.append(path.relative_to(ROOT).as_posix())
    assert not offenders, f"these modules call sec.gov without Config.sec_user_agent(): {offenders}"


def test_no_hard_coded_user_agent_for_sec():
    """No literal User-Agent string next to a sec.gov URL."""
    pattern = re.compile(r"""["']User-Agent["']\s*:\s*f?["']""")
    offenders = []
    for path in _python_files():
        src = path.read_text(encoding="utf-8")
        if "sec.gov" in src and pattern.search(src):
            offenders.append(path.relative_to(ROOT).as_posix())
    assert not offenders, offenders
