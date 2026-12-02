"""Market data: Yahoo Finance, a local CSV, or a synthetic series for offline demos."""

from __future__ import annotations

import numpy as np
import pandas as pd

COLUMNS = ["Open", "High", "Low", "Close", "Volume"]


def _normalise(df: pd.DataFrame) -> pd.DataFrame:
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)
    df = df.rename(columns={c: c.capitalize() for c in df.columns})
    missing = [c for c in COLUMNS if c not in df.columns]
    if missing:
        raise ValueError(f"price data is missing columns: {missing}")
    df = df[COLUMNS].dropna()
    df.index = pd.to_datetime(df.index)
    return df.sort_index()


def from_yahoo(ticker: str, days: int = 400) -> pd.DataFrame:
    import yfinance as yf

    df = yf.download(ticker, period=f"{days}d", interval="1d", progress=False, auto_adjust=False)
    if df is None or df.empty:
        raise RuntimeError(
            f"no data returned for {ticker!r} from Yahoo Finance "
            "(check the ticker or your network, or use --csv / --synthetic)"
        )
    return _normalise(df)


def from_csv(path: str) -> pd.DataFrame:
    df = pd.read_csv(path)
    date_col = next((c for c in df.columns if c.lower() in ("date", "datetime", "time", "timestamp")), None)
    if date_col is None:
        raise ValueError("CSV needs a Date column")
    df = df.set_index(date_col)
    return _normalise(df)


def synthetic(days: int = 400, start: float = 90_000.0, seed: int = 7) -> pd.DataFrame:
    """Geometric random walk with regime-switching drift, for offline runs and tests."""
    rng = np.random.default_rng(seed)
    drift = np.repeat(rng.choice([-0.003, 0.0, 0.003], size=days // 40 + 1), 40)[:days]
    rets = drift + rng.normal(0, 0.025, days)
    close = start * np.exp(np.cumsum(rets))
    open_ = np.concatenate([[start], close[:-1]])
    spread = np.abs(rng.normal(0, 0.012, days)) * close
    high = np.maximum(open_, close) + spread
    low = np.minimum(open_, close) - spread
    vol = rng.integers(20_000, 60_000, days).astype(float)
    idx = pd.date_range(end=pd.Timestamp.today().normalize(), periods=days, freq="D")
    return pd.DataFrame({"Open": open_, "High": high, "Low": low, "Close": close, "Volume": vol}, index=idx)


def load(ticker: str, csv: str | None = None, use_synthetic: bool = False, days: int = 400, seed: int = 7) -> pd.DataFrame:
    if csv:
        return from_csv(csv)
    if use_synthetic:
        return synthetic(days, seed=seed)
    return from_yahoo(ticker, days)
