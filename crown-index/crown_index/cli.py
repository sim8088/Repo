"""Command line: `crown-index demo` builds the sample site; `crown-index search` queries it."""

from __future__ import annotations

import argparse
from pathlib import Path

from . import search
from .pipeline import build


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(prog="crown-index", description="Crown Index work sample")
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("demo", help="ingest the sample sources and write the static site")
    d.add_argument("--out", default="site", help="output folder (default: site/)")
    d.add_argument("--db", default=":memory:", help="SQLite file to keep (default: in memory)")
    s = sub.add_parser("search", help="search the sample data")
    s.add_argument("query")
    a = ap.parse_args(argv)

    state = build(a.db if a.cmd == "demo" else ":memory:")
    if a.cmd == "demo":
        from .render import write_site
        files = write_site(state, Path(a.out))
        for label, r in state["runs"]:
            print(f"  ingest  {label:<48} {r['status']}")
        for slug, v in state["valuations"].items():
            value = f"${v.point_usd:,.0f} (${v.low_usd:,.0f}–${v.high_usd:,.0f})" if v.point_usd else "no value"
            print(f"  value   {slug:<22} {v.status:<13} {value:<28} {v.n_used} sales")
        print(f"Wrote {len(files)} pages to {Path(a.out).resolve()}/index.html")
    else:
        res = search.search(state["conn"], a.query, stale=state["stale"])
        print("Understood:", "; ".join(res["query"].interpretation) or "nothing")
        for w in res["results"]:
            b = w["best"]
            others = ", ".join(f"{i['source']} {i['source_listing_id']}" for i in w["listings"][1:])
            print(f"  [{w['fit']:<8}] {b['identity']} · {b['source']} {b['source_listing_id']} · "
                  f"{b['ask']:,.0f} {b['currency']} (${b['usd']:,.0f})" + (f" · same watch: {others}" if others else ""))
        for n in res["notes"]:
            print("  note:", n)
        if not res["results"]:
            print("  no results")


if __name__ == "__main__":
    main()
