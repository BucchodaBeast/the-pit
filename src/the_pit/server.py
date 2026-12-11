"""Zero-dependency HTTP server for Render Web Service ($0 tier)."""

from __future__ import annotations

import html
import json
import os
import threading
import time
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from the_pit.engine import PitEngine
from the_pit.ledger import PitLedger
from the_pit.router import ModelRouter


def create_app_state(
    db_path: str = "the_pit_live.db",
    seed: int = 42,
    live: bool = False,
) -> dict[str, Any]:
    """Initialize thread-safe ledger, engine, and lock."""
    ledger = PitLedger(db_path)
    router = ModelRouter(dry_run=not live)
    engine = PitEngine(ledger=ledger, router=router, seed=seed)
    engine.seed_population()
    return {
        "ledger": ledger,
        "engine": engine,
        "lock": threading.Lock(),
        "live": live,
    }


def _render_dashboard_html(state: dict[str, Any]) -> str:
    with state["lock"]:
        ledger: PitLedger = state["ledger"]
        engine: PitEngine = state["engine"]
        agents = sorted(
            ledger.load_agents(alive_only=True),
            key=lambda a: a.credits,
            reverse=True,
        )
        cards = list(reversed(ledger.load_cards()))[:15]
        tick = engine.tick_num
        mode = "LIVE" if state["live"] else "$0 DRY-RUN"

    agent_rows = "\n".join(
        f"<tr><td>{html.escape(a.name)}</td><td>{html.escape(a.role)}</td>"
        f"<td>{html.escape(a.model_tier)}</td><td>G{a.generation}</td>"
        f"<td>{a.credits:.2f}</td><td>{a.reputation:.2f}</td></tr>"
        for a in agents
    )
    card_rows = "\n".join(
        f"<tr><td>{html.escape(c.company)}</td><td>{html.escape(c.status)}</td>"
        f"<td>{c.total_stake:.2f}</td><td>{html.escape(c.thesis[:110])}</td></tr>"
        for c in cards
    )
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>THE PIT | Floor</title>
<style>
body{{background:#0b0d10;color:#e5e7eb;font-family:ui-monospace,monospace;max-width:960px;margin:2rem auto;padding:0 1rem}}
h1,h2{{color:#f59e0b;margin-bottom:.4rem}} table{{width:100%;border-collapse:collapse;margin-bottom:2rem}}
th,td{{border-bottom:1px solid #1f2937;padding:.5rem;text-align:left;font-size:.9rem}}
.badge{{background:#1f2937;color:#10b981;padding:.2rem .5rem;border-radius:4px;font-size:.8rem}}
a.btn{{display:inline-block;background:#f59e0b;color:#0b0d10;padding:.45rem .9rem;text-decoration:none;font-weight:700;border-radius:4px}}
</style></head><body>
<h1>THE PIT <span class="badge">{mode} | Tick {tick}</span></h1>
<p>Adversarial B2B Recruiting Syndicate &mdash; <a class="btn" href="/tick">Advance 1 Tick</a>
 &nbsp; <a style="color:#9ca3af" href="/floor">/floor (JSON)</a>
 &nbsp; <a style="color:#9ca3af" href="/cards">/cards (JSON)</a>
 &nbsp; <a style="color:#9ca3af" href="/health">/health</a></p>
<h2>Surviving Bloodlines</h2>
<table><tr><th>Agent</th><th>Role</th><th>Model</th><th>Gen</th><th>Credits</th><th>Rep</th></tr>{agent_rows}</table>
<h2>Recent Pit Cards</h2>
<table><tr><th>Company</th><th>Status</th><th>Stake</th><th>Thesis</th></tr>{card_rows}</table>
</body></html>"""


def dispatch_request(method: str, path: str, state: dict[str, Any]) -> tuple[int, str, bytes]:
    """Route an HTTP request and return (status_code, content_type, body_bytes)."""
    if method == "GET" and path == "/health":
        with state["lock"]:
            tick = state["engine"].tick_num
        return 200, "application/json", json.dumps({"status": "ok", "tick": tick}).encode("utf-8")

    if method == "GET" and path == "/floor":
        with state["lock"]:
            agents = sorted(
                state["ledger"].load_agents(alive_only=True),
                key=lambda a: a.credits,
                reverse=True,
            )
        payload = [
            {
                "agent_id": a.agent_id,
                "name": a.name,
                "role": a.role,
                "model_tier": a.model_tier,
                "generation": a.generation,
                "credits": a.credits,
                "reputation": a.reputation,
            }
            for a in agents
        ]
        return 200, "application/json", json.dumps(payload, indent=2).encode("utf-8")

    if method == "GET" and path == "/cards":
        with state["lock"]:
            cards = list(reversed(state["ledger"].load_cards()))[:50]
        payload = [
            {
                "card_id": c.card_id,
                "company": c.company,
                "status": c.status,
                "total_stake": c.total_stake,
                "scout_id": c.scout_id,
                "cosigner_ids": c.cosigner_ids,
                "thesis": c.thesis,
                "outreach_angle": c.outreach_angle,
            }
            for c in cards
        ]
        return 200, "application/json", json.dumps(payload, indent=2).encode("utf-8")

    if method in ("GET", "POST") and path == "/tick":
        with state["lock"]:
            report = state["engine"].step()
        return 200, "application/json", json.dumps(asdict(report), indent=2).encode("utf-8")

    if method == "GET" and path == "/":
        return 200, "text/html; charset=utf-8", _render_dashboard_html(state).encode("utf-8")

    return 404, "application/json", json.dumps({"error": "not_found"}).encode("utf-8")


def make_handler(state: dict[str, Any]) -> type[BaseHTTPRequestHandler]:
    """Build an HTTP request handler bound to shared Pit state."""

    class PitHandler(BaseHTTPRequestHandler):
        def _dispatch(self, method: str) -> None:
            code, ctype, body = dispatch_request(method, self.path, state)
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:  # noqa: N802
            self._dispatch("GET")

        def do_POST(self) -> None:  # noqa: N802
            self._dispatch("POST")

        def log_message(self, format: str, *args: Any) -> None:
            return

    return PitHandler


def serve_pit(
    host: str = "0.0.0.0",
    port: int | None = None,
    interval_seconds: int = 60,
    seed: int = 42,
    db_path: str = "the_pit_live.db",
    live: bool = False,
) -> None:
    """Start the HTTP server and background simulation ticker."""
    bind_port = port if port is not None else int(os.getenv("PORT", "8000"))
    state = create_app_state(db_path=db_path, seed=seed, live=live)

    def ticker_loop() -> None:
        while True:
            time.sleep(max(5, interval_seconds))
            with state["lock"]:
                state["engine"].step()

    t = threading.Thread(target=ticker_loop, daemon=True)
    t.start()

    server = ThreadingHTTPServer((host, bind_port), make_handler(state))
    print(f"THE PIT floor listening on http://{host}:{bind_port} (interval={interval_seconds}s)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        state["ledger"].close()
