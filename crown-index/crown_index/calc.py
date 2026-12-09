"""Deal calculator: buy-side costs, exit channels, break-even and maximum purchase price."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Channel:
    name: str
    price_factor: float        # gross exit price relative to the expected market value
    fee_pct: float             # seller commission / marketplace fee, % of gross
    fixed_fee: float = 0.0
    shipping_out: float = 0.0
    note: str = ""


# Assumptions for the demo. Each is an input a user edits, not a market fact.
DEFAULT_CHANNELS = (
    Channel("Dealer cash offer", 0.88, 0.0, note="assumed 12% under market, paid immediately"),
    Channel("Consignment", 1.00, 15.0, note="assumed 15% commission"),
    Channel("Marketplace sale", 1.00, 6.5, 0, 150, note="assumed 6.5% fee plus insured shipping"),
    Channel("Auction", 1.00, 10.0, 250, 150, note="assumed 10% seller commission, lot fee and shipping"),
)


@dataclass
class Purchase:
    price: float
    sales_tax_pct: float = 0.0
    buyer_fees: float = 0.0
    shipping_in: float = 0.0
    authentication: float = 0.0
    service_allowance: float = 0.0
    holding_cost_per_month: float = 0.0

    def cash_invested(self, months: float = 0) -> float:
        return (self.price * (1 + self.sales_tax_pct / 100) + self.buyer_fees + self.shipping_in
                + self.authentication + self.service_allowance + self.holding_cost_per_month * months)


def outcome(p: Purchase, market_value: float, ch: Channel, months: float = 0, exit_shift_pct: float = 0) -> dict:
    gross = market_value * ch.price_factor * (1 + exit_shift_pct / 100)
    net = gross * (1 - ch.fee_pct / 100) - ch.fixed_fee - ch.shipping_out
    invested = p.cash_invested(months)
    profit = net - invested
    return {
        "channel": ch.name, "months": months, "exit_shift_pct": exit_shift_pct,
        "gross": round(gross, 2), "net_proceeds": round(net, 2), "cash_invested": round(invested, 2),
        "profit": round(profit, 2), "roi_pct": round(profit / invested * 100, 2),
        "break_even_sale": round(break_even_sale(p, ch, months), 2),
        "note": ch.note,
    }


def break_even_sale(p: Purchase, ch: Channel, months: float = 0) -> float:
    """Gross sale price at which net proceeds equal cash invested."""
    return (p.cash_invested(months) + ch.fixed_fee + ch.shipping_out) / (1 - ch.fee_pct / 100)


def max_purchase_price(p: Purchase, market_value: float, ch: Channel, target_profit: float, months: float = 0) -> float:
    """Highest purchase price that still leaves `target_profit` after every cost."""
    net = market_value * ch.price_factor * (1 - ch.fee_pct / 100) - ch.fixed_fee - ch.shipping_out
    other = p.buyer_fees + p.shipping_in + p.authentication + p.service_allowance + p.holding_cost_per_month * months
    return (net - target_profit - other) / (1 + p.sales_tax_pct / 100)


def scenarios(p: Purchase, market_value: float, channels=DEFAULT_CHANNELS) -> list[dict]:
    rows = []
    for ch in channels:
        for months, shift in ((0, 0), (6, 0), (6, -10)):
            rows.append(outcome(p, market_value, ch, months, shift))
    return rows
