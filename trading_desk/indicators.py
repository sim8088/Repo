"""Technical indicators and a compact market snapshot the agents read."""

from __future__ import annotations

import numpy as np
import pandas as pd


def ema(s: pd.Series, n: int) -> pd.Series:
    return s.ewm(span=n, adjust=False).mean()


def rsi(s: pd.Series, n: int = 14) -> pd.Series:
    d = s.diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    down = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    rs = up / down.replace(0, np.nan)
    return (100 - 100 / (1 + rs)).fillna(50)


def atr(df: pd.DataFrame, n: int = 14) -> pd.Series:
    prev = df["Close"].shift()
    tr = pd.concat(
        [df["High"] - df["Low"], (df["High"] - prev).abs(), (df["Low"] - prev).abs()], axis=1
    ).max(axis=1)
    return tr.ewm(alpha=1 / n, adjust=False).mean()


def enrich(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out["EMA20"] = ema(out["Close"], 20)
    out["EMA50"] = ema(out["Close"], 50)
    out["EMA200"] = ema(out["Close"], 200)
    out["RSI14"] = rsi(out["Close"])
    out["ATR14"] = atr(out)
    rets = np.log(out["Close"]).diff()
    out["Vol20"] = rets.rolling(20).std()
    out["Vol365"] = rets.rolling(min(365, len(out) - 1)).std()
    return out


def snapshot(df: pd.DataFrame) -> dict:
    """The numbers every agent sees. Kept small so prompts stay cheap."""
    e = enrich(df)
    last = e.iloc[-1]
    close = float(last["Close"])

    def chg(n: int) -> float:
        return round(100 * (close / float(e["Close"].iloc[-1 - n]) - 1), 2) if len(e) > n else 0.0

    trend = "up" if last["EMA20"] > last["EMA50"] > last["EMA200"] else (
        "down" if last["EMA20"] < last["EMA50"] < last["EMA200"] else "mixed"
    )
    recent = e.tail(20)
    return {
        "date": str(e.index[-1].date()),
        "close": round(close, 4),
        "change_1d_pct": chg(1),
        "change_7d_pct": chg(7),
        "change_30d_pct": chg(30),
        "ema20": round(float(last["EMA20"]), 4),
        "ema50": round(float(last["EMA50"]), 4),
        "ema200": round(float(last["EMA200"]), 4),
        "trend": trend,
        "rsi14": round(float(last["RSI14"]), 1),
        "atr14": round(float(last["ATR14"]), 4),
        "daily_vol_pct": round(100 * float(last["Vol20"]), 2),
        "one_year_median_vol_pct": round(100 * float(e["Vol20"].tail(365).median()), 2),
        "high_20d": round(float(recent["High"].max()), 4),
        "low_20d": round(float(recent["Low"].min()), 4),
        "last_10_closes": [round(float(x), 4) for x in e["Close"].tail(10)],
    }
