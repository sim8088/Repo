from datetime import datetime, timedelta, timezone

import pytest

from trading_desk import broker as brk
from trading_desk.autotrader import Config, run_cycle

NOW = datetime(2026, 12, 2, 15, 0, tzinfo=timezone.utc)


class FakeBroker:
    def __init__(self, equity=100_000, last_equity=100_000, is_open=True, positions=None, open_orders=None,
                 closed=None):
        self.acct = {"equity": str(equity), "last_equity": str(last_equity), "buying_power": "200000",
                     "non_marginable_buying_power": "100000"}
        self.is_open = is_open
        self._positions = positions or []
        self._open = open_orders or []
        self._closed = closed or {}
        self.submitted, self.cancelled, self.closed_positions, self.flattened = [], [], [], False

    def account(self): return self.acct
    def clock(self): return {"is_open": self.is_open}
    def positions(self): return self._positions
    def open_orders(self): return self._open
    def closed_orders(self, symbol): return self._closed.get(symbol, [])
    def submit(self, order): self.submitted.append(order); return {"id": "x", "status": "accepted"}
    def cancel(self, oid): self.cancelled.append(oid)
    def close_position(self, sym): self.closed_positions.append(sym)
    def close_all(self): self.flattened = True


def verdict(decision="GO", side="long", entry=100.0, stop=95.0, qty=200.0):
    t1, t2 = (entry + 1.5 * abs(entry - stop), entry + 3 * abs(entry - stop)) if side == "long" else \
             (entry - 1.5 * abs(entry - stop), entry - 3 * abs(entry - stop))
    return lambda ticker, equity: {
        "judge": {"decision": decision},
        "portfolio_manager": {"side": side, "entry": entry, "stop": stop, "t1": t1, "t2": t2},
        "sizing": {"qty": qty if decision != "DONT_GO" else 0, "risk_pct": 1.0},
    }


@pytest.fixture
def cfg(tmp_path):
    return Config(provider="mock", watchlist=["AAPL"], journal_dir=str(tmp_path))


def test_places_bracket_order_for_stock(cfg):
    b = FakeBroker()
    run_cycle(cfg, b, verdict(), now=NOW)
    (o,) = b.submitted
    assert o["symbol"] == "AAPL" and o["order_class"] == "bracket" and o["side"] == "buy"
    assert o["qty"] == "200"  # 1% of 100k / 5 risk per share, notional 20k = 20% cap
    assert brk.parse_client_order_id(o["client_order_id"])["stop"] == 95.0


def test_caps_position_size(cfg):
    b = FakeBroker()
    run_cycle(cfg, b, verdict(stop=99.0, qty=1000), now=NOW)  # 100k notional wanted
    assert b.submitted[0]["qty"] == "200"  # capped at 20% of equity


def test_dont_go_places_nothing(cfg):
    b = FakeBroker()
    run_cycle(cfg, b, verdict("DONT_GO"), now=NOW)
    assert b.submitted == []


def test_market_closed_skips_stocks_but_not_crypto(cfg):
    cfg.watchlist = ["AAPL", "BTC-USD"]
    b = FakeBroker(is_open=False)
    run_cycle(cfg, b, verdict(), now=NOW)
    assert [o["symbol"] for o in b.submitted] == ["BTC/USD"]
    assert "order_class" not in b.submitted[0]


def test_shorts_blocked_by_default(cfg):
    b = FakeBroker()
    run_cycle(cfg, b, verdict(side="short", stop=105.0), now=NOW)
    assert b.submitted == []


def test_daily_loss_limit_halts(cfg):
    b = FakeBroker(equity=96_000, last_equity=100_000)
    s = run_cycle(cfg, b, verdict(), now=NOW)
    assert b.submitted == [] and "daily loss" in s["halted"]


def test_halt_switch(cfg, monkeypatch):
    monkeypatch.setenv("TRADING_DESK_HALT", "1")
    b = FakeBroker()
    run_cycle(cfg, b, verdict(), now=NOW)
    assert b.submitted == []


def test_respects_max_positions_and_existing_holdings(cfg):
    cfg.watchlist = ["AAPL", "MSFT", "NVDA"]
    cfg.max_open_positions = 2
    b = FakeBroker(positions=[{"symbol": "AAPL", "asset_class": "us_equity", "qty": "10", "current_price": "1"}])
    run_cycle(cfg, b, verdict(), now=NOW)
    assert [o["symbol"] for o in b.submitted] == ["MSFT"]


def test_cancels_stale_entries(cfg):
    old = (NOW - timedelta(hours=30)).isoformat()
    b = FakeBroker(open_orders=[{"id": "o1", "symbol": "BTC/USD", "client_order_id": "desk-L-s1.00-t3.00-1",
                                 "filled_qty": "0", "submitted_at": old, "side": "buy", "type": "limit"}])
    cfg.watchlist = []
    run_cycle(cfg, b, verdict(), now=NOW)
    assert b.cancelled == ["o1"]


def crypto_position(price):
    return {"symbol": "BTCUSD", "asset_class": "crypto", "qty": "0.5", "qty_available": "0.5",
            "current_price": str(price)}


FILLED = {"BTCUSD": [{"status": "filled", "client_order_id": "desk-L-s90000.00-t110000.00-1"}]}


def test_protects_crypto_with_stop(cfg):
    cfg.watchlist = []
    b = FakeBroker(positions=[crypto_position(100_000)], closed=FILLED)
    run_cycle(cfg, b, verdict(), now=NOW)
    (o,) = b.submitted
    assert o["type"] == "stop_limit" and o["stop_price"] == "90000.0" and o["symbol"] == "BTC/USD"


def test_takes_crypto_profit_at_target(cfg):
    cfg.watchlist = []
    b = FakeBroker(positions=[crypto_position(111_000)], closed=FILLED,
                   open_orders=[{"id": "s1", "symbol": "BTC/USD", "side": "sell", "type": "stop_limit",
                                 "client_order_id": "deskstop-x"}])
    run_cycle(cfg, b, verdict(), now=NOW)
    assert b.cancelled == ["s1"] and b.closed_positions == ["BTCUSD"]


def test_leaves_positions_it_did_not_open(cfg):
    cfg.watchlist = []
    b = FakeBroker(positions=[crypto_position(100_000)])
    run_cycle(cfg, b, verdict(), now=NOW)
    assert b.submitted == [] and b.closed_positions == []


def test_dry_run_submits_nothing(cfg):
    b = FakeBroker()
    s = run_cycle(cfg, b, verdict(), dry=True, now=NOW)
    assert b.submitted == [] and len(s["orders"]) == 1


def test_live_is_locked_without_unlock(monkeypatch):
    monkeypatch.setenv("APCA_API_KEY_ID", "k")
    monkeypatch.setenv("APCA_API_SECRET_KEY", "s")
    monkeypatch.delenv("TRADING_DESK_LIVE", raising=False)
    with pytest.raises(RuntimeError, match="locked"):
        brk.AlpacaBroker(live=True)
    assert brk.AlpacaBroker(live=False).base == brk.PAPER_URL
    monkeypatch.setenv("TRADING_DESK_LIVE", brk.LIVE_UNLOCK)
    assert brk.AlpacaBroker(live=True).base == brk.LIVE_URL


def test_config_rejects_mock_live(tmp_path):
    p = tmp_path / "c.toml"
    p.write_text('mode = "live"\nprovider = "mock"\n')
    with pytest.raises(ValueError):
        Config.load(str(p))


def test_repo_config_loads():
    cfg = Config.load("desk.toml")
    assert cfg.mode == "paper"
