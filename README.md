# AI Trading Desk

A multi-agent AI "hedge fund desk" for the command line. Give it a ticker and a team of AI agents
researches it, replays the setup on past candles, argues both sides, checks the risk, and a judge makes
the call: **GO**, **GO SMALLER** or **DON'T GO**. The plan is sized to risk 1% of the account,
exported to TradingView as a Pine Script, and can be sent to an Alpaca **paper** trading account.

```
trading-desk BTC-USD
```

## The pipeline

| # | Agent | What it does |
|---|---|---|
| 1 | **Analyst** | Reads price, EMAs (20/50/200), RSI, ATR and volatility; writes the research note and a bias. |
| 2 | **Backtest replay** | Plain code, no LLM: replays the desk's EMA20/50 cross setup (1.5 ATR stop, T1 = 1.5R, T2 = 3R) over recent daily candles and reports wins, losses and R. |
| 3 | **Bull vs Bear** | Two agents argue for and against, each giving a conviction score from 0 to 10. |
| 4 | **Risk officer** | Flags volatility and weak edges, can cap risk or veto. |
| 5 | **Portfolio manager** | Turns the debate into a plan: side, entry, stop, T1, T2. |
| 6 | **Judge** | Final call. A veto or a flat plan always means DON'T GO. |

After the judge decides, plain code checks the plan (for a long, the stop must be below the entry and
the targets above it) and sizes the position. Hitting the stop loses exactly `--risk`% of `--account`,
or half that on GO SMALLER, and never more than the risk officer's cap.

## Install

```bash
pip install -e ".[gemini]"      # Gemini (default provider)
pip install -e ".[claude]"      # or Claude
pip install -e ".[gemini,claude,dev]"
```

## Use

```bash
export GEMINI_API_KEY=...                         # https://aistudio.google.com/apikey
trading-desk BTC-USD

export ANTHROPIC_API_KEY=...
trading-desk AAPL --provider claude

trading-desk BTC-USD --provider mock --synthetic  # offline demo: no keys, no network
trading-desk NVDA --csv prices.csv                # your own daily OHLCV (Date,Open,High,Low,Close,Volume)
```

| Option | Default | |
|---|---|---|
| `--provider` | `gemini` | `gemini`, `claude` or `mock` (rule-based agents, no LLM) |
| `--model` | `gemini-2.5-flash` / `claude-opus-5-5` | also settable with `DESK_GEMINI_MODEL` / `DESK_CLAUDE_MODEL` |
| `--account` | `100000` | account size |
| `--risk` | `1` | % of account risked per trade |
| `--lookback` | `180` | days of candles for the backtest replay |
| `--out` | `desk_runs/` | where reports go |
| `--paper` / `--send` | off | build and send an Alpaca paper order (see below) |
| `--json` | off | also print the whole run as JSON |

Each run writes three files to `desk_runs/`:

- `TICKER_time.md`: the full desk report (note, replay trades, debate, risk, plan, verdict)
- `TICKER_time.json`: the same data as JSON, for scripts
- `TICKER_time.pine`: paste it into TradingView's Pine Editor and click **Add to chart** to draw
  the entry, stop and targets, plus a desk panel

## Paper trading

```bash
export APCA_API_KEY_ID=...  APCA_API_SECRET_KEY=...   # paper keys from app.alpaca.markets
trading-desk SPY --paper           # shows the order it would send
trading-desk SPY --paper --send    # submits it
```

Stocks go in as a bracket order: a limit entry with the stop and T2 attached. Crypto (`BTC-USD`
becomes `BTC/USD`) goes in as the limit entry only, because Alpaca crypto doesn't support brackets or
shorting. The code only ever calls Alpaca's paper endpoint.

## Tests

```bash
pytest
```

---

Research tool, not financial advice. LLMs can be confidently wrong. Paper trade first.
