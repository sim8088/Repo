# AI Trading Desk

> This repository also contains [`crown-index/`](crown-index/), a separate work sample for the Crown Index
> watch-market brief: identity model, multi-source ingestion, deduplication and explainable comps.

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

## Autopilot: let it trade for you

`trading-desk-auto` runs the desk on a watchlist, places the orders and manages the positions it opened.
Settings are in [`desk.toml`](desk.toml).

Each cycle it:

1. Checks the safety switches: `enabled` in the config, the `TRADING_DESK_HALT` variable, broker account
   blocks, and the daily loss limit (`max_daily_loss_pct`).
2. Looks after open trades. Stocks are entered as bracket orders, so the broker holds their stop and target.
   Crypto gets a stop-limit order once the entry fills, and is closed when it reaches T2. Unfilled crypto
   entries are cancelled after `stale_entry_hours`. Positions the desk didn't open are left alone.
3. Runs the full desk on every watchlist ticker that isn't already held or pending, and on GO or GO SMALLER
   places an order sized from your **real account equity**. The order risks at most `risk_pct`, takes up at
   most `max_position_pct` of equity, stays within your buying power, and counts toward
   `max_open_positions`. Shorts are off unless you set `allow_short = true`.

Every decision and order is written to `desk_journal/journal.jsonl`, and full reports go to `desk_journal/reports/`.

```bash
trading-desk-auto --dry-run          # analyse and show the orders, send nothing
trading-desk-auto                    # one cycle
trading-desk-auto --every 1440       # keep running on this machine, once a day
trading-desk-auto --flatten          # emergency: cancel everything and close all positions
```

### Run it on GitHub Actions (no computer needed)

The workflow in `.github/workflows/trading-desk.yml` runs once a day at 14:47 UTC, just after the US open.

1. In the repo on GitHub, open **Settings → Secrets and variables → Actions** and add the secrets
   `GEMINI_API_KEY` (or `ANTHROPIC_API_KEY` with `provider = "claude"`), `APCA_API_KEY_ID` and
   `APCA_API_SECRET_KEY` (use your **paper** keys to start).
2. Merge this branch into your default branch, because scheduled workflows only run from there.
3. Open **Actions → Trading desk autopilot → Run workflow**, choose `dry-run`, and read the log.
4. After that it runs every day on its own. The journal for each run is saved as an artifact.

To stop it, set the repository variable `TRADING_DESK_HALT` to `1`, or disable the workflow. To close
everything, run the workflow with `flatten`.

### Switching to real money

Live trading has two locks, and both must be opened on purpose:

1. Set the repository variable `TRADING_DESK_MODE` to `live`, or set `mode = "live"` in `desk.toml`.
2. Add the secret `TRADING_DESK_LIVE` with the exact value `I_ACCEPT_THE_RISK`, and replace the Alpaca
   secrets with your **live** keys.

If either lock is missing it uses the paper account, or refuses to start. The mock provider can never
trade live. Run it on paper for a few weeks and read the journal before you consider this.

## Tests

```bash
pytest
```

---

Not financial advice. LLMs can be confidently wrong, backtests over a few trades prove little, and an automated system can lose money quickly. Only trade money you can afford to lose.
