"""Backtest replay: replay the desk's mechanical setup over past daily candles.

The setup is deliberately simple and transparent so the agents can reason about it:
  * Long when EMA20 crosses above EMA50, short when it crosses below.
  * Entry at the next day's open, stop 1.5 ATR away, T1 at 1.5R (half off), T2 at 3R.
  * Stop moves to breakeven after T1. Time stop after `max_hold` days.
Results are in R multiples, so they don't depend on account size.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

import pandas as pd

from .indicators import enrich


@dataclass
class Trade:
    side: str
    entry_date: str
    entry: float
    stop: float
    t1: float
    t2: float
    exit_date: str
    exit: float
    r: float
    outcome: str  # "win" | "loss" | "scratch"


def levels(side: str, entry: float, atr: float, stop_atr: float = 1.5) -> tuple[float, float, float]:
    risk = stop_atr * atr
    if side == "long":
        return entry - risk, entry + 1.5 * risk, entry + 3 * risk
    return entry + risk, entry - 1.5 * risk, entry - 3 * risk


def replay(df: pd.DataFrame, lookback: int = 180, max_hold: int = 20) -> dict:
    e = enrich(df)
    start = max(60, len(e) - lookback)
    trades: list[Trade] = []
    i = start
    while i < len(e) - 1:
        prev, cur = e.iloc[i - 1], e.iloc[i]
        side = None
        if prev["EMA20"] <= prev["EMA50"] and cur["EMA20"] > cur["EMA50"]:
            side = "long"
        elif prev["EMA20"] >= prev["EMA50"] and cur["EMA20"] < cur["EMA50"]:
            side = "short"
        if side is None:
            i += 1
            continue

        j = i + 1
        entry = float(e["Open"].iloc[j])
        stop, t1, t2 = levels(side, entry, float(cur["ATR14"]))
        initial_stop = stop
        risk = abs(entry - stop)
        sign = 1 if side == "long" else -1
        half_taken = False
        realised = 0.0
        exit_px, exit_idx = None, None
        for k in range(j, min(j + max_hold, len(e))):
            hi, lo = float(e["High"].iloc[k]), float(e["Low"].iloc[k])
            hit_stop = lo <= stop if side == "long" else hi >= stop
            hit_t1 = hi >= t1 if side == "long" else lo <= t1
            hit_t2 = hi >= t2 if side == "long" else lo <= t2
            if hit_stop:  # conservative: assume stop is hit first on ambiguous bars
                exit_px, exit_idx = stop, k
                break
            if hit_t1 and not half_taken:
                half_taken = True
                realised += 0.5 * 1.5
                stop = entry  # breakeven
            if hit_t2:
                exit_px, exit_idx = t2, k
                break
        if exit_px is None:
            exit_idx = min(j + max_hold, len(e)) - 1
            exit_px = float(e["Close"].iloc[exit_idx])

        remaining = 0.5 if half_taken else 1.0
        r = realised + remaining * sign * (exit_px - entry) / risk
        outcome = "win" if r > 0.1 else ("loss" if r < -0.1 else "scratch")
        trades.append(
            Trade(side, str(e.index[j].date()), round(entry, 4), round(initial_stop, 4),
                  round(t1, 4), round(t2, 4), str(e.index[exit_idx].date()), round(exit_px, 4), round(r, 2), outcome)
        )
        i = exit_idx + 1

    wins = sum(t.outcome == "win" for t in trades)
    losses = sum(t.outcome == "loss" for t in trades)
    total_r = round(sum(t.r for t in trades), 2)
    return {
        "trades_tested": len(trades),
        "wins": wins,
        "losses": losses,
        "win_rate_pct": round(100 * wins / len(trades), 1) if trades else 0.0,
        "total_r": total_r,
        "avg_r": round(total_r / len(trades), 2) if trades else 0.0,
        "trades": [asdict(t) for t in trades],
    }
