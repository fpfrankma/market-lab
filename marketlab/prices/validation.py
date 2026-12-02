"""VALIDATION-grade price provider.

Honest about what it is: sufficient to prove the software computes what we
think it computes, and structurally unable to support an alpha claim
(`BacktestResult.alpha_summary()` raises on DataGrade.VALIDATION).

InMemoryProvider is for tests and for constructing datasets with KNOWN answers --
including deliberately planted lead-lag structure, which is how you check that a
lead-lag engine detects real signal and, more importantly, that it reports
nothing when there is nothing there.

(A free-data adapter for Stooq and one for Yahoo's chart endpoint existed in the
private history. Both were removed from the public release: Yahoo's terms forbid
automated collection, and no terms of use could be located for Stooq.)
"""

from __future__ import annotations

from datetime import date

from marketlab.prices.base import Bar, DataGrade, PriceProvider, Security


class InMemoryProvider(PriceProvider):
    """Deterministic provider backed by dicts. For tests and synthetic studies."""

    def __init__(self, securities: dict[str, Security],
                 bars: dict[str, list[Bar]], *, name: str = "in-memory"):
        self._securities = securities
        self._bars = {k: sorted(v, key=lambda b: b.day) for k, v in bars.items()}
        self._name = name

    @property
    def name(self) -> str:
        return self._name

    @property
    def grade(self) -> DataGrade:
        return DataGrade.VALIDATION

    @property
    def has_delisting_returns(self) -> bool:
        return False

    def universe_asof(self, day: date) -> list[Security]:
        """Securities that had listed and had not yet delisted on `day`."""
        out = []
        for s in self._securities.values():
            if s.first_date and s.first_date > day:
                continue
            if s.delisted_on and s.delisted_on <= day:
                continue
            out.append(s)
        return out

    def bars(self, security_id: str, start: date, end: date) -> list[Bar]:
        return [b for b in self._bars.get(security_id, []) if start <= b.day <= end]

    def security(self, security_id: str) -> Security | None:
        return self._securities.get(security_id)
