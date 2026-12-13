"""Buyer-facing lead board: browse, claim, report outcomes, export.

Access: when PIT_BUYER_TOKEN is set, every buyer route needs ?token=<value>.
In real mode (live company data and buyer contact details) the routes stay
closed until a token is configured. In the dry-run simulation they are open,
because every company there is fictional.
"""

from __future__ import annotations

import csv
import hmac
import html
import io
import json
import os
from datetime import datetime, timezone
from typing import Any
from urllib.parse import quote, urlsplit

TYPE_LABEL = {
    "mandate": "Fresh funding or new leader",
    "overload": "Hiring overload",
    "bleed": "Senior departure",
}
STATUS_LABEL = {
    "open": "Open",
    "stage1_settled": "Claimed",
    "stage2_settled": "Search confirmed",
    "expired": "Closed",
}


# --------------------------------------------------------------------------
# Access
# --------------------------------------------------------------------------

def check_access(state: dict[str, Any], token: str | None) -> tuple[bool, str]:
    """Return (allowed, message). The message explains a refusal."""
    expected = os.getenv("PIT_BUYER_TOKEN", "")
    if not expected:
        if state.get("real"):
            return False, "Buyer access is closed. Set PIT_BUYER_TOKEN in the environment, then open /leads?token=<value>."
        return True, ""
    if token and hmac.compare_digest(token, expected):
        return True, ""
    return False, "This page needs a valid access token: /leads?token=<value>."


# --------------------------------------------------------------------------
# Data
# --------------------------------------------------------------------------

def _age_label(hours: float) -> str:
    if hours < 1:
        return "under an hour old"
    if hours < 48:
        return f"{int(hours)}h old"
    days = int(hours // 24)
    if days < 14:
        return f"{days} days old"
    return f"{days // 7} weeks old"


def _safe_url(url: str) -> str:
    return url if urlsplit(url).scheme in ("http", "https") else ""


def build_leads(state: dict[str, Any], view: str = "open") -> list[dict[str, Any]]:
    """Cards a buyer can act on, newest first, with their evidence attached."""
    ledger = state["ledger"]
    names = {a.agent_id: a.name for a in ledger.load_agents()}
    now = datetime.now(timezone.utc)
    leads: list[dict[str, Any]] = []
    for card in reversed(ledger.load_cards()):
        if card.is_fabricated or card.status == "audited_fraud":
            continue
        if state.get("real") and any(sid.startswith("sim-") for sid in card.signal_ids):
            continue  # never show leftover simulation cards as real leads
        claim = ledger.get_claim(card.card_id)
        if view == "open" and card.status != "open":
            continue
        if view == "claimed" and claim is None:
            continue
        signals = []
        for row in ledger.load_signal_rows(card.signal_ids):
            try:
                detected = datetime.fromisoformat(row["detected_at"])
                since = max(0.0, (now - detected).total_seconds() / 3600.0)
            except ValueError:
                since = 0.0
            signals.append(
                {
                    "type": row["signal_type"],
                    "summary": row["summary"],
                    "source_url": _safe_url(row["source_url"]),
                    "age_hours": round(row["fresh_hours"] + since, 1),
                }
            )
        leads.append(
            {
                "card_id": card.card_id,
                "company": card.company,
                "status": card.status,
                "stake": card.total_stake,
                "backers": [names.get(a, a) for a in card.stakes_by_agent],
                "thesis": card.thesis,
                "outreach_angle": card.outreach_angle,
                "signals": signals,
                "claim": claim,
            }
        )
    return leads


def _csv_cell(value: Any) -> str:
    text = str(value if value is not None else "")
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


def leads_csv(leads: list[dict[str, Any]]) -> str:
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(
        ["card_id", "company", "signal_types", "signals", "source_urls", "status", "stake_credits",
         "claimed_by", "buyer_contact", "claimed_at", "outcome", "thesis", "outreach_angle"]
    )
    for lead in leads:
        claim = lead["claim"] or {}
        writer.writerow(
            [
                _csv_cell(v)
                for v in (
                    lead["card_id"],
                    lead["company"],
                    "; ".join(TYPE_LABEL.get(s["type"], s["type"]) for s in lead["signals"]),
                    " | ".join(s["summary"] for s in lead["signals"]),
                    " | ".join(s["source_url"] for s in lead["signals"]),
                    STATUS_LABEL.get(lead["status"], lead["status"]),
                    lead["stake"],
                    claim.get("buyer_name", ""),
                    claim.get("buyer_contact", ""),
                    claim.get("claimed_at", ""),
                    claim.get("outcome") or "",
                    lead["thesis"],
                    lead["outreach_angle"],
                )
            ]
        )
    return out.getvalue()


def leads_json(leads: list[dict[str, Any]]) -> str:
    return json.dumps(leads, indent=2)


# --------------------------------------------------------------------------
# Actions
# --------------------------------------------------------------------------

def _field(form: dict[str, list[str]], key: str, limit: int) -> str:
    return (form.get(key) or [""])[0].strip()[:limit]


def handle_claim(state: dict[str, Any], form: dict[str, list[str]]) -> tuple[int, str]:
    name = _field(form, "buyer_name", 80)
    contact = _field(form, "buyer_contact", 120)
    card_id = _field(form, "card_id", 40)
    if not name or not contact:
        return 400, "Add your name and a contact email so the lead is yours to follow up."
    with state["lock"]:
        result = state["engine"].buyer_claim(card_id, name, contact)
    messages = {
        "ok": (200, "Lead claimed. It now appears under Claimed, and you can export it."),
        "already_claimed": (409, "Someone has already claimed this lead."),
        "unavailable": (409, "This lead is no longer open."),
        "not_found": (404, "We could not find that lead."),
    }
    return messages[result]


def handle_outcome(state: dict[str, Any], form: dict[str, list[str]]) -> tuple[int, str]:
    card_id = _field(form, "card_id", 40)
    result = _field(form, "result", 10)
    if result not in ("won", "lost"):
        return 400, "Choose whether a search started."
    with state["lock"]:
        status = state["engine"].buyer_outcome(card_id, result == "won")
    messages = {
        "ok": (200, "Thanks. Your answer settles what the agents behind this lead earn."),
        "unavailable": (409, "An outcome is already recorded, or the lead has not been claimed."),
        "not_found": (404, "We could not find that lead."),
    }
    return messages[status]


# --------------------------------------------------------------------------
# HTML
# --------------------------------------------------------------------------

_CSS = """
:root{--bg:#0b0d10;--panel:#12161b;--line:#222a33;--text:#e6e8eb;--muted:#9aa4b0;--accent:#f59e0b;--ok:#34d399}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--text);font:16px/1.55 system-ui,-apple-system,"Segoe UI",sans-serif}
main{max-width:880px;margin:0 auto;padding:2rem 1rem 4rem}
h1{font-size:1.6rem;margin:0 0 .25rem}
.sub{color:var(--muted);margin:0 0 1.5rem;max-width:60ch}
.banner{border:1px solid var(--accent);color:var(--accent);padding:.6rem .8rem;border-radius:6px;margin-bottom:1.25rem;font-size:.92rem}
nav{display:flex;gap:1.25rem;border-bottom:1px solid var(--line);margin-bottom:.5rem}
nav a{color:var(--muted);text-decoration:none;padding:.5rem 0;border-bottom:2px solid transparent}
nav a[aria-current=page]{color:var(--text);border-bottom-color:var(--accent)}
nav .grow{flex:1}
nav .tools a{font-size:.9rem}
.lead{padding:1.25rem 0;border-bottom:1px solid var(--line)}
.lead h2{font-size:1.2rem;margin:0 0 .15rem}
.kind{color:var(--accent);font-size:.9rem;margin:0 0 .4rem}
.lead p{margin:.2rem 0;max-width:70ch}
.meta{color:var(--muted);font:.85rem ui-monospace,SFMono-Regular,Menlo,monospace;margin-top:.5rem}
.meta a{color:var(--muted)}
.status{color:var(--ok);font-size:.9rem}
details{margin-top:.75rem}
summary{cursor:pointer;color:var(--text);display:inline-block;padding:.35rem .8rem;border:1px solid var(--line);border-radius:6px}
form{display:grid;gap:.5rem;margin-top:.6rem;max-width:420px}
label{display:grid;gap:.2rem;color:var(--muted);font-size:.9rem}
input{background:var(--panel);border:1px solid var(--line);color:var(--text);padding:.5rem .6rem;border-radius:6px;font:inherit}
button{background:var(--accent);color:#0b0d10;border:0;padding:.55rem .9rem;border-radius:6px;font:inherit;font-weight:700;cursor:pointer}
button.quiet{background:var(--panel);color:var(--text);border:1px solid var(--line);font-weight:500}
.row{display:flex;gap:.5rem;flex-wrap:wrap}
.empty{padding:2rem 0;color:var(--muted)}
a:focus-visible,button:focus-visible,summary:focus-visible,input:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
@media (prefers-reduced-motion:reduce){*{transition:none!important;animation:none!important}}
"""


def _page(title: str, body: str, refresh_to: str = "") -> str:
    meta = f'<meta http-equiv="refresh" content="2;url={html.escape(refresh_to)}">' if refresh_to else ""
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"{meta}<title>{html.escape(title)}</title><style>{_CSS}</style></head><body><main>{body}</main></body></html>"
    )


def render_message(message: str, back_url: str, ok: bool, back_label: str = "Back to the lead board") -> str:
    body = (
        f'<h1>{"Done" if ok else "That did not work"}</h1><p class="sub">{html.escape(message)}</p>'
        f'<p><a style="color:var(--accent)" href="{html.escape(back_url)}">{html.escape(back_label)}</a></p>'
    )
    return _page("The Pit | Lead board", body, refresh_to=back_url if ok else "")


def render_leads(leads: list[dict[str, Any]], view: str, token: str, real: bool) -> str:
    tq = f"&token={quote(token)}" if token else ""
    tf = f'<input type="hidden" name="token" value="{html.escape(token)}">' if token else ""
    esc = html.escape

    def tab(key: str, label: str) -> str:
        cur = ' aria-current="page"' if key == view else ""
        return f'<a href="/leads?view={key}{tq}"{cur}>{label}</a>'

    blocks: list[str] = []
    for lead in leads:
        claim = lead["claim"]
        kinds = ", ".join(dict.fromkeys(TYPE_LABEL.get(s["type"], s["type"]) for s in lead["signals"])) or "Signal"
        evidence = "".join(
            f'<p>{esc(s["summary"])}</p><p class="meta">{_age_label(s["age_hours"])}'
            + (f' &middot; <a href="{esc(s["source_url"])}" rel="noopener noreferrer" target="_blank">{esc(urlsplit(s["source_url"]).netloc)}</a>' if s["source_url"] else "")
            + "</p>"
            for s in lead["signals"]
        )
        action = ""
        if lead["status"] == "open":
            action = (
                f'<details><summary>Claim this lead</summary><form method="post" action="/claim">'
                f'<input type="hidden" name="card_id" value="{esc(lead["card_id"])}">{tf}'
                '<label>Your name<input name="buyer_name" required maxlength="80" autocomplete="name"></label>'
                '<label>Contact email<input name="buyer_contact" type="email" required maxlength="120" autocomplete="email"></label>'
                '<button type="submit">Claim lead</button></form></details>'
            )
        elif claim:
            line = f'<p class="status">Claimed by {esc(claim["buyer_name"])}</p>'
            if lead["status"] == "stage1_settled" and not claim.get("outcome"):
                line += (
                    '<p class="meta">Did a search start? The agents behind this lead are paid on your answer.</p>'
                    f'<form method="post" action="/outcome" class="row" style="display:flex">'
                    f'<input type="hidden" name="card_id" value="{esc(lead["card_id"])}">{tf}'
                    '<button name="result" value="won" type="submit">A search started</button>'
                    '<button class="quiet" name="result" value="lost" type="submit">No search</button></form>'
                )
            elif claim.get("outcome"):
                line += f'<p class="meta">Outcome reported: {"search started" if claim["outcome"] == "won" else "no search"}</p>'
            action = line
        backers = ", ".join(lead["backers"])
        blocks.append(
            f'<article class="lead"><h2>{esc(lead["company"])}</h2><p class="kind">{esc(kinds)}</p>'
            f"{evidence}"
            f'<p class="meta">Backed by {esc(backers)} with {lead["stake"]:.1f} credits at stake</p>{action}</article>'
        )

    empty = '<p class="empty">No leads here yet. New ones appear as the feeds find them.</p>'
    banner = (
        ""
        if real
        else '<p class="banner">Simulation data. Every company on this board is fictional; start the server with --real to see real leads.</p>'
    )
    export = f'<span class="tools"><a href="/export.csv?scope={view}{tq}">Download CSV</a> &nbsp; <a href="/export.json?scope={view}{tq}">JSON</a></span>'
    body = (
        "<h1>Lead board</h1>"
        '<p class="sub">Companies showing a hiring trigger right now, each backed by agents who lose credits if the signal is wrong.</p>'
        f'{banner}<nav>{tab("open", "Open")}{tab("claimed", "Claimed")}{tab("all", "All")}<span class="grow"></span>{export}</nav>'
        f'{"".join(blocks) or empty}'
    )
    return _page("The Pit | Lead board", body)
