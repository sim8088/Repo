"""Autonomous mode: run the desk on a watchlist, place orders, and manage open positions.

Each cycle:
  1. Safety checks: config enabled, no halt switch, account not blocked, daily-loss limit not hit.
  2. Housekeeping: cancel stale unfilled entries, protect crypto positions with a stop, take crypto profits at T2.
     (Stock positions are protected by the broker itself: they are entered as bracket orders.)
  3. New trades: for each watchlist ticker that isn't already held or pending, run the full desk and, on
     GO / GO SMALLER, submit the order sized from the real account equity, within every limit in the config.
Every action is appended to journal.jsonl.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time
import tomllib
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

from . import broker as brk

HALT_ENV = "TRADING_DESK_HALT"


@dataclass
class Config:
    mode: str = "paper"                     # "paper" or "live"
    enabled: bool = True
    provider: str = "gemini"
    model: str | None = None
    watchlist: list[str] = field(default_factory=lambda: ["SPY", "QQQ", "AAPL", "MSFT", "NVDA", "BTC-USD", "ETH-USD"])
    risk_pct: float = 1.0                   # % of equity lost if a trade hits its stop
    max_open_positions: int = 3
    max_position_pct: float = 20.0          # max notional of one position, % of equity
    max_daily_loss_pct: float = 3.0         # stop opening trades after losing this much today
    flatten_on_daily_loss: bool = False     # also close everything when the daily loss limit is hit
    allow_short: bool = False
    stale_entry_hours: float = 24.0         # cancel unfilled crypto entry orders after this long
    journal_dir: str = "desk_journal"

    @classmethod
    def load(cls, path: str | None) -> "Config":
        if not path or not Path(path).exists():
            raise ValueError(f"config file not found: {path}")
        raw = tomllib.loads(Path(path).read_text())
        known = {k: v for k, v in raw.items() if k in cls.__dataclass_fields__}
        unknown = set(raw) - set(known)
        if unknown:
            raise ValueError(f"unknown config keys: {sorted(unknown)}")
        cfg = cls(**known)
        if os.getenv("TRADING_DESK_MODE"):  # lets a scheduler switch paper/live without editing the file
            cfg.mode = os.environ["TRADING_DESK_MODE"].strip().lower()
        if cfg.mode not in ("paper", "live"):
            raise ValueError("mode must be 'paper' or 'live'")
        if not 0 < cfg.risk_pct <= 2:
            raise ValueError("risk_pct must be between 0 and 2")
        if cfg.mode == "live" and cfg.provider == "mock":
            raise ValueError("refusing to trade real money with the mock provider")
        return cfg


class Journal:
    def __init__(self, directory: str, mode: str):
        self.path = Path(directory) / "journal.jsonl"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.mode = mode

    def log(self, event: str, **data) -> None:
        rec = {"ts": datetime.now(timezone.utc).isoformat(timespec="seconds"), "mode": self.mode, "event": event, **data}
        print(f"[{rec['ts']}] {self.mode.upper()} {event} " + " ".join(f"{k}={v}" for k, v in data.items()))
        with self.path.open("a") as f:
            f.write(json.dumps(rec, default=str) + "\n")


def default_analyse(cfg: Config) -> Callable[[str, float], dict]:
    from .cli import parse_args, run

    def analyse(ticker: str, equity: float) -> dict:
        argv = [ticker, "--provider", cfg.provider, "--account", str(equity), "--risk", str(cfg.risk_pct),
                "--out", str(Path(cfg.journal_dir) / "reports")]
        if cfg.model:
            argv += ["--model", cfg.model]
        return run(parse_args(argv))

    return analyse


def _age_hours(ts: str | None, now: datetime) -> float:
    if not ts:
        return 0.0
    t = datetime.fromisoformat(ts.replace("Z", "+00:00"))
    return (now - t).total_seconds() / 3600


def _desk_order(o: dict) -> bool:
    return str(o.get("client_order_id", "")).startswith("desk-")


def manage_crypto(b, pos: dict, open_orders: list[dict], j: Journal, dry: bool) -> None:
    sym = pos["symbol"]  # e.g. BTCUSD
    plan = None
    for o in b.closed_orders(sym):
        if o.get("status") == "filled" and (plan := brk.parse_client_order_id(o.get("client_order_id"))):
            break
    if not plan:
        j.log("skip_unmanaged_position", symbol=sym, reason="not opened by the desk")
        return
    price = float(pos["current_price"])
    mine = [o for o in open_orders if brk.position_symbol(o["symbol"]) == sym]
    if price >= plan["target"]:
        j.log("take_profit", symbol=sym, price=price, target=plan["target"])
        if not dry:
            for o in mine:
                b.cancel(o["id"])
            b.close_position(sym)
        return
    if price <= plan["stop"]:
        j.log("stop_breached_closing", symbol=sym, price=price, stop=plan["stop"])
        if not dry:
            for o in mine:
                b.cancel(o["id"])
            b.close_position(sym)
        return
    if not any(o["side"] == "sell" and o["type"] in ("stop_limit", "stop") for o in mine):
        order = {
            "symbol": mine[0]["symbol"] if mine else sym[:-3] + "/" + sym[-3:],
            "qty": str(pos["qty_available"] if "qty_available" in pos else pos["qty"]),
            "side": "sell", "type": "stop_limit", "time_in_force": "gtc",
            "stop_price": str(round(plan["stop"], 2)), "limit_price": str(round(plan["stop"] * 0.995, 2)),
            "client_order_id": f"deskstop-{sym}-{int(time.time())}",
        }
        j.log("place_protective_stop", symbol=sym, stop=plan["stop"], qty=order["qty"])
        if not dry:
            b.submit(order)


def run_cycle(cfg: Config, b, analyse: Callable[[str, float], dict], dry: bool = False,
              now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    j = Journal(cfg.journal_dir, cfg.mode)
    summary = {"orders": [], "halted": None}

    if not cfg.enabled or os.getenv(HALT_ENV):
        summary["halted"] = "disabled in config" if not cfg.enabled else f"{HALT_ENV} is set"
        j.log("halted", reason=summary["halted"])
        return summary

    acct = b.account()
    if acct.get("trading_blocked") or acct.get("account_blocked"):
        summary["halted"] = "account blocked by broker"
        j.log("halted", reason=summary["halted"])
        return summary
    equity, last_equity = float(acct["equity"]), float(acct.get("last_equity") or acct["equity"])
    day_pnl_pct = 100 * (equity / last_equity - 1) if last_equity else 0.0
    j.log("account", equity=round(equity, 2), day_pnl_pct=round(day_pnl_pct, 2),
          buying_power=acct.get("buying_power"))

    clock = b.clock()
    market_open = bool(clock.get("is_open"))
    positions = b.positions()
    open_orders = b.open_orders()

    # -- housekeeping
    for o in open_orders:
        if _desk_order(o) and o.get("filled_qty") in ("0", 0, None) and \
                _age_hours(o.get("submitted_at"), now) > cfg.stale_entry_hours:
            j.log("cancel_stale_entry", symbol=o["symbol"], order_id=o["id"])
            if not dry:
                b.cancel(o["id"])
    for p in positions:
        if p.get("asset_class") == "crypto":
            manage_crypto(b, p, open_orders, j, dry)

    # -- daily loss limit
    if day_pnl_pct <= -cfg.max_daily_loss_pct:
        summary["halted"] = f"daily loss {day_pnl_pct:.2f}% hit the {cfg.max_daily_loss_pct}% limit"
        j.log("halted", reason=summary["halted"])
        if cfg.flatten_on_daily_loss and not dry:
            j.log("flatten_all")
            b.close_all()
        return summary

    # -- new trades
    held = {brk.position_symbol(p["symbol"]) for p in positions}
    pending = {brk.position_symbol(o["symbol"]) for o in open_orders if _desk_order(o)}
    slots = cfg.max_open_positions - len(held) - len(pending - held)
    buying_power = float(acct.get("non_marginable_buying_power") or acct.get("buying_power") or 0)

    for ticker in cfg.watchlist:
        sym = brk.position_symbol(brk.alpaca_symbol(ticker))
        crypto = brk.is_crypto(ticker)
        if slots <= 0:
            j.log("max_positions_reached", limit=cfg.max_open_positions)
            break
        if sym in held or sym in pending:
            continue
        if not crypto and not market_open:
            j.log("skip_market_closed", ticker=ticker)
            continue
        try:
            res = analyse(ticker, equity)
        except Exception as e:  # noqa: BLE001 - one bad ticker shouldn't stop the cycle
            j.log("analysis_failed", ticker=ticker, error=str(e)[:300])
            continue
        verdict, plan, sz = res["judge"], res["portfolio_manager"], res["sizing"]
        j.log("verdict", ticker=ticker, decision=verdict["decision"], side=plan["side"],
              entry=plan["entry"], stop=plan["stop"], t2=plan["t2"])
        if verdict["decision"] == "DONT_GO" or not sz["qty"]:
            continue
        if plan["side"] == "short" and (crypto or not cfg.allow_short):
            j.log("skip_short", ticker=ticker, reason="crypto" if crypto else "allow_short = false")
            continue

        entry = float(plan["entry"])
        qty = float(sz["qty"])
        max_notional = min(equity * cfg.max_position_pct / 100, buying_power)
        if qty * entry > max_notional:
            qty = max_notional / entry
        qty = round(qty, 6) if crypto else math.floor(qty)
        if qty <= 0:
            j.log("skip_too_small", ticker=ticker)
            continue
        order = brk.build_order(ticker, plan, {**sz, "qty": qty})
        j.log("submit_order" if not dry else "dry_run_order", ticker=ticker, order=order,
              risk=round(qty * abs(entry - float(plan["stop"])), 2))
        if not dry:
            try:
                resp = b.submit(order)
                j.log("order_accepted", ticker=ticker, order_id=resp.get("id"), status=resp.get("status"))
            except RuntimeError as e:
                j.log("order_rejected", ticker=ticker, error=str(e)[:300])
                continue
        summary["orders"].append(order)
        buying_power -= qty * entry
        slots -= 1
    j.log("cycle_done", orders=len(summary["orders"]))
    return summary


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="trading-desk-auto", description="Run the AI desk autonomously on Alpaca.")
    p.add_argument("--config", default="desk.toml")
    p.add_argument("--dry-run", action="store_true", help="analyse and log orders without submitting them")
    p.add_argument("--every", type=float, help="keep running, one cycle every N minutes (default: run once)")
    p.add_argument("--flatten", action="store_true", help="cancel all orders and close all positions, then exit")
    a = p.parse_args(argv)
    try:
        cfg = Config.load(a.config)
        b = brk.AlpacaBroker(live=cfg.mode == "live")
    except (ValueError, RuntimeError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    if a.flatten:
        Journal(cfg.journal_dir, cfg.mode).log("flatten_all", requested_by="cli")
        b.close_all()
        return 0
    print(f"Trading desk autopilot · {cfg.mode.upper()} · {b.base} · watchlist {', '.join(cfg.watchlist)}")
    analyse = default_analyse(cfg)
    while True:
        try:
            run_cycle(cfg, b, analyse, dry=a.dry_run)
        except RuntimeError as e:
            Journal(cfg.journal_dir, cfg.mode).log("cycle_error", error=str(e)[:500])
            if not a.every:
                return 1
        if not a.every:
            return 0
        time.sleep(a.every * 60)


if __name__ == "__main__":
    sys.exit(main())
