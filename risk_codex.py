#!/usr/bin/env python3
"""
Scientific Stock Operator — Risk Codex
I cannot promise the market will reward me.
I can promise I will never ask capital to obey an untested opinion.
"""

from __future__ import annotations

from dataclasses import dataclass, field, asdict
from enum import Enum
from math import sqrt, log, exp
from typing import Iterable, Optional
import json
import random
import statistics


class Side(str, Enum):
    LONG = "long"
    SHORT = "short"


class Alignment(str, Enum):
    STRONG = "strong"
    MIXED_GROUP = "mixed_group"
    ISOLATED_STRENGTH = "isolated_strength"
    WEAK = "weak"


class Regime(str, Enum):
    ADVANCE = "advance"
    DECLINE = "decline"
    RANGE = "range"
    UNSTABLE = "unstable"


class SourceRank(int, Enum):
    AUDITED_FILING = 1
    EXCHANGE_REGULATORY = 2
    VERIFIED_MANAGEMENT = 3
    INDEPENDENT_RESEARCH = 4
    RUMOR_OR_TIP = 5


def recovery_gain_required(loss_fraction: float) -> float:
    if loss_fraction >= 1.0:
        raise ValueError("A 100% loss cannot be recovered by a finite gain.")
    if loss_fraction < 0:
        raise ValueError("loss_fraction must be >= 0")
    return loss_fraction / (1.0 - loss_fraction)


def compounded_drawdown(returns: Iterable[float]) -> dict:
    equity = peak = 1.0
    max_dd = 0.0
    path = [1.0]
    for r in returns:
        equity *= 1.0 + r
        path.append(equity)
        peak = max(peak, equity)
        dd = (peak - equity) / peak if peak else 0.0
        max_dd = max(max_dd, dd)
    rec = recovery_gain_required(max_dd) if max_dd < 1 else float("inf")
    return {"ending_equity": equity, "max_drawdown": max_dd,
            "recovery_required": rec, "path": path}


@dataclass
class RiskBudget:
    """Book-wide: max position = permitted account risk / risk per share."""
    account_equity: float
    risk_fraction_per_idea: float = 0.01
    max_gross_exposure: float = 1.0
    max_correlated_cluster: float = 0.03
    max_leverage: float = 1.0

    def __post_init__(self) -> None:
        if self.account_equity <= 0:
            raise ValueError("account_equity must be positive")
        if not (0 < self.risk_fraction_per_idea < 0.25):
            raise ValueError("risk_fraction_per_idea should be a small positive fraction")

    @property
    def permitted_risk_dollars(self) -> float:
        return self.account_equity * self.risk_fraction_per_idea

    def shares_for_risk(self, entry: float, invalidation: float, side: Side = Side.LONG) -> int:
        risk_per_share = abs(entry - invalidation)
        if risk_per_share <= 0:
            raise ValueError("entry and invalidation must differ")
        raw = self.permitted_risk_dollars / risk_per_share
        notional_cap = (self.account_equity * self.max_gross_exposure * self.max_leverage) / entry
        return max(0, int(min(raw, notional_cap)))

    def dollars_at_risk(self, shares: int, entry: float, invalidation: float) -> float:
        return abs(entry - invalidation) * shares


def alignment_size_multiplier(alignment: Alignment) -> float:
    return {
        Alignment.STRONG: 1.00,
        Alignment.MIXED_GROUP: 0.50,
        Alignment.ISOLATED_STRENGTH: 0.25,
        Alignment.WEAK: 0.00,
    }[alignment]


@dataclass
class LiquidityProfile:
    average_daily_volume: float
    bid_ask_spread: float
    displayed_price: float
    free_float_shares: float
    ownership_top10_pct: float = 0.0
    depth_at_touch: float = 0.0
    stressed_volume_fraction: float = 0.35
    max_participation: float = 0.10

    def days_to_exit(self, shares: int, stressed: bool = False) -> float:
        vol = self.average_daily_volume * (self.stressed_volume_fraction if stressed else 1.0)
        usable = max(vol * self.max_participation, 1.0)
        return shares / usable

    def market_impact_estimate(self, shares: int, stressed: bool = False) -> float:
        vol = max(self.average_daily_volume * (self.stressed_volume_fraction if stressed else 1.0), 1.0)
        participation = shares / vol
        conc = 1.0 + self.ownership_top10_pct
        return self.displayed_price * 0.10 * sqrt(max(participation, 0.0)) * conc

    def realized_sell_price(self, shares: int, urgency: float = 0.0, stressed: bool = False) -> float:
        urgency = max(0.0, min(1.0, urgency))
        impact = self.market_impact_estimate(shares, stressed=stressed)
        urgency_cost = impact * urgency + self.bid_ask_spread * urgency
        return self.displayed_price - self.bid_ask_spread - impact - urgency_cost

    def paper_vs_realizable(self, shares: int, stressed: bool = True) -> dict:
        paper = self.displayed_price * shares
        real = self.realized_sell_price(shares, urgency=0.8, stressed=stressed) * shares
        return {
            "paper_value": paper,
            "realizable_value": real,
            "haircut": paper - real,
            "haircut_pct": (paper - real) / paper if paper else 0.0,
            "stressed_days_to_exit": self.days_to_exit(shares, stressed=True),
        }


@dataclass
class Expectancy:
    p_gain: float
    gain: float
    p_loss: float
    loss: float
    costs: float = 0.0

    def __post_init__(self) -> None:
        if self.p_gain + self.p_loss > 1.0 + 1e-9:
            raise ValueError("probabilities exceed 1")
        if min(self.p_gain, self.p_loss) < 0:
            raise ValueError("probabilities must be non-negative")

    @property
    def expected_value(self) -> float:
        return self.p_gain * self.gain - self.p_loss * self.loss - self.costs

    @property
    def payoff_ratio(self) -> float:
        return self.gain / self.loss if self.loss else float("inf")

    @property
    def favorable(self) -> bool:
        return self.expected_value > 0


@dataclass
class Thesis:
    symbol: str
    side: Side
    entry: float
    invalidation: float
    time_stop_sessions: Optional[int] = None
    fundamental_breaks: list[str] = field(default_factory=list)
    notes: str = ""

    def invalidated_by_price(self, last: float) -> bool:
        if self.side is Side.LONG:
            return last <= self.invalidation
        return last >= self.invalidation

    def risk_per_share(self) -> float:
        return abs(self.entry - self.invalidation)


@dataclass
class MarketDiagnosis:
    regime: Regime
    price_structure_higher_highs: bool
    volume_confirms_direction: bool
    breadth_expanding: bool
    volatility_elevated: bool
    liquidity_adequate: bool
    news_behavior_divergence: bool = False

    def deteriorating(self) -> bool:
        if self.regime in (Regime.DECLINE, Regime.UNSTABLE):
            return True
        weak = 0
        weak += not self.price_structure_higher_highs
        weak += not self.volume_confirms_direction
        weak += not self.breadth_expanding
        weak += self.volatility_elevated
        weak += 2 * (not self.liquidity_adequate)
        weak += self.news_behavior_divergence
        return weak >= 3

    def alignment_with_stock(self, stock_rs: float, group_rs: float) -> Alignment:
        stock_strong = stock_rs > 0
        group_strong = group_rs > 0
        market_ok = self.regime in (Regime.ADVANCE, Regime.RANGE) and not self.deteriorating()
        if market_ok and group_strong and stock_strong:
            return Alignment.STRONG
        if market_ok and not group_strong and stock_strong:
            return Alignment.ISOLATED_STRENGTH
        if market_ok and group_strong and not stock_strong:
            return Alignment.MIXED_GROUP
        if not market_ok and stock_strong:
            return Alignment.ISOLATED_STRENGTH
        return Alignment.WEAK


@dataclass
class InformationClaim:
    claim: str
    source_rank: SourceRank
    dated: str
    primary_source_url: str = ""
    already_in_price: bool = False
    changes_cash_flow: bool = False
    changes_risk: bool = False

    def actionable(self) -> bool:
        if self.source_rank is SourceRank.RUMOR_OR_TIP:
            return False
        if self.already_in_price and not self.changes_risk:
            return False
        return self.changes_cash_flow or self.changes_risk


@dataclass
class Position:
    thesis: Thesis
    shares: int
    liquidity: LiquidityProfile
    alignment: Alignment
    expectancy: Optional[Expectancy] = None
    source: Optional[InformationClaim] = None

    @property
    def notional(self) -> float:
        return self.shares * self.thesis.entry

    @property
    def planned_loss(self) -> float:
        return self.shares * self.thesis.risk_per_share()

    def forced_exit_loss(self, last: float, urgency: float = 1.0, stressed: bool = True) -> float:
        px = self.liquidity.realized_sell_price(self.shares, urgency=urgency, stressed=stressed)
        if self.thesis.side is Side.LONG:
            return (self.thesis.entry - px) * self.shares
        return (px - self.thesis.entry) * self.shares


@dataclass
class Portfolio:
    budget: RiskBudget
    positions: list[Position] = field(default_factory=list)
    clusters: dict[str, list[str]] = field(default_factory=dict)

    def gross_exposure(self) -> float:
        return sum(p.notional for p in self.positions)

    def net_exposure(self) -> float:
        net = 0.0
        for p in self.positions:
            sign = 1.0 if p.thesis.side is Side.LONG else -1.0
            net += sign * p.notional
        return net

    def planned_risk(self) -> float:
        return sum(p.planned_loss for p in self.positions)

    def cluster_risk(self, theme: str) -> float:
        symbols = set(self.clusters.get(theme, []))
        return sum(p.planned_loss for p in self.positions if p.thesis.symbol in symbols)

    def violations(self) -> list[str]:
        notes: list[str] = []
        eq = self.budget.account_equity
        if self.planned_risk() > eq * 0.06:
            notes.append(f"Aggregate planned risk {self.planned_risk():.0f} exceeds 6% of equity.")
        if self.gross_exposure() > eq * self.budget.max_gross_exposure * self.budget.max_leverage + 1e-6:
            notes.append("Gross exposure exceeds budget cap.")
        for theme in self.clusters:
            cap = eq * self.budget.max_correlated_cluster
            cr = self.cluster_risk(theme)
            if cr > cap + 1e-6:
                notes.append(f"Cluster '{theme}' risk {cr:.0f} exceeds cap {cap:.0f}.")
        for p in self.positions:
            if p.planned_loss > self.budget.permitted_risk_dollars + 1e-6:
                notes.append(f"{p.thesis.symbol} planned loss exceeds single-idea budget.")
            if p.alignment is Alignment.WEAK:
                notes.append(f"{p.thesis.symbol} is WEAK alignment — step aside.")
            days = p.liquidity.days_to_exit(p.shares, stressed=True)
            if days > 5:
                notes.append(f"{p.thesis.symbol} stressed exit is {days:.1f} days.")
            if p.source and p.source.source_rank is SourceRank.RUMOR_OR_TIP:
                notes.append(f"{p.thesis.symbol} is a tip without independent demand.")
            if p.expectancy and not p.expectancy.favorable:
                notes.append(f"{p.thesis.symbol} expectancy is not favorable after costs.")
        return notes

    def can_add(self, candidate: Position) -> tuple[bool, list[str]]:
        trial = Portfolio(self.budget, self.positions + [candidate], self.clusters)
        v = trial.violations()
        return (len(v) == 0, v)


@dataclass
class OperatorDecision:
    accepted: bool
    shares: int
    planned_loss: float
    alignment: Alignment
    reasons: list[str]
    warnings: list[str]
    realized_exit_preview: dict


def decide(
    budget: RiskBudget,
    thesis: Thesis,
    liquidity: LiquidityProfile,
    diagnosis: MarketDiagnosis,
    stock_rs: float,
    group_rs: float,
    expectancy: Optional[Expectancy] = None,
    source: Optional[InformationClaim] = None,
    portfolio: Optional[Portfolio] = None,
) -> OperatorDecision:
    reasons: list[str] = []
    warnings: list[str] = []

    if thesis.risk_per_share() <= 0:
        return OperatorDecision(False, 0, 0.0, Alignment.WEAK, ["No invalidation defined."], [], {})

    alignment = diagnosis.alignment_with_stock(stock_rs, group_rs)
    if alignment is Alignment.WEAK:
        reasons.append("Market, group, and stock are not aligned. Step aside.")
    if diagnosis.deteriorating() and thesis.side is Side.LONG:
        reasons.append("Vital signs deteriorating; long risk is not confirmed.")
    if source and not source.actionable():
        reasons.append("Information is a tip, already priced, or does not change cash flow/risk.")
    if expectancy and not expectancy.favorable:
        reasons.append("Expected value after costs is not positive.")

    preview_shares = budget.shares_for_risk(thesis.entry, thesis.invalidation, thesis.side)
    preview_shares = int(preview_shares * alignment_size_multiplier(alignment))

    liq = liquidity.paper_vs_realizable(max(preview_shares, 1), stressed=True)
    if liq["stressed_days_to_exit"] > 5 and preview_shares > 0:
        warnings.append(f"Stressed liquidation may take {liq['stressed_days_to_exit']:.1f} days.")
        while preview_shares > 0 and liquidity.days_to_exit(preview_shares, stressed=True) > 5:
            preview_shares = int(preview_shares * 0.8)

    if liq["haircut_pct"] > 0.08:
        warnings.append(f"Realizable haircut under stress is {liq['haircut_pct']:.1%} of paper value.")

    planned = preview_shares * thesis.risk_per_share()
    candidate = Position(thesis, preview_shares, liquidity, alignment, expectancy, source)

    if portfolio is not None and preview_shares > 0:
        ok, viol = portfolio.can_add(candidate)
        if not ok:
            reasons.extend(viol)

    accepted = preview_shares > 0 and not reasons
    if not accepted:
        preview_shares, planned = 0, 0.0

    return OperatorDecision(
        accepted=accepted,
        shares=preview_shares,
        planned_loss=planned,
        alignment=alignment,
        reasons=reasons,
        warnings=warnings,
        realized_exit_preview=liquidity.paper_vs_realizable(max(candidate.shares, 1), stressed=True),
    )


def kelly_fraction(p_gain: float, payoff_ratio: float) -> float:
    if payoff_ratio <= 0:
        return 0.0
    return max(0.0, p_gain - (1.0 - p_gain) / payoff_ratio)


def operator_fraction(p_gain: float, payoff_ratio: float, haircut: float = 0.25) -> float:
    """Quarter-Kelly: survival over maximization."""
    return kelly_fraction(p_gain, payoff_ratio) * haircut


@dataclass
class DecisionRecord:
    symbol: str
    known_at_the_time: dict
    action: str
    outcome: Optional[dict] = None
    process_error: Optional[str] = None

    def to_json(self) -> str:
        return json.dumps(asdict(self), default=str, indent=2)


# =============================================================================
# Advanced Quantitative Engines (v2.0)
# =============================================================================

def behavioral_guardrail_score(
    thesis: Thesis,
    diagnosis: MarketDiagnosis,
    alignment: Alignment,
    liquidity: LiquidityProfile,
    shares: int,
    expectancy: Optional[Expectancy] = None,
    source: Optional[InformationClaim] = None,
) -> dict:
    """Quantify process discipline and behavioral risk guardrails (0-100)."""
    score = 0
    flags: list[str] = []

    # 1. Defined invalidation & asymmetric stop structure (20 pts)
    if thesis.risk_per_share() > 0:
        stop_pct = thesis.risk_per_share() / max(thesis.entry, 1e-6)
        if 0.005 <= stop_pct <= 0.15:
            score += 20
        else:
            score += 12
            flags.append(
                f"Stop distance ({stop_pct:.1%}) is outside typical 0.5%-15% structural range."
            )
    else:
        flags.append("Missing invalidation level — uncontrolled tail risk.")

    # 2. Market regime & multi-timeframe alignment (25 pts)
    if alignment is Alignment.STRONG and not diagnosis.deteriorating():
        score += 25
    elif alignment is Alignment.MIXED_GROUP and not diagnosis.deteriorating():
        score += 17
        flags.append("Mixed group leadership — reduced conviction sizing applied.")
    elif alignment is Alignment.ISOLATED_STRENGTH:
        score += 10
        flags.append("Isolated strength without broad confirmation — high whipsaw risk.")
    else:
        flags.append("Counter-regime or weak alignment — elevated FOMO / catching-knife risk.")

    # 3. Information provenance discipline (20 pts)
    if source is None:
        score += 12
    elif source.source_rank is SourceRank.RUMOR_OR_TIP:
        flags.append("Tip/rumor provenance detected — unverified narrative bias.")
    elif source.actionable():
        rank_bonus = {
            SourceRank.AUDITED_FILING: 20,
            SourceRank.EXCHANGE_REGULATORY: 19,
            SourceRank.VERIFIED_MANAGEMENT: 17,
            SourceRank.INDEPENDENT_RESEARCH: 15,
        }.get(source.source_rank, 12)
        score += rank_bonus
    else:
        score += 6
        flags.append("Catalyst may already be priced in or lacks cash-flow/risk impact.")

    # 4. Mathematical expectancy after costs (20 pts)
    if expectancy is None:
        score += 10
    elif expectancy.favorable:
        score += 20 if expectancy.payoff_ratio >= 2.0 else 15
    else:
        flags.append("Negative post-cost expectancy — mathematically unfavorable bet.")

    # 5. Stressed liquidity & exitability (15 pts)
    stressed_days = liquidity.days_to_exit(max(shares, 1), stressed=True)
    haircut_pct = liquidity.paper_vs_realizable(max(shares, 1), stressed=True)["haircut_pct"]
    if stressed_days <= 2.0 and haircut_pct <= 0.04:
        score += 15
    elif stressed_days <= 5.0 and haircut_pct <= 0.08:
        score += 10
        flags.append("Moderate stressed market impact — prefer passive slicing.")
    else:
        score += 3
        flags.append("Liquidity trap risk under stressed volume — forced exit haircut elevated.")

    if score >= 90:
        grade = "A+"
    elif score >= 80:
        grade = "A"
    elif score >= 70:
        grade = "B"
    elif score >= 55:
        grade = "C"
    elif score >= 40:
        grade = "D"
    else:
        grade = "F"

    return {
        "score": score,
        "grade": grade,
        "flags": flags,
    }


def _percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = (len(sorted_vals) - 1) * pct
    lo = int(idx)
    hi = min(lo + 1, len(sorted_vals) - 1)
    frac = idx - lo
    return sorted_vals[lo] * (1.0 - frac) + sorted_vals[hi] * frac


def monte_carlo_stress_test(
    initial_equity: float = 100_000.0,
    win_rate: float = 0.45,
    payoff_ratio: float = 2.2,
    risk_fraction: float = 0.01,
    num_trades: int = 100,
    num_paths: int = 600,
    cost_r: float = 0.05,
    seed: Optional[int] = 42,
) -> dict:
    """Multi-path Monte Carlo equity and drawdown stress simulator."""
    num_trades = max(10, min(500, int(num_trades)))
    num_paths = max(50, min(2000, int(num_paths)))
    win_rate = max(0.01, min(0.99, float(win_rate)))
    payoff_ratio = max(0.1, float(payoff_ratio))
    risk_fraction = max(0.001, min(0.25, float(risk_fraction)))
    cost_r = max(0.0, float(cost_r))

    rng = random.Random(seed)
    ending_equities: list[float] = []
    max_drawdowns: list[float] = []
    step_values: list[list[float]] = [[] for _ in range(num_trades + 1)]
    sample_paths: list[list[float]] = []

    ruin_20 = 0
    ruin_50 = 0
    profitable = 0

    for p in range(num_paths):
        eq = initial_equity
        peak = eq
        max_dd = 0.0
        path = [round(eq, 2)]
        step_values[0].append(eq)

        for t in range(1, num_trades + 1):
            if rng.random() < win_rate:
                r_mult = payoff_ratio - cost_r
            else:
                r_mult = -1.0 - cost_r
            eq = max(0.0, eq * (1.0 + risk_fraction * r_mult))
            if eq > peak:
                peak = eq
            dd = (peak - eq) / peak if peak > 0 else 1.0
            if dd > max_dd:
                max_dd = dd
            step_values[t].append(eq)
            if p < 8:
                path.append(round(eq, 2))

        ending_equities.append(eq)
        max_drawdowns.append(max_dd)
        if max_dd >= 0.20:
            ruin_20 += 1
        if max_dd >= 0.50:
            ruin_50 += 1
        if eq > initial_equity:
            profitable += 1
        if p < 8:
            sample_paths.append(path)

    ending_equities.sort()
    max_drawdowns.sort()

    p05_curve, p25_curve, p50_curve, p75_curve, p95_curve = [], [], [], [], []
    for t in range(num_trades + 1):
        vals = sorted(step_values[t])
        p05_curve.append(round(_percentile(vals, 0.05), 2))
        p25_curve.append(round(_percentile(vals, 0.25), 2))
        p50_curve.append(round(_percentile(vals, 0.50), 2))
        p75_curve.append(round(_percentile(vals, 0.75), 2))
        p95_curve.append(round(_percentile(vals, 0.95), 2))

    p95_dd = _percentile(max_drawdowns, 0.95)
    med_dd = _percentile(max_drawdowns, 0.50)
    expectancy_r = win_rate * (payoff_ratio - cost_r) - (1.0 - win_rate) * (1.0 + cost_r)

    return {
        "initial_equity": initial_equity,
        "num_trades": num_trades,
        "num_paths": num_paths,
        "expectancy_r": round(expectancy_r, 4),
        "median_ending_equity": round(_percentile(ending_equities, 0.50), 2),
        "p05_ending_equity": round(_percentile(ending_equities, 0.05), 2),
        "p95_ending_equity": round(_percentile(ending_equities, 0.95), 2),
        "median_max_drawdown": round(med_dd, 4),
        "p95_max_drawdown": round(p95_dd, 4),
        "recovery_required_p95": round(recovery_gain_required(min(p95_dd, 0.999)), 4),
        "prob_profit": round(profitable / num_paths, 4),
        "prob_drawdown_20pct": round(ruin_20 / num_paths, 4),
        "prob_drawdown_50pct": round(ruin_50 / num_paths, 4),
        "percentile_curves": {
            "p05": p05_curve,
            "p25": p25_curve,
            "p50": p50_curve,
            "p75": p75_curve,
            "p95": p95_curve,
        },
        "sample_paths": sample_paths,
    }


def kelly_optimization_curve(
    win_rate: float,
    payoff_ratio: float,
    cost_r: float = 0.05,
) -> dict:
    """Compute Kelly criterion fractions and geometric growth vs risk curve."""
    win_rate = max(0.01, min(0.99, float(win_rate)))
    payoff_ratio = max(0.1, float(payoff_ratio))
    cost_r = max(0.0, float(cost_r))

    net_win = max(0.01, payoff_ratio - cost_r)
    net_loss = 1.0 + cost_r
    eff_payoff = net_win / net_loss

    full_k = kelly_fraction(win_rate, eff_payoff) / net_loss
    half_k = full_k * 0.5
    quarter_k = full_k * 0.25
    breakeven_wr = net_loss / (net_win + net_loss)
    expectancy_r = win_rate * net_win - (1.0 - win_rate) * net_loss

    max_f = min(max(full_k * 1.6, 0.06), 0.35)
    points = []
    steps = 24
    for i in range(steps + 1):
        f = (max_f * i) / steps
        if 1.0 - f * net_loss <= 0.001:
            g = -0.5
        else:
            g = win_rate * log(1.0 + f * net_win) + (1.0 - win_rate) * log(1.0 - f * net_loss)
        # Approximate 95th-percentile drawdown over 100 trades heuristic
        dd95 = min(0.99, 1.0 - exp(-f * net_loss * (10.0 * (1.0 - win_rate) + 3.5)))
        points.append({
            "risk_fraction": round(f, 4),
            "expected_log_growth": round(g, 6),
            "expected_growth_100": round((exp(g * 100) - 1.0) if g > -0.1 else -0.99, 4),
            "est_drawdown_95": round(dd95, 4),
        })

    return {
        "full_kelly": round(full_k, 4),
        "half_kelly": round(half_k, 4),
        "quarter_kelly": round(quarter_k, 4),
        "breakeven_win_rate": round(breakeven_wr, 4),
        "expectancy_r": round(expectancy_r, 4),
        "favorable": expectancy_r > 0,
        "curve": points,
    }


def liquidity_execution_schedule(
    liquidity: LiquidityProfile,
    shares: int,
    urgency: float = 0.5,
) -> dict:
    """Institutional execution & stressed market impact schedule."""
    shares = max(1, int(shares))
    urgency = max(0.0, min(1.0, float(urgency)))

    normal = liquidity.paper_vs_realizable(shares, stressed=False)
    stressed = liquidity.paper_vs_realizable(shares, stressed=True)

    normal_sell_px = liquidity.realized_sell_price(shares, urgency=urgency, stressed=False)
    stressed_sell_px = liquidity.realized_sell_price(shares, urgency=urgency, stressed=True)
    normal_impact = liquidity.market_impact_estimate(shares, stressed=False)
    stressed_impact = liquidity.market_impact_estimate(shares, stressed=True)

    # Optimal VWAP slice schedule under normal & stressed participation caps
    max_daily_normal = max(1, int(liquidity.average_daily_volume * liquidity.max_participation))
    max_daily_stressed = max(
        1, int(liquidity.average_daily_volume * liquidity.stressed_volume_fraction * liquidity.max_participation)
    )

    slices = []
    remaining = shares
    day = 1
    while remaining > 0 and day <= 10:
        qty = min(remaining, max_daily_stressed)
        pct_of_order = qty / shares
        slices.append({
            "day": day,
            "shares": qty,
            "pct_order": round(pct_of_order, 4),
            "est_notional": round(qty * stressed_sell_px, 2),
        })
        remaining -= qty
        day += 1

    urgency_matrix = []
    for u in [0.0, 0.25, 0.5, 0.75, 1.0]:
        px_s = liquidity.realized_sell_price(shares, urgency=u, stressed=True)
        hc_pct = max(0.0, (liquidity.displayed_price - px_s) / max(liquidity.displayed_price, 1e-6))
        urgency_matrix.append({
            "urgency": u,
            "realized_price": round(px_s, 4),
            "haircut_pct": round(hc_pct, 4),
            "realizable_value": round(px_s * shares, 2),
        })

    return {
        "shares": shares,
        "paper_value": round(liquidity.displayed_price * shares, 2),
        "normal_realized_price": round(normal_sell_px, 4),
        "stressed_realized_price": round(stressed_sell_px, 4),
        "normal_impact_per_share": round(normal_impact, 4),
        "stressed_impact_per_share": round(stressed_impact, 4),
        "normal_days_to_exit": round(liquidity.days_to_exit(shares, stressed=False), 2),
        "stressed_days_to_exit": round(liquidity.days_to_exit(shares, stressed=True), 2),
        "normal_haircut_pct": round(normal["haircut_pct"], 4),
        "stressed_haircut_pct": round(stressed["haircut_pct"], 4),
        "stressed_haircut_dollars": round(stressed["haircut"], 2),
        "max_daily_shares_normal": max_daily_normal,
        "max_daily_shares_stressed": max_daily_stressed,
        "vwap_stressed_slices": slices,
        "urgency_matrix": urgency_matrix,
    }


def portfolio_risk_analytics(
    portfolio: Portfolio,
    daily_vol_pct: float = 0.022,
    intra_cluster_corr: float = 0.65,
    inter_cluster_corr: float = 0.25,
) -> dict:
    """Institutional portfolio risk, correlation VaR/CVaR, and cluster breakdown."""
    eq = portfolio.budget.account_equity
    gross = portfolio.gross_exposure()
    net = portfolio.net_exposure()
    planned = portfolio.planned_risk()
    violations = portfolio.violations()

    # Map symbol -> theme
    sym_to_theme: dict[str, str] = {}
    for theme, syms in portfolio.clusters.items():
        for s in syms:
            sym_to_theme[s] = theme

    # Parametric portfolio 1-day variance with cluster correlation matrix
    n = len(portfolio.positions)
    port_var_dollars_sq = 0.0
    total_stressed_haircut = 0.0
    max_exit_days = 0.0

    for i, pi in enumerate(portfolio.positions):
        sign_i = 1.0 if pi.thesis.side is Side.LONG else -1.0
        vol_i = pi.notional * daily_vol_pct * sign_i
        liq_preview = pi.liquidity.paper_vs_realizable(max(pi.shares, 1), stressed=True)
        total_stressed_haircut += max(0.0, liq_preview["haircut"])
        max_exit_days = max(max_exit_days, liq_preview["stressed_days_to_exit"])

        for j, pj in enumerate(portfolio.positions):
            sign_j = 1.0 if pj.thesis.side is Side.LONG else -1.0
            vol_j = pj.notional * daily_vol_pct * sign_j
            if i == j:
                rho = 1.0
            elif (
                sym_to_theme.get(pi.thesis.symbol)
                and sym_to_theme.get(pi.thesis.symbol) == sym_to_theme.get(pj.thesis.symbol)
            ):
                rho = intra_cluster_corr
            else:
                rho = inter_cluster_corr
            port_var_dollars_sq += vol_i * vol_j * rho

    port_daily_std = sqrt(max(0.0, port_var_dollars_sq))
    var_95 = 1.645 * port_daily_std
    var_99 = 2.326 * port_daily_std
    cvar_99 = 2.665 * port_daily_std  # Normal Expected Shortfall at 99%

    # Cluster breakdown
    cluster_breakdown = []
    cap_dollars = eq * portfolio.budget.max_correlated_cluster
    for theme, syms in portfolio.clusters.items():
        cr = portfolio.cluster_risk(theme)
        notional_c = sum(p.notional for p in portfolio.positions if p.thesis.symbol in syms)
        cluster_breakdown.append({
            "theme": theme,
            "symbols": syms,
            "planned_risk": round(cr, 2),
            "planned_risk_pct": round(cr / eq, 4) if eq else 0.0,
            "notional": round(notional_c, 2),
            "cap_dollars": round(cap_dollars, 2),
            "breached": cr > cap_dollars + 1e-6,
        })

    # Diversification score (0-100)
    undiversified_std = sum(p.notional * daily_vol_pct for p in portfolio.positions)
    if undiversified_std > 0 and n > 1:
        div_ratio = 1.0 - (port_daily_std / undiversified_std)
        diversification_score = min(100, max(10, int(round(div_ratio * 220))))
    elif n == 1:
        diversification_score = 20
    else:
        diversification_score = 100

    return {
        "account_equity": round(eq, 2),
        "position_count": n,
        "gross_exposure": round(gross, 2),
        "gross_exposure_pct": round(gross / eq, 4) if eq else 0.0,
        "net_exposure": round(net, 2),
        "net_exposure_pct": round(net / eq, 4) if eq else 0.0,
        "aggregate_planned_risk": round(planned, 2),
        "aggregate_planned_risk_pct": round(planned / eq, 4) if eq else 0.0,
        "var_95_1d": round(var_95, 2),
        "var_99_1d": round(var_99, 2),
        "cvar_99_1d": round(cvar_99, 2),
        "stressed_liquidation_haircut": round(total_stressed_haircut, 2),
        "max_stressed_days_to_exit": round(max_exit_days, 2),
        "diversification_score": diversification_score,
        "cluster_breakdown": cluster_breakdown,
        "violations": violations,
        "compliant": len(violations) == 0,
    }
