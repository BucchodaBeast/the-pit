"""CLI observer for The Pit."""

from __future__ import annotations

import argparse
from pathlib import Path

from the_pit.engine import PitEngine
from the_pit.ledger import PitLedger
from the_pit.router import ModelRouter
from the_pit.server import serve_pit


def run_demo(ticks: int, seed: int, db_path: str, live: bool) -> None:
    """Run a multi-tick simulation of The Pit and print the floor leaderboard."""
    path = Path(db_path)
    if path.exists():
        path.unlink()

    ledger = PitLedger(path)
    router = ModelRouter(dry_run=not live)
    engine = PitEngine(ledger=ledger, router=router, seed=seed)
    engine.seed_population()

    print(f"=== THE PIT | Recruiting Syndicate ({'LIVE' if live else '$0 DRY-RUN'}) ===")
    for _ in range(ticks):
        r = engine.step()
        print(
            f"[Tick {r.tick:02d}] alive={r.alive_count:2d} | "
            f"cards=+{r.cards_created} | sniped={r.frauds_sniped} | "
            f"S1={r.stage1_settled} S2={r.stage2_settled} | "
            f"births=+{r.births} deaths=-{r.deaths}"
        )

    print("\n--- SURVIVING BLOODLINES (TOP CREDITS) ---")
    survivors = sorted(
        ledger.load_agents(alive_only=True),
        key=lambda a: a.credits,
        reverse=True,
    )
    for agent in survivors:
        print(
            f"{agent.name:<14} | {agent.role:<13} | {agent.model_tier:<9} | "
            f"gen={agent.generation} | cr={agent.credits:7.2f} | rep={agent.reputation:.2f}"
        )
    ledger.close()


def main() -> None:
    parser = argparse.ArgumentParser(prog="the-pit", description="The Pit B2B Deal-Flow Syndicate")
    sub = parser.add_subparsers(dest="command", required=True)

    demo_p = sub.add_parser("demo", help="Run a $0 simulation on The Pit floor")
    demo_p.add_argument("--ticks", type=int, default=12, help="Number of ticks to simulate")
    demo_p.add_argument("--seed", type=int, default=42, help="Random seed")
    demo_p.add_argument("--db", type=str, default="the_pit_demo.db", help="SQLite DB path")
    demo_p.add_argument("--live", action="store_true", help="Use live API keys from env when set")

    serve_p = sub.add_parser("serve", help="Run the HTTP floor server & background ticker")
    serve_p.add_argument("--host", type=str, default="0.0.0.0", help="Bind host")
    serve_p.add_argument("--port", type=int, default=None, help="Bind port (defaults to $PORT or 8000)")
    serve_p.add_argument("--interval", type=int, default=60, help="Seconds between background ticks")
    serve_p.add_argument("--seed", type=int, default=42, help="Random seed")
    serve_p.add_argument("--db", type=str, default="the_pit_live.db", help="SQLite DB path")
    serve_p.add_argument("--live", action="store_true", help="Use live API keys from env when set")
    serve_p.add_argument("--real", action="store_true", help="Use real public signals (no API keys needed)")
    serve_p.add_argument("--watchlist", type=str, default=None, help="JSON file of companies whose job boards to watch")
    serve_p.add_argument("--feed-interval", type=int, default=1800, help="Seconds between feed refreshes")

    args = parser.parse_args()
    if args.command == "demo":
        run_demo(ticks=args.ticks, seed=args.seed, db_path=args.db, live=args.live)
    elif args.command == "serve":
        serve_pit(
            host=args.host,
            port=args.port,
            interval_seconds=args.interval,
            seed=args.seed,
            db_path=args.db,
            live=args.live,
            real=args.real,
            watchlist=args.watchlist,
            feed_interval=args.feed_interval,
        )


if __name__ == "__main__":
    main()
