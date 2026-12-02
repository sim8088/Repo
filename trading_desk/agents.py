"""The desk's agents. Each one is a prompt plus a rule-based fallback used by the mock provider.

Pipeline (each step sees everything before it):
  1. Analyst            - reads the market snapshot, writes the research note and a directional bias.
  2. Backtest replay    - (code, not an LLM) replays the desk's setup over recent candles.
  3. Bull & Bear        - argue for and against the trade, using the note and the replay.
  4. Risk officer       - stress-tests the idea, can cap risk or veto.
  5. Portfolio manager  - turns the debate into a concrete plan: side, entry, stop, targets.
  6. Judge              - the final call: GO, GO_SMALLER or DONT_GO.
"""

from __future__ import annotations

import json

from .backtest import levels
from .llm import Provider

DESK_RULES = (
    "You work on a disciplined trading desk. Use only the data provided; never invent prices, news or numbers. "
    "Prices are in the instrument's quote currency. Be concise and specific."
)


def _ctx(**parts) -> str:
    return "\n\n".join(f"## {k}\n{json.dumps(v, indent=2, default=str)}" for k, v in parts.items())


# ---------------------------------------------------------------- 1. analyst
def analyst(llm: Provider, ticker: str, snap: dict) -> dict:
    system = (
        f"{DESK_RULES}\nYou are the desk's research analyst. Write a short research note on {ticker}: "
        "trend, momentum, volatility regime, and the key levels that matter."
    )
    prompt = _ctx(market_snapshot=snap) + (
        '\n\nReturn JSON: {"bias": "long"|"short"|"neutral", "summary": str (<=80 words), '
        '"support": number, "resistance": number, "observations": [str, ...] (3-5 items)}'
    )

    def mock() -> dict:
        bias = {"up": "long", "down": "short"}.get(snap["trend"], "neutral")
        if bias == "neutral" and abs(snap["change_7d_pct"]) > 3:
            bias = "long" if snap["change_7d_pct"] > 0 else "short"
        vol_note = "elevated" if snap["daily_vol_pct"] > snap["one_year_median_vol_pct"] else "subdued"
        return {
            "bias": bias,
            "summary": (
                f"{ticker} closed at {snap['close']} with a {snap['trend']} EMA stack, RSI {snap['rsi14']}, "
                f"and {vol_note} volatility ({snap['daily_vol_pct']}% daily vs {snap['one_year_median_vol_pct']}% median)."
            ),
            "support": snap["low_20d"],
            "resistance": snap["high_20d"],
            "observations": [
                f"7-day change {snap['change_7d_pct']}%, 30-day {snap['change_30d_pct']}%",
                f"Price vs EMA50: {'above' if snap['close'] > snap['ema50'] else 'below'}",
                f"RSI {snap['rsi14']}: " + ("overbought" if snap["rsi14"] > 70 else "oversold" if snap["rsi14"] < 30 else "neutral"),
            ],
        }

    return llm.ask_json(system, prompt, mock)


# ---------------------------------------------------------------- 3. bull / bear
def _debater(llm: Provider, stance: str, ticker: str, snap: dict, note: dict, replay: dict) -> dict:
    side = "LONG (bull)" if stance == "bull" else "SHORT / stay-out (bear)"
    system = (
        f"{DESK_RULES}\nYou are the {stance} on the desk. Make the strongest honest case for the {side} view on "
        f"{ticker}. Acknowledge the single best counter-argument."
    )
    slim_replay = {k: v for k, v in replay.items() if k != "trades"} | {"recent_trades": replay["trades"][-5:]}
    prompt = _ctx(market_snapshot=snap, analyst_note=note, backtest_replay=slim_replay) + (
        '\n\nReturn JSON: {"thesis": str (<=50 words), "points": [str, ...] (3 items), '
        '"best_counter": str, "conviction": integer 0-10}'
    )

    def mock() -> dict:
        favours = (note["bias"] == "long") == (stance == "bull")
        conv = 5 + (2 if favours else -2) + (1 if replay["avg_r"] > 0 else -1)
        if stance == "bull":
            pts = [f"Trend is {snap['trend']}", f"Backtest avg {replay['avg_r']}R over {replay['trades_tested']} trades",
                   f"Support near {note['support']}"]
            counter = f"Resistance at {note['resistance']} could cap upside"
        else:
            pts = [f"RSI {snap['rsi14']} and {snap['change_7d_pct']}% weekly move",
                   f"Backtest win rate only {replay['win_rate_pct']}%", f"Resistance at {note['resistance']}"]
            counter = f"Support at {note['support']} has held so far"
        return {"thesis": f"The {stance} case for {ticker}.", "points": pts, "best_counter": counter,
                "conviction": max(0, min(10, conv))}

    return llm.ask_json(system, prompt, mock)


def bull(llm, ticker, snap, note, replay):
    return _debater(llm, "bull", ticker, snap, note, replay)


def bear(llm, ticker, snap, note, replay):
    return _debater(llm, "bear", ticker, snap, note, replay)


# ---------------------------------------------------------------- 4. risk officer
def risk_officer(llm: Provider, ticker: str, snap: dict, note: dict, replay: dict, bull_v: dict, bear_v: dict,
                 risk_pct: float) -> dict:
    system = (
        f"{DESK_RULES}\nYou are the risk officer. Your job is to protect capital. The desk risks at most "
        f"{risk_pct}% of the account per trade. Flag volatility, poor backtest results, and weak arguments. "
        "You may veto."
    )
    slim_replay = {k: v for k, v in replay.items() if k != "trades"}
    prompt = _ctx(market_snapshot=snap, analyst_note=note, backtest_replay=slim_replay, bull=bull_v, bear=bear_v) + (
        '\n\nReturn JSON: {"risk_rating": "low"|"medium"|"high", "max_risk_pct": number (<= '
        f'{risk_pct}), "concerns": [str, ...], "veto": boolean, "stop_atr_multiple": number (1.0-3.0)}}'
    )

    def mock() -> dict:
        hot = snap["daily_vol_pct"] > 1.5 * snap["one_year_median_vol_pct"]
        weak = replay["trades_tested"] >= 3 and replay["avg_r"] < -0.3
        rating = "high" if hot and weak else "medium" if hot or weak else "low"
        concerns = []
        if hot:
            concerns.append("Volatility well above its 1-year median")
        if weak:
            concerns.append(f"Setup has lost money in replay ({replay['avg_r']}R avg)")
        if replay["trades_tested"] < 3:
            concerns.append("Too few replay trades to trust the edge")
        return {"risk_rating": rating, "max_risk_pct": risk_pct / 2 if rating != "low" else risk_pct,
                "concerns": concerns or ["No major concerns"], "veto": rating == "high", "stop_atr_multiple": 1.5}

    return llm.ask_json(system, prompt, mock)


# ---------------------------------------------------------------- 5. portfolio manager
def portfolio_manager(llm: Provider, ticker: str, snap: dict, note: dict, bull_v: dict, bear_v: dict,
                      risk_v: dict) -> dict:
    system = (
        f"{DESK_RULES}\nYou are the portfolio manager. Turn the debate into one concrete trade plan for {ticker}. "
        "Stops must be beyond a meaningful level and at least 1 ATR from entry. T1 should be about 1.5R, T2 about 3R."
    )
    prompt = _ctx(market_snapshot=snap, analyst_note=note, bull=bull_v, bear=bear_v, risk_officer=risk_v) + (
        '\n\nReturn JSON: {"side": "long"|"short"|"flat", "entry": number, "stop": number, "t1": number, '
        '"t2": number, "rationale": str (<=60 words)}'
    )

    def mock() -> dict:
        if bull_v["conviction"] == bear_v["conviction"]:
            side = "flat"
        else:
            side = "long" if bull_v["conviction"] > bear_v["conviction"] else "short"
        entry = snap["close"]
        stop, t1, t2 = levels(side if side != "flat" else "long", entry, snap["atr14"],
                              float(risk_v.get("stop_atr_multiple", 1.5)))
        return {"side": side, "entry": entry, "stop": round(stop, 4), "t1": round(t1, 4), "t2": round(t2, 4),
                "rationale": f"Bull {bull_v['conviction']}/10 vs bear {bear_v['conviction']}/10; ATR-based stop."}

    return llm.ask_json(system, prompt, mock)


# ---------------------------------------------------------------- 6. judge
DECISIONS = ("GO", "GO_SMALLER", "DONT_GO")


def judge(llm: Provider, ticker: str, everything: dict) -> dict:
    system = (
        f"{DESK_RULES}\nYou are the judge. Weigh the analyst, the backtest replay, the bull and bear, the risk "
        "officer and the portfolio manager's plan, then make the final call. GO = take the plan at full size; "
        "GO_SMALLER = take it at half size; DONT_GO = no trade. If the risk officer vetoed, or the plan is flat, "
        "you must return DONT_GO."
    )
    prompt = _ctx(**everything) + (
        '\n\nReturn JSON: {"decision": "GO"|"GO_SMALLER"|"DONT_GO", "confidence": integer 0-100, '
        '"reasoning": str (<=80 words)}'
    )

    def mock() -> dict:
        risk, plan = everything["risk_officer"], everything["portfolio_manager"]
        edge = everything["bull"]["conviction"] - everything["bear"]["conviction"]
        edge = edge if plan["side"] == "long" else -edge
        if risk["veto"] or plan["side"] == "flat" or edge <= 0:
            d = "DONT_GO"
        elif risk["risk_rating"] == "low" and edge >= 3:
            d = "GO"
        else:
            d = "GO_SMALLER"
        return {"decision": d, "confidence": min(95, 50 + 8 * abs(edge)),
                "reasoning": f"Edge {edge} conviction points, risk rated {risk['risk_rating']}, veto={risk['veto']}."}

    out = llm.ask_json(system, prompt, mock)
    out["decision"] = str(out.get("decision", "DONT_GO")).upper().replace(" ", "_").replace("'", "")
    if out["decision"] not in DECISIONS:
        out["decision"] = "DONT_GO"
    return out
