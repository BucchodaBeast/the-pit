"""Unit tests for The Pit economy, bounty sniping, settlement, and genetics."""

from __future__ import annotations

import random
import tempfile
import unittest
from pathlib import Path

from the_pit.config import EconomyConfig
from the_pit.engine import PitEngine
from the_pit.ledger import PitLedger
from the_pit.models import Agent, Mood, Signal, Traits
from the_pit.policy import compute_stake_amount, crossover_and_mutate, should_grant_favor
from the_pit.router import ModelRouter


class TestPitEconomy(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "test_pit.db"
        self.ledger = PitLedger(self.db_path)
        self.router = ModelRouter(dry_run=True)

    def tearDown(self) -> None:
        self.ledger.close()
        self.tmpdir.cleanup()

    def test_layer0_stake_respects_wallet_cap(self) -> None:
        agent = Agent(
            agent_id="a1",
            name="Vex",
            role="scout",
            specialty="funding",
            model_tier="groq",
            credits=100.0,
            traits=Traits(risk_appetite=1.0),
            mood=Mood(energy=1.0, confidence=1.0, stress=0.0),
        )
        stake = compute_stake_amount(agent, signal_strength=1.0)
        self.assertGreaterEqual(stake, 2.0)
        self.assertLessEqual(stake, 40.0)

    def test_favor_granted_with_high_trust_and_generosity(self) -> None:
        granter = Agent(
            agent_id="g1",
            name="Marrow",
            role="strategist",
            specialty="thesis",
            model_tier="nvidia",
            credits=100.0,
            traits=Traits(generosity=0.9, sociability=0.8),
            mood=Mood(stress=0.1),
        )
        self.assertTrue(should_grant_favor(granter, trust_score=0.8, amount=8.0))

    def test_crossover_keeps_traits_in_bounds(self) -> None:
        p1 = Agent("p1", "A", "scout", "x", "groq", 220.0, traits=Traits(risk_appetite=0.95, honesty=0.9))
        p2 = Agent("p2", "B", "closer", "y", "anthropic", 220.0, traits=Traits(risk_appetite=0.1, honesty=0.2))
        rng = random.Random(7)
        child_traits = crossover_and_mutate(p1, p2, rng, sigma=0.15)
        for val in child_traits.to_dict().values():
            self.assertGreaterEqual(val, 0.0)
            self.assertLessEqual(val, 1.0)

    def test_bounty_hunter_snipes_fabricated_signal(self) -> None:
        engine = PitEngine(self.ledger, self.router, seed=11)
        engine.seed_population()
        bad_signal = Signal(
            signal_id="bad-1",
            company="FakeCorp",
            signal_type="overload",
            summary="Stale single role from 6 months ago",
            source_url="https://example.com",
            fresh_hours=240.0,
            role_count=1,
            verified_objective=False,
        )
        report = engine.step(signals=[bad_signal])
        self.assertEqual(report.cards_created, 1)
        self.assertEqual(report.frauds_sniped, 1)
        cards = self.ledger.load_cards(status="audited_fraud")
        self.assertEqual(len(cards), 1)

    def test_multi_tick_simulation_runs_cleanly(self) -> None:
        cfg = EconomyConfig(reproduction_threshold=150.0, reproduction_endowment=50.0)
        engine = PitEngine(self.ledger, self.router, config=cfg, seed=42)
        engine.seed_population()
        for _ in range(10):
            report = engine.step()
        self.assertGreater(report.alive_count, 0)
        self.assertGreater(len(self.ledger.load_cards()), 0)

    def test_http_server_health_and_tick(self) -> None:
        import json
        from the_pit.server import create_app_state, dispatch_request

        state = create_app_state(db_path=str(Path(self.tmpdir.name) / "srv.db"), seed=42)
        try:
            code, _, body = dispatch_request("GET", "/health", state)
            self.assertEqual(code, 200)
            self.assertEqual(json.loads(body.decode("utf-8"))["status"], "ok")

            code, _, body = dispatch_request("POST", "/tick", state)
            self.assertEqual(code, 200)
            self.assertEqual(json.loads(body.decode("utf-8"))["tick"], 1)

            code, ctype, _ = dispatch_request("GET", "/", state)
            self.assertEqual(code, 200)
            self.assertIn("text/html", ctype)
        finally:
            state["ledger"].close()


if __name__ == "__main__":
    unittest.main()
