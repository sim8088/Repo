"""Export the trade plan as a TradingView Pine Script v5 indicator (paste into the Pine Editor)."""

from __future__ import annotations


def _s(text: str) -> str:
    return str(text).replace('"', "'").replace("\n", " ")[:120]


def export(ticker: str, plan: dict, verdict: dict, replay: dict, sizing: dict) -> str:
    side = plan["side"]
    decision = verdict["decision"]
    label = {"GO": "GO", "GO_SMALLER": "GO SMALLER", "DONT_GO": "DON'T GO"}[decision]
    return f'''//@version=5
// AI Trading Desk plan for {ticker}. Generated file: re-run the desk to refresh the levels.
indicator("AI Desk: {ticker} {side.upper()} ({label})", overlay=true)

entry = {float(plan['entry'])}
stop  = {float(plan['stop'])}
t1    = {float(plan['t1'])}
t2    = {float(plan['t2'])}
isLong = {'true' if side == 'long' else 'false'}
active = {'true' if decision != 'DONT_GO' and side != 'flat' else 'false'}

ema20 = ta.ema(close, 20)
ema50 = ta.ema(close, 50)
plot(ema20, "EMA20", color=color.new(color.orange, 0))
plot(ema50, "EMA50", color=color.new(color.purple, 0))

plot(active ? entry : na, "Entry", color=color.white, linewidth=2, style=plot.style_linebr)
plot(active ? stop  : na, "Stop",  color=color.red,   linewidth=2, style=plot.style_linebr)
plot(active ? t1    : na, "T1",    color=color.lime,  linewidth=1, style=plot.style_linebr)
plot(active ? t2    : na, "T2",    color=color.green, linewidth=1, style=plot.style_linebr)

var table panel = table.new(position.top_right, 2, 8, bgcolor=color.new(color.black, 15), border_width=1)
if barstate.islast
    table.cell(panel, 0, 0, "AI DESK", text_color=color.orange)
    table.cell(panel, 1, 0, "{label}", text_color={'color.lime' if decision == 'GO' else 'color.yellow' if decision == 'GO_SMALLER' else 'color.red'})
    table.cell(panel, 0, 1, "Side",  text_color=color.silver)
    table.cell(panel, 1, 1, "{side.upper()}", text_color=isLong ? color.lime : color.red)
    table.cell(panel, 0, 2, "Entry", text_color=color.silver)
    table.cell(panel, 1, 2, str.tostring(entry), text_color=color.white)
    table.cell(panel, 0, 3, "Stop",  text_color=color.silver)
    table.cell(panel, 1, 3, str.tostring(stop), text_color=color.red)
    table.cell(panel, 0, 4, "T1 / T2", text_color=color.silver)
    table.cell(panel, 1, 4, str.tostring(t1) + " / " + str.tostring(t2), text_color=color.lime)
    table.cell(panel, 0, 5, "Size",  text_color=color.silver)
    table.cell(panel, 1, 5, "{sizing['qty']} ({sizing['risk_pct']}% risk)", text_color=color.white)
    table.cell(panel, 0, 6, "Replay", text_color=color.silver)
    table.cell(panel, 1, 6, "{replay['wins']}W {replay['losses']}L  {replay['total_r']}R", text_color=color.white)
    table.cell(panel, 0, 7, "Judge", text_color=color.silver)
    table.cell(panel, 1, 7, "{_s(verdict.get('reasoning', ''))[:60]}", text_color=color.gray)
'''
