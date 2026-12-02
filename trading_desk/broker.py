"""Alpaca brokerage connection (paper by default, live only when explicitly unlocked).

Keys: APCA_API_KEY_ID and APCA_API_SECRET_KEY. Paper and live accounts have different keys.
Live trading additionally requires mode="live" in the config AND the environment variable
TRADING_DESK_LIVE=I_ACCEPT_THE_RISK. Without both, every request goes to the paper endpoint.
"""

from __future__ import annotations

import os
import re
import time

import requests

PAPER_URL = "https://paper-api.alpaca.markets"
LIVE_URL = "https://api.alpaca.markets"
LIVE_UNLOCK = "I_ACCEPT_THE_RISK"


def alpaca_symbol(ticker: str) -> str:
    """Yahoo BTC-USD -> Alpaca order symbol BTC/USD. Stocks are unchanged."""
    t = ticker.upper()
    return t.replace("-", "/") if t.endswith("-USD") else t


def position_symbol(symbol: str) -> str:
    """Alpaca reports crypto positions as BTCUSD; normalise everything to that form."""
    return symbol.upper().replace("/", "").replace("-", "")


def is_crypto(ticker: str) -> bool:
    return "/" in alpaca_symbol(ticker)


# client_order_id carries the plan, so the bot needs no database:  desk-L-s44775.97-t35020.11-1733100000
_COID = re.compile(r"^desk-([LS])-s([\d.]+)-t([\d.]+)-\d+$")


def make_client_order_id(side: str, stop: float, target: float) -> str:
    return f"desk-{'L' if side == 'long' else 'S'}-s{stop:.2f}-t{target:.2f}-{int(time.time())}"


def parse_client_order_id(coid: str | None) -> dict | None:
    m = _COID.match(coid or "")
    if not m:
        return None
    return {"side": "long" if m.group(1) == "L" else "short", "stop": float(m.group(2)), "target": float(m.group(3))}


def build_order(ticker: str, plan: dict, sizing: dict, client_order_id: str | None = None) -> dict:
    symbol = alpaca_symbol(ticker)
    crypto = "/" in symbol
    side = "buy" if plan["side"] == "long" else "sell"
    if crypto and side == "sell":
        raise ValueError("Alpaca does not support shorting crypto")
    order = {
        "symbol": symbol,
        "qty": str(sizing["qty"]),
        "side": side,
        "type": "limit",
        "limit_price": str(round(float(plan["entry"]), 2)),
        "time_in_force": "gtc" if crypto else "day",
        "client_order_id": client_order_id or make_client_order_id(plan["side"], float(plan["stop"]), float(plan["t2"])),
    }
    if not crypto:
        # Stocks: the broker holds the stop and target for us (bracket order).
        order["order_class"] = "bracket"
        order["take_profit"] = {"limit_price": str(round(float(plan["t2"]), 2))}
        order["stop_loss"] = {"stop_price": str(round(float(plan["stop"]), 2))}
    # Crypto: entry only. The autotrader places the protective stop once the entry fills.
    return order


class AlpacaBroker:
    def __init__(self, live: bool = False, session: requests.Session | None = None):
        key, secret = os.getenv("APCA_API_KEY_ID"), os.getenv("APCA_API_SECRET_KEY")
        if not key or not secret:
            raise RuntimeError("set APCA_API_KEY_ID and APCA_API_SECRET_KEY")
        if live and os.getenv("TRADING_DESK_LIVE") != LIVE_UNLOCK:
            raise RuntimeError(f"live trading is locked: set TRADING_DESK_LIVE={LIVE_UNLOCK} to unlock it")
        self.live = live
        self.base = LIVE_URL if live else PAPER_URL
        self.s = session or requests.Session()
        self.s.headers.update({"APCA-API-KEY-ID": key, "APCA-API-SECRET-KEY": secret})

    def _req(self, method: str, path: str, **kw):
        r = self.s.request(method, f"{self.base}{path}", timeout=20, **kw)
        if r.status_code >= 400:
            raise RuntimeError(f"Alpaca {method} {path} failed ({r.status_code}): {r.text}")
        return r.json() if r.content else None

    def account(self) -> dict:
        return self._req("GET", "/v2/account")

    def clock(self) -> dict:
        return self._req("GET", "/v2/clock")

    def positions(self) -> list[dict]:
        return self._req("GET", "/v2/positions")

    def open_orders(self) -> list[dict]:
        return self._req("GET", "/v2/orders", params={"status": "open", "limit": 500, "nested": "true"})

    def closed_orders(self, symbol: str) -> list[dict]:
        return self._req("GET", "/v2/orders", params={"status": "closed", "limit": 50, "symbols": symbol,
                                                     "direction": "desc"})

    def submit(self, order: dict) -> dict:
        return self._req("POST", "/v2/orders", json=order)

    def cancel(self, order_id: str) -> None:
        self._req("DELETE", f"/v2/orders/{order_id}")

    def close_position(self, symbol: str) -> dict:
        return self._req("DELETE", f"/v2/positions/{symbol}")

    def close_all(self) -> list:
        return self._req("DELETE", "/v2/positions", params={"cancel_orders": "true"})


def send(order: dict) -> dict:
    """One-off paper order (used by `trading-desk TICKER --paper --send`)."""
    return AlpacaBroker(live=False).submit(order)
