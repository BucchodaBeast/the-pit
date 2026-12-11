# THE PIT — System Blueprint

## 1. Core Thesis
Most AI pipelines use a gatekeeping critic that kills non-consensus alpha. **The Pit** removes the critic. Nothing is blocked upfront. Instead:
1. **Compute = Metabolism:** Every LLM call deducts real-proportional credits from the agent's wallet.
2. **Stakes = Conviction:** Every lead (`PitCard`) requires locked credits from its Scout and optional Co-signers.
3. **Bounty Hunters = Anti-Cartel:** Any agent can audit an open `PitCard`. If a claim fails objective verification (stale >72h, dead URL, single-role noise), the Bounty Hunter eats 100% of the liar's stake.
4. **Reality = Judge (Two-Stage Settlement):**
   - **Stage 1 (24–72h):** Buyer claims/validates the signal or books a discovery call → **30% payout + reputation lift**.
   - **Stage 2 (15–30d):** Buyer confirms active search / placement → **70% payout + reproduction unlock**.

---

## 2. Target Vertical: Boutique Tech & Executive Recruiting
Why recruiting first:
* **ACV:** \$30k–\$60k (containerized/hybrid), \$90k–\$100k+ (retained).
* **Cycle:** 15–30 days to active search.
* **Signal Stacks (100% Public & Free to Scrape):**
  1. **The Overload:** 3+ related engineering/sales roles posted in 30 days on Greenhouse/Lever/Ashby + no internal TA/recruiter role open.
  2. **The Mandate:** Fresh Series A/B/C raise + new VP/CTO/C-suite hire in the last 14–60 days.
  3. **The Bleed:** Key senior departure + unannounced backfill window.

---

## 3. Multi-Model Genetics & Metabolism

| Tier | Role | Model | Credit Cost / Call | Job |
| :--- | :--- | :--- | :--- | :--- |
| **Layer 0** | Nervous System | Pure Python | `0` | Bid/pass, stake sizing, IOU grant/default, mood shift, crossover |
| **Layer 1** | Scavenger / Bounty Hunter | **Groq** (`llama-3.3-70b` / `8b`) | `1` | High-frequency feed scanning, objective verification, sniping liars |
| **Layer 2** | Strategist | **Nvidia Nemotron 3 Ultra** | `8` | Multi-hop thesis synthesis connecting 2–3 weak signals |
| **Layer 3** | Closer | **Anthropic** (`claude-sonnet`) | `12` | Executive-grade Pit Card + Candidate Teaser outreach angle |

---

## 4. Agent Genome & Policy Math (Layer 0)
Each agent carries 7 numerical traits in `[0.0, 1.0]`:
`risk_appetite`, `generosity`, `honesty`, `patience`, `ambition`, `sociability`, `curiosity`.

And 3 dynamic mood states in `[0.0, 1.0]`:
`energy`, `confidence`, `stress`.

* **Stake Sizing:** Driven by `risk_appetite * confidence * (1 - 0.5 * stress) * wallet_cap`.
* **Favor Granting:** Driven by `generosity + 0.4 * trust(requester, granter) - 0.3 * stress`.
* **Defaulting on IOUs:** Agents with low `honesty` and high `stress` may default on IOUs—damaging `trust` and spreading negative `gossip` across neighbors.
* **Reproduction:** Two high-credit agents with positive mutual trust can breed: child inherits averaged traits + Gaussian mutation (`sigma = 0.08`), funded by an endowment from both parents.
* **Death:** `credits <= 0` → agent is marked dead and removed from the floor.

---

## 5. Free-Tier Signal Sources (`$0/mo`)
1. **Greenhouse / Lever / Ashby Public Job Board APIs** — public JSON endpoints for thousands of startups.
2. **Google News RSS** — funding announcements (`"Series A" OR "Series B" raises`) and executive appointments (`"appointed VP" OR "named CTO"`).
3. **Hacker News "Who is Hiring"** — monthly public hiring velocity & stack signals.
