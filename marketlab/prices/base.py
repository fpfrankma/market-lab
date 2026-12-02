"""Price provider interface, and the validation/research grade separation.

TWO KINDS OF CLAIM
==================

A backtest can support two very different statements:

    "the software computes what I think it computes"   -- pipeline validation
    "this signal earns abnormal return"                -- alpha claim

The first is honest on cheap, imperfect data. The second is not, and the failure
is not subtle: a price source without delisted securities is biased in the same
direction as almost every hypothesis worth testing, because the firms that
vanished did worse than the firms that stayed.

So `DataGrade` is not metadata. `BacktestResult.alpha_summary()` RAISES on
validation-grade data. You can run every pipeline test you like on free data;
you structurally cannot produce an alpha number from it.

DELISTING RETURNS
=================

Having delisted tickers is not the same as having delisting returns. Shumway
(1997, 1999) showed CRSP itself systematically misses the delisting returns of
poorly-performing firms -- precisely the ones that matter -- and the standard
corrections are roughly -30% for NYSE/AMEX and -55% for Nasdaq performance-
related delistings with a missing return.

A provider therefore must answer three questions, not one:
  1. does the security still exist?          -> delisting date
  2. why did it stop existing?               -> delisting reason
  3. what did the last holder actually get?  -> delisting return

Providers that cannot answer (3) must say so, and the research code applies a
Shumway correction and records that it did.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import Enum, IntEnum


class DataGrade(IntEnum):
    """How much a result computed on this data is allowed to claim."""

    #: Free or imperfect. Survivorship bias unquantified, delisting returns
    #: absent. Sufficient to prove the software runs. No alpha claim, ever.
    VALIDATION = 1

    #: Survivorship-bias-free with delisted securities, corporate actions and
    #: either delisting returns or a documented reason code we can correct from.
    RESEARCH = 2


class DelistingReason(str, Enum):
    """Why a security stopped trading.

    The distinction that matters is performance-related vs everything else: a
    merger at a premium and a bankruptcy at zero are both 'delisted', and
    treating them alike is how survivorship bias hides in a dataset that
    nominally includes delisted names.
    """
    MERGER = "merger"
    ACQUISITION = "acquisition"
    BANKRUPTCY = "bankruptcy"
    LIQUIDATION = "liquidation"
    EXCHANGE_RULE = "exchange_rule"       # failed listing standards
    GOING_PRIVATE = "going_private"
    UNKNOWN = "unknown"

    @property
    def performance_related(self) -> bool:
        return self in {
            DelistingReason.BANKRUPTCY,
            DelistingReason.LIQUIDATION,
            DelistingReason.EXCHANGE_RULE,
        }


# Shumway's corrections for missing performance-related delisting returns.
# These are IMPUTATIONS, not observations. Every result that depends on them
# must say so and must be re-run under the alternatives below.
SHUMWAY_NYSE_AMEX = Decimal("-0.30")
SHUMWAY_NASDAQ = Decimal("-0.55")

#: Plausible alternatives for sensitivity analysis. -1.00 is total loss, 0.00 is
#: the naive "ignore it" assumption most retail backtests make implicitly. If a
#: result flips between these, it is a statement about the imputation and not
#: about the market.
IMPUTATION_SCENARIOS: dict[str, Decimal] = {
    "shumway": Decimal("0"),            # sentinel: use the exchange-specific value
    "total_loss": Decimal("-1.00"),
    "half_loss": Decimal("-0.50"),
    "no_adjustment": Decimal("0.00"),
}


class ImputationMethod(str, Enum):
    OBSERVED = "observed"                    # the vendor supplied a real return
    SHUMWAY_NYSE_AMEX = "shumway_nyse_amex"
    SHUMWAY_NASDAQ = "shumway_nasdaq"
    SCENARIO = "scenario"                    # a sensitivity-run override
    UNAVAILABLE = "unavailable"              # genuinely unknown; drop the observation


@dataclass(frozen=True)
class DelistingReturn:
    """A terminal return together with how we came to believe it.

    The value and its provenance travel together deliberately. A backtest that
    stores only the number cannot later answer "how much of this result is the
    imputation?", which is the question amendment 2 exists to keep answerable.
    """
    value: Decimal | None
    method: ImputationMethod
    reason: DelistingReason

    @property
    def is_imputed(self) -> bool:
        return self.method not in (ImputationMethod.OBSERVED,
                                   ImputationMethod.UNAVAILABLE)


@dataclass(frozen=True)
class Bar:
    """One daily bar.

    ONE CONVENTION, ENFORCED ACROSS PROVIDERS
    =========================================

    `open/high/low/close/volume` are on the **tradable scale** -- the price and
    share count you would actually have transacted at, up to split adjustment
    (which is scale-invariant and keeps the series continuous). `adj_factor`
    multiplies `close` onto the **total-return series**.

        traded price     -> bar.close            execution, ADV, price filters
        return series    -> bar.adjusted_close   returns, oracle comparisons

    Providers disagreed on this once: one stored the traded price with a factor
    to adjusted, the other stored the adjusted price with a factor back to
    traded. Same field, opposite meanings, and the resulting `dollar_volume`
    silently mixed a dividend-adjusted price with a split-adjusted share count.
    The direction below is the only one permitted.

    Storing adjusted prices *alone* is also a subtle look-ahead: today's factor
    encodes every distribution since, so a 2009 "price" would depend on 2024
    corporate actions. Keeping the traded price and the factor separately means
    execution modelling never touches a synthetic number.
    """
    security_id: str
    day: date
    open: Decimal | None
    high: Decimal | None
    low: Decimal | None
    #: As traded (split-adjusted scale). Use for fills, ADV and price screens.
    close: Decimal | None
    volume: int | None
    #: Multiplier from `close` onto the total-return series.
    adj_factor: Decimal = Decimal(1)

    @property
    def adjusted_close(self) -> Decimal | None:
        """Total-return-series price. Use for returns, never for fills."""
        if self.close is None:
            return None
        return self.close * self.adj_factor

    @property
    def dollar_volume(self) -> Decimal | None:
        """Traded price times traded shares. Deliberately not the adjusted
        price: a dividend-adjusted close against a split-adjusted volume is not
        a dollar amount that ever changed hands."""
        if self.close is None or self.volume is None:
            return None
        return self.close * self.volume


@dataclass(frozen=True)
class Security:
    """A security's identity over time.

    `security_id` is a STABLE identifier that survives ticker changes -- the
    provider's permno equivalent. Research code keys on this, never on ticker.
    Tickers are recycled after delisting: 'ENE' is not Enron today, and joining
    history on ticker silently splices two companies together.
    """
    security_id: str
    ticker: str
    name: str
    exchange: str | None
    first_date: date | None
    last_date: date | None
    delisted_on: date | None
    delisting_reason: DelistingReason
    #: Total return to the final holder AS REPORTED BY THE VENDOR. None means
    #: the vendor did not supply one -- which is not zero, and not a loss.
    #: Imputation happens in delisting_return_for(), never here, so an observed
    #: value and a guessed one can never be confused downstream.
    observed_delisting_return: Decimal | None

    @property
    def is_delisted(self) -> bool:
        return self.delisted_on is not None


class PriceProvider(ABC):
    """What research code is allowed to ask for prices.

    Deliberately small. Every method takes or returns point-in-time data, and
    nothing exposes 'the current list of tickers', which is the single most
    common way survivorship bias enters a retail backtest.
    """

    @property
    @abstractmethod
    def name(self) -> str: ...

    @property
    @abstractmethod
    def grade(self) -> DataGrade: ...

    @property
    @abstractmethod
    def has_delisting_returns(self) -> bool:
        """True only if the provider supplies the actual return to the final
        holder. Providers with delisted price history but no terminal value
        return False, and the research code applies a Shumway correction."""

    @abstractmethod
    def universe_asof(self, day: date) -> list[Security]:
        """Securities tradable on `day`, as known on `day`.

        Must include names that later delisted and exclude names that had not
        yet listed. A provider that cannot do this is VALIDATION grade by
        definition, whatever else it offers.
        """

    @abstractmethod
    def bars(self, security_id: str, start: date, end: date) -> list[Bar]: ...

    @abstractmethod
    def security(self, security_id: str) -> Security | None: ...

    def delisting_return_for(self, security: Security, *,
                             scenario: str | None = None) -> DelistingReturn:
        """Terminal return with its provenance attached.

        `scenario` overrides the imputation for a sensitivity run. It never
        overrides an OBSERVED return: the point of sensitivity analysis is to
        vary what we guessed, not what we measured.

        Non-performance-related delistings with no recorded return come back
        UNAVAILABLE rather than imputed. A merger at an unknown price is
        genuinely unknown, and a Shumway correction there would be inventing a
        loss for a firm that was probably bought at a premium.
        """
        if security.observed_delisting_return is not None:
            return DelistingReturn(security.observed_delisting_return,
                                   ImputationMethod.OBSERVED,
                                   security.delisting_reason)

        if not security.delisting_reason.performance_related:
            return DelistingReturn(None, ImputationMethod.UNAVAILABLE,
                                   security.delisting_reason)

        if scenario is not None and scenario != "shumway":
            if scenario not in IMPUTATION_SCENARIOS:
                raise ValueError(f"unknown imputation scenario {scenario!r}")
            return DelistingReturn(IMPUTATION_SCENARIOS[scenario],
                                   ImputationMethod.SCENARIO,
                                   security.delisting_reason)

        exch = (security.exchange or "").upper()
        if "NASDAQ" in exch:
            return DelistingReturn(SHUMWAY_NASDAQ, ImputationMethod.SHUMWAY_NASDAQ,
                                   security.delisting_reason)
        return DelistingReturn(SHUMWAY_NYSE_AMEX, ImputationMethod.SHUMWAY_NYSE_AMEX,
                               security.delisting_reason)
