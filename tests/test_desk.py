import pytest

from trading_desk import backtest, data, pine, sizing
from trading_desk.cli import main, parse_args, run
from trading_desk.indicators import snapshot
from trading_desk.llm import _extract_json


@pytest.fixture(scope="module")
def df():
    return data.synthetic(400, seed=3)


def test_snapshot_fields(df):
    s = snapshot(df)
    assert s["trend"] in ("up", "down", "mixed")
    assert s["atr14"] > 0 and 0 <= s["rsi14"] <= 100


def test_replay_is_consistent(df):
    r = backtest.replay(df, lookback=300)
    assert r["trades_tested"] == len(r["trades"])
    assert r["wins"] + r["losses"] <= r["trades_tested"]
    for t in r["trades"]:
        if t["side"] == "long":
            assert t["stop"] < t["entry"] < t["t1"] < t["t2"]
        else:
            assert t["stop"] > t["entry"] > t["t1"] > t["t2"]
        assert t["r"] >= -1.01  # never lose more than 1R (stop is conservative, no gaps on synthetic data)


def test_sizing_risks_exactly_one_percent():
    plan = {"side": "long", "entry": 100, "stop": 95, "t1": 107.5, "t2": 115}
    s = sizing.size(plan, "GO", 100_000, 1.0)
    assert s["risk_amount"] == pytest.approx(1000, rel=1e-3)
    assert s["qty"] == pytest.approx(200)
    assert sizing.size(plan, "GO_SMALLER", 100_000, 1.0)["risk_amount"] == pytest.approx(500, rel=1e-3)
    assert sizing.size(plan, "DONT_GO", 100_000, 1.0)["qty"] == 0


def test_sizing_rejects_bad_plan():
    with pytest.raises(sizing.PlanError):
        sizing.size({"side": "long", "entry": 100, "stop": 105, "t1": 110, "t2": 120}, "GO", 1e5, 1)


def test_extract_json_handles_fences():
    assert _extract_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert _extract_json('Sure! {"decision": "GO"} done') == {"decision": "GO"}


def test_pine_export_contains_levels():
    plan = {"side": "short", "entry": 100, "stop": 105, "t1": 92.5, "t2": 85}
    verdict = {"decision": "GO_SMALLER", "reasoning": 'mixed "signals"'}
    replay = {"wins": 1, "losses": 2, "total_r": -0.5}
    out = pine.export("BTC-USD", plan, verdict, replay, {"qty": 1, "risk_pct": 0.5})
    assert out.startswith("//@version=5")
    assert "stop  = 105.0" in out and "GO SMALLER" in out


@pytest.mark.parametrize("seed", [1, 2, 3, 4, 5])
def test_full_mock_pipeline(tmp_path, seed):
    args = parse_args(["BTC-USD", "--provider", "mock", "--synthetic", "--seed", str(seed), "--out", str(tmp_path)])
    result = run(args)
    assert result["judge"]["decision"] in ("GO", "GO_SMALLER", "DONT_GO")
    assert len(list(tmp_path.glob("*.pine"))) == 1


def test_cli_exit_code(tmp_path):
    assert main(["ETH-USD", "--provider", "mock", "--synthetic", "--out", str(tmp_path)]) == 0
