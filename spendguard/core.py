"""Budget moves for small advertisers that are sure enough to make and small
enough not to reset ad learning.

The hard part of "move the money to what works" for a small business is that
the numbers are tiny. Three leads against one is noise, and every big budget
edit sends a Meta ad set back into its learning phase, where it costs more
until it collects about 50 results in a week. So each move here has to pass
three tests: the evidence says this ad set really is better or worse than
the account, the ad set is not still learning or freshly edited, and the
change stays under the size that counts as a significant edit.

Model: each ad set's conversions per dollar get a Gamma prior centred on the
account's own rate, updated with recency-weighted spend and conversions
(Gamma-Poisson). Posterior draws give a CPA range and the chance an ad set
beats the account.
"""

from __future__ import annotations

import csv
import datetime as dt
import random
from dataclasses import asdict, dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

RAISE, CUT, HOLD, PAUSE, LEARNING, RECENT = (
    "raise", "cut", "hold", "pause", "hold: learning", "hold: just edited")
TOP_UP, TRIM = "top up", "trim"


@dataclass
class Config:
    total_budget: Optional[float] = None   # daily; None keeps today's total
    max_step: float = 0.2                  # largest change per edit
    min_budget: float = 5.0
    learning_events: int = 50
    learning_days: int = 7
    min_days_between_edits: int = 3
    lookback_days: int = 14
    half_life_days: float = 7.0
    prior_conversions: float = 2.0
    confidence: float = 0.8                # P(better) needed to raise
    kill_multiple: float = 3.0             # spend this many CPAs with no result -> pause
    target_cpa: Optional[float] = None
    draws: int = 4000
    seed: int = 7


@dataclass
class AdSet:
    id: str
    channel: str
    budget: float
    spend: float = 0.0
    conversions: float = 0.0
    w_spend: float = 0.0
    w_conv: float = 0.0
    last_edit: Optional[dt.date] = None
    spend_since_edit: float = 0.0
    conv_since_edit: float = 0.0
    recent: Tuple[float, float] = (0.0, 0.0)   # last 7 days spend, conv
    earlier: Tuple[float, float] = (0.0, 0.0)  # the days before


@dataclass
class Move:
    ad_set: str
    channel: str
    budget: float
    proposed: float
    action: str
    p_better: float
    cpa: Optional[float]
    cpa_low: Optional[float]
    cpa_high: Optional[float]
    why: List[str] = field(default_factory=list)
    creative_tired: bool = False

    @property
    def change_pct(self) -> float:
        return 0.0 if not self.budget else round(100 * (self.proposed - self.budget) / self.budget, 1)


def _date(s: str) -> dt.date:
    return dt.date.fromisoformat(s.strip()[:10])


def load(rows: Sequence[dict], edits: Sequence[dict], today: dt.date,
         cfg: Config) -> List[AdSet]:
    """rows: date, channel, ad_set, spend, conversions, budget (latest row wins)."""
    last_edit: Dict[str, dt.date] = {}
    for e in edits:
        d = _date(e["date"])
        if d <= today and (e["ad_set"] not in last_edit or d > last_edit[e["ad_set"]]):
            last_edit[e["ad_set"]] = d
    sets: Dict[str, AdSet] = {}
    latest: Dict[str, dt.date] = {}
    for r in rows:
        d = _date(r["date"])
        age = (today - d).days
        if age < 0 or age > cfg.lookback_days:
            continue
        a = sets.setdefault(r["ad_set"], AdSet(r["ad_set"], r.get("channel", ""), 0.0,
                                               last_edit=last_edit.get(r["ad_set"])))
        spend, conv = float(r["spend"] or 0), float(r["conversions"] or 0)
        w = 0.5 ** (age / cfg.half_life_days)
        a.spend += spend
        a.conversions += conv
        a.w_spend += w * spend
        a.w_conv += w * conv
        if a.last_edit is None or d >= a.last_edit:
            a.spend_since_edit += spend
            a.conv_since_edit += conv
        if age < 7:
            a.recent = (a.recent[0] + spend, a.recent[1] + conv)
        else:
            a.earlier = (a.earlier[0] + spend, a.earlier[1] + conv)
        if r.get("budget") not in (None, "") and (r["ad_set"] not in latest or d >= latest[r["ad_set"]]):
            latest[r["ad_set"]] = d
            a.budget = float(r["budget"])
    return sorted(sets.values(), key=lambda a: a.id)


def _draws(alpha: float, beta: float, n: int, rng: random.Random) -> List[float]:
    return [rng.gammavariate(alpha, 1.0 / beta) for _ in range(n)]


def _pct(p: float) -> str:
    return "under 1%" if p < 0.005 else ("over 99%" if p > 0.995 else f"{p:.0%}")


def _q(xs: List[float], q: float) -> float:
    s = sorted(xs)
    return s[min(len(s) - 1, max(0, int(q * (len(s) - 1))))]


def plan(sets: Sequence[AdSet], today: dt.date, cfg: Config) -> List[Move]:
    rng = random.Random(cfg.seed)
    total_spend = sum(a.w_spend for a in sets)
    total_conv = sum(a.w_conv for a in sets)
    if total_spend <= 0:
        return [Move(a.id, a.channel, a.budget, a.budget, HOLD, 0.5, None, None, None,
                     ["No spend in the window."]) for a in sets]
    pooled = max(total_conv, 0.5) / total_spend
    target_cpa = cfg.target_cpa or 1.0 / pooled
    a0 = cfg.prior_conversions
    b0 = a0 / pooled
    moves: List[Move] = []
    for a in sets:
        rates = _draws(a0 + a.w_conv, b0 + a.w_spend, cfg.draws, rng)
        p_better = sum(r > pooled for r in rates) / len(rates)
        cpas = [1.0 / r for r in rates]
        m = Move(a.id, a.channel, a.budget, a.budget, HOLD, round(p_better, 3),
                 round(_q(cpas, 0.5), 2), round(_q(cpas, 0.1), 2), round(_q(cpas, 0.9), 2))
        days_since = (today - a.last_edit).days if a.last_edit else None
        result_word = f"{a.conversions:g} results for ${a.spend:,.0f}"
        if a.conv_since_edit == 0 and a.spend_since_edit >= cfg.kill_multiple * target_cpa:
            m.action, m.proposed = PAUSE, 0.0
            m.why.append(f"${a.spend_since_edit:,.0f} spent since the last change with no "
                         f"results, over {cfg.kill_multiple:g}x the ${target_cpa:,.0f} target cost.")
        elif days_since is not None and days_since < cfg.learning_days and \
                a.conv_since_edit < cfg.learning_events:
            m.action = LEARNING
            m.why.append(f"Changed {days_since} days ago with {a.conv_since_edit:g} results "
                         f"since; an edit now would restart learning.")
        elif days_since is not None and days_since < cfg.min_days_between_edits:
            m.action = RECENT
            m.why.append(f"Changed {days_since} days ago.")
        elif p_better >= cfg.confidence:
            m.action = RAISE
            m.why.append(f"{result_word}. {_pct(p_better).capitalize()} chance it beats the "
                         f"account's ${1 / pooled:,.2f} per result.")
        elif p_better <= 1 - cfg.confidence:
            m.action = CUT
            m.why.append(f"{result_word}. {_pct(p_better).capitalize()} chance it beats the "
                         f"account's ${1 / pooled:,.2f} per result.")
        else:
            m.why.append(f"{result_word}. Not clearly better or worse yet ({_pct(p_better)}).")
        rs, rc = a.recent
        es, ec = a.earlier
        if rs > 0 and es > 0 and ec >= 5:
            now_rate, then_rate = (rc + 1) / rs, (ec + 1) / es
            p_drop = sum(x < y for x, y in zip(_draws(1 + rc, rs, 1000, rng),
                                                _draws(1 + ec, es, 1000, rng))) / 1000
            if p_drop > 0.9 and now_rate < 0.75 * then_rate:
                m.creative_tired = True
                m.why.append("Results per dollar fell this week; time for new creative.")
        moves.append(m)
    _rebalance(moves, cfg)
    return moves


def _rebalance(moves: List[Move], cfg: Config) -> None:
    """Spend the same total: raises and cuts move by up to max_step, the rest holds.
    If the total changes (the owner set a new budget), every movable ad set
    shares it, still within max_step."""
    current = sum(m.budget for m in moves)
    total = cfg.total_budget if cfg.total_budget is not None else current
    fixed = sum(m.proposed for m in moves if m.action not in (RAISE, CUT, HOLD))
    movable = [m for m in moves if m.action in (RAISE, CUT, HOLD)]
    if not movable:
        return
    lo = {m.ad_set: max(cfg.min_budget, m.budget * (1 - cfg.max_step)) for m in movable}
    hi = {m.ad_set: max(cfg.min_budget, m.budget * (1 + cfg.max_step)) for m in movable}
    for m in movable:
        if m.action == RAISE:
            m.proposed = hi[m.ad_set]
        elif m.action == CUT:
            m.proposed = lo[m.ad_set]
    room = total - fixed

    def weight(m: Move, up: bool) -> float:
        return m.budget * (m.p_better if up else 1 - m.p_better) + 1e-9

    # Close the gap: first with holds, then by trimming raises or easing cuts.
    # Money only flows up to ad sets whose creative isn't tired.
    for group in ([m for m in movable if m.action == HOLD],
                  [m for m in movable if m.action == RAISE],
                  [m for m in movable if m.action == CUT]):
        for _ in range(30):
            gap = room - sum(m.proposed for m in movable)
            up = gap > 0
            free = [m for m in group
                    if (up and not m.creative_tired and m.proposed < hi[m.ad_set] - 1e-9)
                    or (not up and m.proposed > lo[m.ad_set] + 1e-9)]
            if abs(gap) < 0.005 or not free:
                break
            total_w = sum(weight(m, up) for m in free)
            for m in free:
                m.proposed = min(hi[m.ad_set], max(lo[m.ad_set],
                                                   m.proposed + gap * weight(m, up) / total_w))
    for m in movable:
        m.proposed = round(m.proposed, 2)
        if m.action == HOLD and abs(m.proposed - m.budget) >= 0.01:
            m.action = TOP_UP if m.proposed > m.budget else TRIM
            m.why.append("Moved to keep the daily total.")
        elif m.action == RAISE and m.proposed < m.budget - 0.01:
            m.action = TRIM
            m.why.append("Best performer, but the new daily total needs it smaller too.")
        elif m.action == RAISE and m.proposed < hi[m.ad_set] - 0.01:
            m.why.append("Raise kept smaller to stay within the daily total.")
        elif m.action == CUT and m.proposed > lo[m.ad_set] + 0.01:
            m.why.append("Cut kept smaller so the daily total is still spent.")


def summary(moves: Sequence[Move], total: Optional[float] = None) -> Dict[str, object]:
    now = round(sum(m.budget for m in moves), 2)
    after = round(sum(m.proposed for m in moves), 2)
    return {"budget_now": now, "budget_after": after,
            "unallocated": round(max(0.0, (now if total is None else total) - after), 2),
            "over_total": round(max(0.0, after - (now if total is None else total)), 2),
            "raises": sum(m.action in (RAISE, TOP_UP) for m in moves),
            "cuts": sum(m.action in (CUT, TRIM) for m in moves),
            "pauses": sum(m.action == PAUSE for m in moves),
            "held_for_learning": sum(m.action == LEARNING for m in moves),
            "creative_tired": [m.ad_set for m in moves if m.creative_tired]}


def render(moves: Sequence[Move], total: Optional[float] = None) -> str:
    s = summary(moves, total)
    lines = ["# Budget moves", "",
             f"- **Daily budget:** ${s['budget_now']:,.2f} now, ${s['budget_after']:,.2f} after",
             f"- **Moves:** {s['raises']} raise, {s['cuts']} cut, {s['pauses']} pause, "
             f"{s['held_for_learning']} held while learning"]
    if s["unallocated"]:
        lines.append(f"- **Left unspent:** ${s['unallocated']:,.2f} a day, because no ad set "
                     "can take more without a large edit or a tired ad")
    if s["over_total"]:
        lines.append(f"- **Still over the new total:** ${s['over_total']:,.2f} a day; "
                     "the rest comes off in the next step, so no ad set changes too much at once")
    if s["creative_tired"]:
        lines.append(f"- **New creative due:** {', '.join(s['creative_tired'])}")
    lines += ["", "| Ad set | Channel | Now | After | Change | Action | Cost per result (80% range) | Why |",
              "|---|---|---:|---:|---:|---|---|---|"]
    order = {PAUSE: 0, CUT: 1, TRIM: 2, RAISE: 3, TOP_UP: 4, HOLD: 5, LEARNING: 6, RECENT: 7}
    for m in sorted(moves, key=lambda m: (order[m.action], m.ad_set)):
        cpa = f"${m.cpa:,.2f} (${m.cpa_low:,.2f}-${m.cpa_high:,.2f})" if m.cpa else ""
        lines.append(f"| {m.ad_set} | {m.channel} | ${m.budget:,.2f} | ${m.proposed:,.2f} | "
                     f"{m.change_pct:+.1f}% | {m.action} | {cpa} | {' '.join(m.why)} |")
    return "\n".join(lines) + "\n"


def to_dicts(moves: Sequence[Move]) -> List[dict]:
    out = []
    for m in moves:
        d = asdict(m)
        d["change_pct"] = m.change_pct
        out.append(d)
    return out


def read_csv(path: str) -> List[dict]:
    with open(path, newline="", encoding="utf-8") as fh:
        return [dict(r) for r in csv.DictReader(fh)]
