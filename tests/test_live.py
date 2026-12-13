"""Offline tests for live feeds, real-mode settlement, and the buyer board."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

from the_pit import buyer
from the_pit.engine import PitEngine
from the_pit.ledger import PitLedger
from the_pit.models import Signal
from the_pit.router import ModelRouter
from the_pit.server import _run_tick, create_app_state, dispatch_request
from the_pit.signals.live_feeds import (
    LiveFeed,
    collect_news_signals,
    discover_ats,
    fetch_jobs,
    overload_signal,
    parse_news_title,
    seed_signals,
)

NOW = datetime(2026, 12, 11, 20, 0, tzinfo=timezone.utc)

RSS = b"""<?xml version="1.0"?><rss><channel>
<item><title>Conduct raises $100M Series B - TheSaaSNews</title><link>https://example.com/a</link>
<pubDate>Thu, 10 Dec 2026 09:00:00 GMT</pubDate><source>TheSaaSNews</source></item>
<item><title>Stacks COO Jane Doe steps down after two-year tenure - FinTech Futures</title><link>https://example.com/b</link>
<pubDate>Tue, 01 Dec 2026 09:00:00 GMT</pubDate><source>FinTech Futures</source></item>
<item><title>How startups raise money in 2026 - Blog</title><link>https://example.com/c</link>
<pubDate>Thu, 10 Dec 2026 09:00:00 GMT</pubDate><source>Blog</source></item>
<item><title>Old Co raises $5M Seed - Wire</title><link>https://example.com/d</link>
<pubDate>Mon, 01 Jan 2024 09:00:00 GMT</pubDate><source>Wire</source></item>
</channel></rss>"""


def fake_fetch(url: str) -> bytes | None:
    if "news.google.com" in url:
        return RSS
    return None


class TestHeadlines(unittest.TestCase):
    def test_funding_appointment_departure(self) -> None:
        self.assertEqual(parse_news_title("Brain Co. Raises $150M Series B")["company"], "Brain Co.")
        appoint = parse_news_title("Acme hires Jane Doe as VP of Sales")
        self.assertEqual(appoint["signal_type"], "mandate")
        self.assertNotIn("Jane", appoint["summary"])  # no personal names in summaries
        self.assertEqual(parse_news_title("Stacks COO Jane Doe steps down")["signal_type"], "bleed")

    def test_descriptors_are_stripped_from_company_names(self) -> None:
        self.assertEqual(parse_news_title("Warsaw-Based Viktor Raises $100M Series B")["company"], "Viktor")
        self.assertEqual(parse_news_title("AI startup Viktor raises $100m Series B")["company"], "Viktor")
        self.assertEqual(parse_news_title("Fintech Labs raises $5M Seed")["company"], "Fintech Labs")

    def test_unparseable_headlines_are_skipped(self) -> None:
        self.assertIsNone(parse_news_title("How startups raise money in 2026"))
        self.assertIsNone(parse_news_title("Why this startup is hot"))

    def test_rss_collection_dates_and_staleness(self) -> None:
        sigs = {s.company: s for s in collect_news_signals(["q"], fake_fetch, NOW)}
        self.assertEqual(set(sigs), {"Conduct", "Stacks", "Old Co"})
        self.assertTrue(sigs["Conduct"].verified_objective)
        self.assertFalse(sigs["Old Co"].verified_objective)  # 2024 news is not fresh
        self.assertLess(sigs["Conduct"].fresh_hours, 48)
        again = {s.company: s for s in collect_news_signals(["q"], fake_fetch, NOW)}
        self.assertEqual(sigs["Conduct"].signal_id, again["Conduct"].signal_id)  # stable ids


class TestJobBoards(unittest.TestCase):
    def jobs(self, titles: list[str]) -> list[dict]:
        return [{"title": t, "posted": NOW, "url": ""} for t in titles]

    def test_overload_needs_three_senior_roles_and_no_recruiter(self) -> None:
        senior = ["Senior Backend Engineer", "Staff ML Engineer", "Director of Sales", "Designer"]
        sig = overload_signal("Acme", "greenhouse", "acme", self.jobs(senior), NOW)
        self.assertIsNotNone(sig)
        self.assertEqual(sig.role_count, 3)
        self.assertIsNone(overload_signal("Acme", "greenhouse", "acme", self.jobs(senior + ["Technical Recruiter"]), NOW))
        self.assertIsNone(overload_signal("Acme", "greenhouse", "acme", self.jobs(senior[:2]), NOW))

    def test_fetch_jobs_parses_each_ats(self) -> None:
        gh = json.dumps({"jobs": [{"title": "Staff Engineer", "updated_at": "2026-12-01T10:00:00Z", "absolute_url": "u"}]}).encode()
        lever = json.dumps([{"text": "Head of Sales", "createdAt": 1796000000000, "hostedUrl": "u"}]).encode()
        ashby = json.dumps({"jobs": [{"title": "Principal PM", "publishedAt": "2026-12-02T00:00:00Z", "jobUrl": "u"}]}).encode()
        self.assertEqual(fetch_jobs("greenhouse", "x", lambda u: gh)[0]["title"], "Staff Engineer")
        self.assertEqual(fetch_jobs("lever", "x", lambda u: lever)[0]["title"], "Head of Sales")
        self.assertEqual(fetch_jobs("ashby", "x", lambda u: ashby)[0]["title"], "Principal PM")
        self.assertIsNone(fetch_jobs("greenhouse", "x", lambda u: None))
        self.assertIsNone(fetch_jobs("greenhouse", "x", lambda u: b"not json"))

    def test_discover_ats(self) -> None:
        self.assertEqual(discover_ats('<a href="https://boards.greenhouse.io/acme">x</a>'), ("greenhouse", "acme"))
        self.assertEqual(discover_ats('<a href="https://jobs.lever.co/beta">x</a>'), ("lever", "beta"))
        self.assertIsNone(discover_ats("<html>no board here</html>"))


class TestLiveFeed(unittest.TestCase):
    def test_seeds_are_fresh_and_verified(self) -> None:
        seeds = seed_signals(NOW)
        self.assertEqual(len(seeds), 11)
        self.assertTrue(all(s.verified_objective for s in seeds))
        self.assertTrue(all(s.source_url.startswith("https://") for s in seeds))

    def test_poll_dedupes_batches_and_drops_stale(self) -> None:
        feed = LiveFeed(fetch=fake_fetch, clock=lambda: NOW.timestamp(), sleep=lambda s: None, batch_size=5, include_seeds=True)
        first = feed.poll()
        self.assertEqual(len(first), 5)
        drained = list(first)
        while True:
            more = feed.poll()
            if not more:
                break
            drained += more
        ids = [s.signal_id for s in drained]
        self.assertEqual(len(ids), len(set(ids)))  # never the same signal twice
        self.assertNotIn("Old Co", {s.company for s in drained})  # stale dropped
        self.assertEqual(feed.stats["dropped_stale"], 1)
        self.assertEqual(feed.poll(force=True), [])  # nothing new on a second refresh

    def test_known_ids_survive_restart(self) -> None:
        known = {s.signal_id for s in seed_signals(NOW)}
        feed = LiveFeed(fetch=lambda u: None, clock=lambda: NOW.timestamp(), known_ids=known)
        self.assertEqual(feed.poll(), [])


class TestRealMode(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.ledger = PitLedger(Path(self.tmp.name) / "real.db")
        self.engine = PitEngine(self.ledger, ModelRouter(dry_run=True), seed=5, real_mode=True)
        self.engine.seed_population()

    def tearDown(self) -> None:
        self.ledger.close()
        self.tmp.cleanup()

    def sig(self, n: int) -> Signal:
        return Signal(f"real-{n}", f"Company{n}", "mandate", "Raised a Series B", "https://example.com", 5.0, 4, True)

    def test_no_signals_means_no_invented_cards(self) -> None:
        for _ in range(5):
            self.engine.step()
        self.assertEqual(self.ledger.load_cards(), [])

    def test_cards_never_fabricated_and_not_duplicated(self) -> None:
        for n in range(8):
            self.engine.step([self.sig(n)])
        cards = self.ledger.load_cards()
        self.assertGreater(len(cards), 0)
        self.assertFalse(any(c.is_fabricated for c in cards))
        self.engine.step([self.sig(0)])
        ids = [sid for c in self.ledger.load_cards() for sid in c.signal_ids]
        self.assertEqual(len(ids), len(set(ids)))

    def test_buyer_claim_and_outcome_pay_agents(self) -> None:
        for n in range(8):
            self.engine.step([self.sig(n)])
        card = self.ledger.load_cards(status="open")[0]
        backer = card.scout_id
        before = next(a for a in self.ledger.load_agents() if a.agent_id == backer).credits
        self.assertEqual(self.engine.buyer_claim(card.card_id, "Ana", "ana@example.com"), "ok")
        self.assertEqual(self.engine.buyer_claim(card.card_id, "Bob", "bob@example.com"), "unavailable")
        mid = next(a for a in self.ledger.load_agents() if a.agent_id == backer).credits
        self.assertGreater(mid, before)
        self.assertEqual(self.engine.buyer_outcome(card.card_id, True), "ok")
        after = next(a for a in self.ledger.load_agents() if a.agent_id == backer).credits
        self.assertGreater(after, mid)
        self.assertEqual(self.engine.buyer_outcome(card.card_id, True), "unavailable")

    def test_lost_outcome_expires_card(self) -> None:
        for n in range(8):
            self.engine.step([self.sig(n)])
        card = self.ledger.load_cards(status="open")[0]
        self.engine.buyer_claim(card.card_id, "Ana", "ana@example.com")
        self.engine.buyer_outcome(card.card_id, False)
        self.assertEqual(self.ledger.load_cards(status="expired")[0].card_id, card.card_id)


class TestRealModeEconomy(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.ledger = PitLedger(Path(self.tmp.name) / "eco.db")
        self.engine = PitEngine(self.ledger, ModelRouter(dry_run=True, cost_scale=0.1), seed=5, real_mode=True)
        self.engine.seed_population()

    def tearDown(self) -> None:
        self.ledger.close()
        self.tmp.cleanup()

    def sig(self, sid: str, company: str, kind: str = "mandate") -> Signal:
        return Signal(sid, company, kind, f"{kind} signal for {company}", "https://example.com", 5.0, 4, True)

    def test_same_company_signals_stack_on_one_card(self) -> None:
        for _ in range(6):
            self.engine.step([self.sig("a1", "Viktor")])
            if self.ledger.load_cards():
                break
        self.engine.step([self.sig("a2", "VIKTOR", "bleed"), self.sig("a3", "Viktor.", "mandate")])
        cards = [c for c in self.ledger.load_cards() if c.company.lower().startswith("viktor")]
        self.assertEqual(len(cards), 1)
        self.assertEqual(set(cards[0].signal_ids), {"a1", "a2", "a3"})

    def test_agents_survive_many_quick_ticks(self) -> None:
        for n in range(40):
            self.engine.step([self.sig(f"s{n}", f"Company{n}")])
        agents = self.ledger.load_agents()
        self.assertTrue(all(a.alive for a in agents))
        self.assertGreater(min(a.credits for a in agents), 15.0)

    def test_real_server_state_uses_soft_metabolism(self) -> None:
        state = create_app_state(db_path=str(Path(self.tmp.name) / "srv.db"), real=True)
        try:
            self.assertEqual(state["engine"].router.cost_scale, 0.1)
        finally:
            state["ledger"].close()


class TestBuyerBoard(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.state = create_app_state(db_path=str(Path(self.tmp.name) / "b.db"), seed=5, real=True)
        self.state["feed"] = LiveFeed(fetch=lambda u: None, clock=lambda: NOW.timestamp(), sleep=lambda s: None)
        for _ in range(4):
            _run_tick(self.state)

    def tearDown(self) -> None:
        self.state["ledger"].close()
        self.tmp.cleanup()

    def test_real_mode_is_closed_without_token(self) -> None:
        with mock.patch.dict(os.environ, {"PIT_BUYER_TOKEN": ""}):
            code, _, _ = dispatch_request("GET", "/leads", self.state)
        self.assertEqual(code, 403)

    def test_token_gates_every_buyer_route(self) -> None:
        with mock.patch.dict(os.environ, {"PIT_BUYER_TOKEN": "s3cret"}):
            for method, path in (("GET", "/leads"), ("GET", "/export.csv"), ("POST", "/claim")):
                self.assertEqual(dispatch_request(method, path, self.state)[0], 403)
                self.assertEqual(dispatch_request(method, path + "?token=wrong", self.state)[0], 403)

    def test_full_buyer_flow(self) -> None:
        with mock.patch.dict(os.environ, {"PIT_BUYER_TOKEN": "s3cret"}):
            code, ctype, body = dispatch_request("GET", "/leads?token=s3cret", self.state)
            self.assertEqual(code, 200)
            page = body.decode()
            self.assertIn("text/html", ctype)
            self.assertNotIn("Simulation data", page)
            card_id = json.loads(dispatch_request("GET", "/export.json?token=s3cret", self.state)[2])[0]["card_id"]

            form = f"token=s3cret&card_id={card_id}&buyer_name=Ana&buyer_contact=ana%40example.com".encode()
            self.assertEqual(dispatch_request("POST", "/claim", self.state, form)[0], 200)
            self.assertEqual(dispatch_request("POST", "/claim", self.state, form)[0], 409)

            csv_text = dispatch_request("GET", "/export.csv?scope=claimed&token=s3cret", self.state)[2].decode()
            self.assertIn("ana@example.com", csv_text)
            self.assertIn(card_id, csv_text)

            out = f"token=s3cret&card_id={card_id}&result=won".encode()
            self.assertEqual(dispatch_request("POST", "/outcome", self.state, out)[0], 200)

    def test_claim_requires_name_and_contact(self) -> None:
        with mock.patch.dict(os.environ, {"PIT_BUYER_TOKEN": "s3cret"}):
            code, _, _ = dispatch_request("POST", "/claim", self.state, b"token=s3cret&card_id=x")
        self.assertEqual(code, 400)

    def test_csv_injection_is_neutralised_and_html_escaped(self) -> None:
        self.assertEqual(buyer._csv_cell("=HYPERLINK(1)"), "'=HYPERLINK(1)")
        self.assertEqual(buyer._safe_url("javascript:alert(1)"), "")
        lead = {"card_id": "c", "company": "<script>x</script>", "status": "open", "stake": 1.0, "backers": ["A"],
                "thesis": "", "outreach_angle": "", "claim": None,
                "signals": [{"type": "mandate", "summary": "<b>hi</b>", "source_url": "", "age_hours": 3.0}]}
        page = buyer.render_leads([lead], "open", "", True)
        self.assertNotIn("<script>x", page)
        self.assertIn("&lt;script&gt;", page)

    def test_simulation_mode_shows_banner_and_is_open(self) -> None:
        sim = create_app_state(db_path=str(Path(self.tmp.name) / "sim.db"), seed=3)
        try:
            for _ in range(3):
                _run_tick(sim)
            code, _, body = dispatch_request("GET", "/leads", sim)
            self.assertEqual(code, 200)
            self.assertIn("Simulation data", body.decode())
        finally:
            sim["ledger"].close()


if __name__ == "__main__":
    unittest.main()
