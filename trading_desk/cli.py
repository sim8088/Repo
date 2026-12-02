"""trading-desk: give it a ticker, get a judged trade plan.

Examples:
  trading-desk BTC-USD                              # Gemini, live Yahoo data
  trading-desk AAPL --provider claude
  trading-desk BTC-USD --provider mock --synthetic  # fully offline demo
  trading-desk SPY --paper --send                   # also send a bracket order to Alpaca paper trading
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path

from . import agents, backtest, broker, data, pine, sizing
from .indicators import snapshot
from .llm import LLMError, get_provider
from .report import banner, c, kv, markdown, step


def parse_args(argv=None) -> argparse.Namespace:
    p = argparse.ArgumentParser(prog="trading-desk", description="Multi-agent AI trading desk.",
                                formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    p.add_argument("ticker", help="Yahoo Finance ticker, e.g. BTC-USD, AAPL, SPY")
    p.add_argument("--provider", default="gemini", choices=["gemini", "claude", "mock"],
                   help="LLM behind the agents (default: gemini)")
    p.add_argument("--model", help="override the provider's model")
    p.add_argument("--account", type=float, default=100_000, help="account size (default 100000)")
    p.add_argument("--risk", type=float, default=1.0, help="%% of account risked per trade (default 1)")
    p.add_argument("--csv", help="load daily OHLCV from a CSV instead of Yahoo")
    p.add_argument("--synthetic", action="store_true", help="use a synthetic price series (offline demo)")
    p.add_argument("--seed", type=int, default=7, help="random seed for --synthetic")
    p.add_argument("--lookback", type=int, default=180, help="days of history for the backtest replay")
    p.add_argument("--out", default="desk_runs", help="where to write the report, JSON and Pine script")
    p.add_argument("--paper", action="store_true", help="prepare an Alpaca paper-trading order")
    p.add_argument("--send", action="store_true", help="with --paper: actually submit the paper order")
    p.add_argument("--json", action="store_true", help="print the full run as JSON at the end")
    return p.parse_args(argv)


def run(args: argparse.Namespace) -> dict:
    llm = get_provider(args.provider, args.model)
    print(c(f"AI Trading Desk · {args.ticker} · {llm.name} ({llm.model})", "1;38;5;209"))

    df = data.load(args.ticker, csv=args.csv, use_synthetic=args.synthetic, seed=args.seed)
    if len(df) < 80:
        raise SystemExit(f"need at least 80 daily candles, got {len(df)}")
    snap = snapshot(df)

    step(1, "Analyst", "writes the research note")
    note = agents.analyst(llm, args.ticker, snap)
    kv("bias", note["bias"])
    kv("note", note["summary"])

    step(2, "Backtest replay", f"EMA20/50 cross setup, last {args.lookback} daily candles")
    replay = backtest.replay(df, lookback=args.lookback)
    kv("trades tested", replay["trades_tested"])
    kv("result", f"{replay['wins']}W / {replay['losses']}L, {replay['total_r']}R total, {replay['win_rate_pct']}% win rate")

    step(3, "Bull vs Bear", "debate")
    bull_v = agents.bull(llm, args.ticker, snap, note, replay)
    bear_v = agents.bear(llm, args.ticker, snap, note, replay)
    kv(c("bull", "32"), f"{bull_v['conviction']}/10  {bull_v['thesis']}")
    kv(c("bear", "31"), f"{bear_v['conviction']}/10  {bear_v['thesis']}")

    step(4, "Risk officer", "stress test")
    risk_v = agents.risk_officer(llm, args.ticker, snap, note, replay, bull_v, bear_v, args.risk)
    kv("rating", f"{risk_v['risk_rating']}{'  VETO' if risk_v['veto'] else ''}")
    kv("concerns", "; ".join(risk_v["concerns"]))

    step(5, "Portfolio manager", "builds the plan")
    plan = agents.portfolio_manager(llm, args.ticker, snap, note, bull_v, bear_v, risk_v)
    kv("plan", f"{plan['side'].upper()} @ {plan['entry']}  stop {plan['stop']}  T1 {plan['t1']}  T2 {plan['t2']}")

    step(6, "Judge", "final call")
    verdict = agents.judge(llm, args.ticker, {
        "market_snapshot": snap, "analyst": note,
        "backtest_replay": {k: v for k, v in replay.items() if k != "trades"},
        "bull": bull_v, "bear": bear_v, "risk_officer": risk_v, "portfolio_manager": plan,
    })
    if risk_v.get("veto") or plan["side"] == "flat":
        verdict["decision"] = "DONT_GO"  # hard rule, whatever the model said
    try:
        sz = sizing.size(plan, verdict["decision"], args.account, args.risk, risk_v.get("max_risk_pct"))
    except sizing.PlanError as e:
        verdict["decision"] = "DONT_GO"
        verdict["reasoning"] = f"Plan rejected by validation: {e}. " + verdict.get("reasoning", "")
        sz = sizing.size(plan, "DONT_GO", args.account, args.risk)

    print("\n" + banner(verdict["decision"]) + "  " + verdict.get("reasoning", ""))
    if sz["qty"]:
        kv("size", f"{sz['qty']} units (~{sz['notional']:,} notional), risking {sz['risk_amount']:,} "
                   f"= {sz['risk_pct']}% of account")

    result = {
        "ticker": args.ticker, "provider": llm.name, "model": llm.model, "account": args.account,
        "risk_pct": args.risk, "snapshot": snap, "analyst": note, "backtest_replay": replay,
        "bull": bull_v, "bear": bear_v, "risk_officer": risk_v, "portfolio_manager": plan,
        "judge": verdict, "sizing": sz,
    }

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    stem = f"{re.sub(r'[^A-Za-z0-9]+', '_', args.ticker)}_{datetime.now():%Y%m%d_%H%M%S}"
    (out / f"{stem}.md").write_text(markdown(result))
    (out / f"{stem}.json").write_text(json.dumps(result, indent=2, default=str))
    (out / f"{stem}.pine").write_text(pine.export(args.ticker, plan, verdict, replay, sz))
    print(f"\n   {c('saved', '2')} {out / stem}.md / .json / .pine  (paste the .pine into TradingView's Pine Editor)")

    if args.paper:
        if not sz["qty"]:
            print(f"   {c('paper', '2')} no order: the judge said {verdict['decision']}")
        else:
            try:
                order = broker.build_order(args.ticker, plan, sz)
                result["paper_order"] = order
                if args.send:
                    resp = broker.send(order)
                    result["paper_order_response"] = resp
                    print(f"   {c('paper', '2')} {c('order sent', '32')} to Alpaca paper: id {resp.get('id')} status {resp.get('status')}")
                else:
                    print(f"   {c('paper', '2')} order ready (add --send to submit): {json.dumps(order)}")
            except Exception as e:  # noqa: BLE001 - report and continue; the analysis is still useful
                print(f"   {c('paper', '2')} {c('not sent', '31')}: {e}")

    if args.json:
        print(json.dumps(result, indent=2, default=str))
    return result


def main(argv=None) -> int:
    args = parse_args(argv)
    try:
        run(args)
    except (LLMError, RuntimeError, ValueError) as e:
        print(c(f"error: {e}", "31"), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
