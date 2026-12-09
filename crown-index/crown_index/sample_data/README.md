# Sample data: fictitious, for demonstrating the method only

Every dealer, marketplace, auction house, listing, price, serial tail, photo hash and exchange rate
in this folder is invented. None of it is market data, and none of it should be quoted as a price
for a real watch. Reference numbers and configuration names are real; the specifications attached
to them are stored as *pending* claims until checked against captured manufacturer material.

| File | Pretends to be | What it exercises |
|---|---|---|
| `dealer_a_2026-11-20.json` | a dealer's stock feed, first pull | new listings, a nickname/reference conflict |
| `dealer_a_2026-12-09.json` | the same feed, later pull | price drop, sale, a listing that disappeared |
| `market_b_2026-12-09.csv` | a marketplace API export | the same watch as dealer A, typos, missing bracelet, a duplicate sale report, modified and worn watches |
| `auction_c_results.json` | published auction results | hammer + premium, unknown premium, unsold lot, provenance lot, out-of-window and no-FX lots |
| `fx_rates.csv` | daily USD reference rates | conversion at the observation date |
