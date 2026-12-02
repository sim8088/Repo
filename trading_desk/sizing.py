"""Turns the judge's call into an order: validates the plan and sizes it to a fixed % of the account."""

from __future__ import annotations


class PlanError(ValueError):
    pass


def validate(plan: dict) -> None:
    side = plan["side"]
    e, s, t1, t2 = (float(plan[k]) for k in ("entry", "stop", "t1", "t2"))
    if side == "long" and not (s < e < t1 <= t2):
        raise PlanError(f"long plan must satisfy stop < entry < T1 <= T2, got {s}, {e}, {t1}, {t2}")
    if side == "short" and not (s > e > t1 >= t2):
        raise PlanError(f"short plan must satisfy stop > entry > T1 >= T2, got {s}, {e}, {t1}, {t2}")


def size(plan: dict, decision: str, account: float, risk_pct: float, risk_cap_pct: float | None = None,
         fractional: bool = True) -> dict:
    """Position size so that hitting the stop loses `risk_pct` of the account (half that on GO_SMALLER)."""
    if decision == "DONT_GO" or plan["side"] == "flat":
        return {"qty": 0, "risk_amount": 0.0, "risk_pct": 0.0, "notional": 0.0, "r_multiple_t1": 0, "r_multiple_t2": 0}
    validate(plan)
    pct = min(risk_pct, risk_cap_pct) if risk_cap_pct else risk_pct
    if decision == "GO_SMALLER":
        pct /= 2
    entry, stop = float(plan["entry"]), float(plan["stop"])
    per_unit = abs(entry - stop)
    risk_amount = account * pct / 100
    qty = risk_amount / per_unit
    qty = round(qty, 6) if fractional else int(qty)
    risk = abs(entry - stop)
    return {
        "qty": qty,
        "risk_amount": round(qty * per_unit, 2),
        "risk_pct": round(pct, 3),
        "notional": round(qty * entry, 2),
        "r_multiple_t1": round(abs(float(plan["t1"]) - entry) / risk, 2),
        "r_multiple_t2": round(abs(float(plan["t2"]) - entry) / risk, 2),
    }
