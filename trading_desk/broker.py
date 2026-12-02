"""Send the plan to an Alpaca *paper* trading account as a bracket order.

Needs APCA_API_KEY_ID and APCA_API_SECRET_KEY from a paper account (https://app.alpaca.markets/paper/dashboard).
Only the paper endpoint is ever used; this module cannot place live trades.
"""

from __future__ import annotations

import os

import requests

PAPER_URL = "https://paper-api.alpaca.markets"


def alpaca_symbol(ticker: str) -> str:
    # Yahoo uses BTC-USD, Alpaca uses BTC/USD for crypto.
    if ticker.upper().endswith("-USD"):
        return ticker.upper().replace("-", "/")
    return ticker.upper()


def build_order(ticker: str, plan: dict, sizing: dict) -> dict:
    symbol = alpaca_symbol(ticker)
    crypto = "/" in symbol
    side = "buy" if plan["side"] == "long" else "sell"
    order = {
        "symbol": symbol,
        "qty": str(sizing["qty"]),
        "side": side,
        "type": "limit",
        "limit_price": str(round(float(plan["entry"]), 2)),
        "time_in_force": "gtc" if crypto else "day",
    }
    if crypto:
        # Alpaca crypto does not support bracket orders or shorting; send the entry only.
        if side == "sell":
            raise ValueError("Alpaca does not support shorting crypto; skipping paper order")
    else:
        order["order_class"] = "bracket"
        order["take_profit"] = {"limit_price": str(round(float(plan["t2"]), 2))}
        order["stop_loss"] = {"stop_price": str(round(float(plan["stop"]), 2))}
    return order


def send(order: dict) -> dict:
    key, secret = os.getenv("APCA_API_KEY_ID"), os.getenv("APCA_API_SECRET_KEY")
    if not key or not secret:
        raise RuntimeError("set APCA_API_KEY_ID and APCA_API_SECRET_KEY (paper account keys)")
    r = requests.post(
        f"{PAPER_URL}/v2/orders",
        json=order,
        headers={"APCA-API-KEY-ID": key, "APCA-API-SECRET-KEY": secret},
        timeout=20,
    )
    if r.status_code >= 400:
        raise RuntimeError(f"Alpaca rejected the order ({r.status_code}): {r.text}")
    return r.json()
