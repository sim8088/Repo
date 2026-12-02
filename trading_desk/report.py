"""Terminal output and a Markdown desk report."""

from __future__ import annotations

import os
import sys

_COLOR = sys.stdout.isatty() and not os.getenv("NO_COLOR")


def c(text: str, code: str) -> str:
    return f"\033[{code}m{text}\033[0m" if _COLOR else text


def step(n: int, title: str, who: str) -> None:
    print(f"\n{c(f'[{n}/6]', '38;5;209')} {c(title, '1')}  {c(who, '2')}")


def kv(label: str, value) -> None:
    print(f"   {c(label + ':', '2')} {value}")


DECISION_STYLE = {"GO": ("GO", "1;32"), "GO_SMALLER": ("GO SMALLER", "1;33"), "DONT_GO": ("DON'T GO", "1;31")}


def banner(decision: str) -> str:
    text, code = DECISION_STYLE[decision]
    return c(f"  >> {text} <<  ", code)


def markdown(r: dict) -> str:
    snap, note, replay = r["snapshot"], r["analyst"], r["backtest_replay"]
    plan, verdict, sz = r["portfolio_manager"], r["judge"], r["sizing"]
    lines = [
        f"# AI Trading Desk: {r['ticker']}",
        f"_{snap['date']} · provider: {r['provider']} ({r['model']}) · account {r['account']:,.2f} · "
        f"risk {r['risk_pct']}% per trade_",
        "",
        f"## Verdict: **{DECISION_STYLE[verdict['decision']][0]}** (confidence {verdict.get('confidence', '?')})",
        verdict.get("reasoning", ""),
        "",
        "| | |", "|---|---|",
        f"| Side | {plan['side'].upper()} |",
        f"| Entry | {plan['entry']} |",
        f"| Stop | {plan['stop']} |",
        f"| T1 / T2 | {plan['t1']} / {plan['t2']} ({sz['r_multiple_t1']}R / {sz['r_multiple_t2']}R) |",
        f"| Size | {sz['qty']} units, {sz['notional']:,} notional |",
        f"| Risk | {sz['risk_amount']:,} ({sz['risk_pct']}% of account) |",
        "",
        "## 1. Analyst note",
        f"Bias: **{note['bias']}**. {note['summary']}",
        "",
        *[f"- {o}" for o in note.get("observations", [])],
        f"- Support {note['support']}, resistance {note['resistance']}",
        "",
        "## 2. Backtest replay",
        f"{replay['trades_tested']} trades tested: {replay['wins']} wins, {replay['losses']} losses, "
        f"win rate {replay['win_rate_pct']}%, total {replay['total_r']}R (avg {replay['avg_r']}R).",
        "",
        "| Side | Entry date | Entry | Stop | Exit date | Exit | R | Result |",
        "|---|---|---|---|---|---|---|---|",
        *[f"| {t['side']} | {t['entry_date']} | {t['entry']} | {t['stop']} | {t['exit_date']} | {t['exit']} | "
          f"{t['r']} | {t['outcome']} |" for t in replay["trades"]],
        "",
    ]
    for name in ("bull", "bear"):
        v = r[name]
        lines += [f"## 3. {name.title()} (conviction {v['conviction']}/10)", v["thesis"], "",
                  *[f"- {p}" for p in v["points"]], f"- _Best counter:_ {v['best_counter']}", ""]
    risk = r["risk_officer"]
    lines += [
        f"## 4. Risk officer: {risk['risk_rating']} risk{' (VETO)' if risk['veto'] else ''}",
        *[f"- {x}" for x in risk["concerns"]],
        f"- Max risk allowed: {risk['max_risk_pct']}%",
        "",
        "## 5. Portfolio manager",
        plan.get("rationale", ""),
        "",
        "## 6. Judge",
        verdict.get("reasoning", ""),
        "",
        "_Research tool output, not financial advice. Paper trade first._",
    ]
    return "\n".join(lines) + "\n"
