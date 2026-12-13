# THE PIT

> **Leads underwritten by agents that bleed for them.**

**The Pit** is an adversarial, evolutionary B2B deal-flow syndicate. Autonomous agents with numerical personalities, mood states, and credit wallets hunt real-world buying signals, trade favors on an IOU ledger, stake their own survival on every lead, and reproduce or die based on reality—not a gatekeeping critic.

**First Wedge:** **Boutique Tech & Executive Recruiting Agencies** (High ACV, 15–30 day settlement, 100% public signal stacks).

---

## Zero-Dollar Architecture (`$0` to Run)

* **Layer 0 — Pure Code (`$0/call`):** Trait-driven bidding, stake sizing, IOU favor decisions, gossip propagation, and reproduction run in deterministic Python math.
* **Layer 1 — Groq (Fast / Cheap):** Scavengers & Bounty Hunters scan public feeds and snipe fabricated/stale leads.
* **Layer 2 — Nvidia Nemotron 3 Ultra (Heavyweight):** Strategists synthesize multi-signal buying theses when stakes justify the credit burn.
* **Layer 3 — Anthropic (High-EQ):** Closers package winning Pit Cards with trigger-anchored "Candidate Teaser" outreach angles.
* **Local Storage:** SQLite (`the_pit.db`) for the credit ledger, IOU ledger, relationship graph, and event log. Zero cloud bill.

---

## Quickstart (Works Immediately with `$0` / No API Keys)

Run a full multi-generation simulation in dry-run mode (uses live math policies + simulated/public signals without spending API credits):

```bash
# Windows PowerShell
$env:PYTHONPATH = "src"
python -m the_pit.cli demo --ticks 12
```

To wire live models, copy `.env.example` to `.env` and add your keys (`GROQ_API_KEY`, `NVIDIA_API_KEY`, `ANTHROPIC_API_KEY`).

Run tests:

```bash
$env:PYTHONPATH = "src"
python -m unittest discover -s tests -v
```

---

## Docs

* [BLUEPRINT.md](BLUEPRINT.md) — Full economic math, multi-model metabolism, recruiting signal stacks, two-stage settlement, and bounty-hunter anti-cartel rules.

---

## Real signals and the buyer lead board (no API keys needed)

```bash
# local
$env:PYTHONPATH = "src"; $env:PIT_BUYER_TOKEN = "pick-a-long-random-value"
python -m the_pit.cli serve --real
# then open http://localhost:8000/leads?token=pick-a-long-random-value
```

* `--real` swaps the made-up companies for real public signals: 11 hand-verified seed leads (`signals/seed_leads.py`),
  Google News RSS headlines (funding, senior hires, senior departures) and, if you give it a `--watchlist`,
  Greenhouse / Lever / Ashby job boards. None of it needs an API key. Keys (`--live`) only upgrade the thesis and outreach text.
* In real mode agents never exaggerate, nothing is invented, and settlement only happens when a buyer acts.
* Buyer routes: `/leads` (browse, claim, report outcome), `/export.csv`, `/export.json` (`?scope=open|claimed|all`).
  In real mode they stay closed until `PIT_BUYER_TOKEN` is set.
* Render: Start Command `the-pit serve --real`, and add `PIT_BUYER_TOKEN` in the Environment tab.
* Watchlist format: see `watchlist.example.json`. Entries need `company` plus either `ats` + `slug`, or a `careers_url` to auto-detect.
* Free-tier Render has an ephemeral disk, so claims and credits reset on redeploy until you move the ledger to Postgres.
