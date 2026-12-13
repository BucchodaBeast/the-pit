"""Core simulation loop for The Pit: scouting, IOUs, bounty audits, settlement, evolution."""

from __future__ import annotations

import random
import re
import time
import uuid
from dataclasses import dataclass

from the_pit.config import EconomyConfig, MODEL_COSTS
from the_pit.ledger import PitLedger
from the_pit.models import Agent, IOU, Mood, PitCard, Signal, Traits, clamp
from the_pit.policy import (
    compute_stake_amount,
    crossover_and_mutate,
    should_bid_on_signal,
    should_default_iou,
    should_exaggerate,
    should_grant_favor,
    update_mood_after_outcome,
)
from the_pit.router import ModelRouter
from the_pit.signals.public_feeds import generate_synthetic_recruiting_signals


def _norm_company(name: str) -> str:
    """Case- and punctuation-insensitive key used to stack signals per company."""
    return re.sub(r"[^a-z0-9]", "", name.lower())


@dataclass
class TickReport:
    """Summary metrics for one simulation tick."""

    tick: int
    alive_count: int
    cards_created: int
    frauds_sniped: int
    stage1_settled: int
    stage2_settled: int
    births: int
    deaths: int


class PitEngine:
    """Orchestrates The Pit's adversarial agent economy."""

    def __init__(
        self,
        ledger: PitLedger,
        router: ModelRouter,
        config: EconomyConfig | None = None,
        seed: int = 42,
        real_mode: bool = False,
    ) -> None:
        self.real_mode = real_mode
        self._last_upkeep_ts: float | None = None
        self.ledger = ledger
        self.router = router
        self.config = config or EconomyConfig()
        self.rng = random.Random(seed)
        self.tick_num = 0

    def seed_population(self) -> list[Agent]:
        """Seed initial 12 agents across Groq, Nvidia Nemotron, and Anthropic tiers."""
        if self.ledger.load_agents():
            return self.ledger.load_agents()

        starters = [
            ("Vex", "scout", "funding_triggers", "groq", Traits(0.75, 0.4, 0.8, 0.5, 0.8, 0.6, 0.85)),
            ("Kip", "scout", "ats_overload", "groq", Traits(0.85, 0.3, 0.35, 0.3, 0.9, 0.4, 0.7)),
            ("Nyx", "scout", "exec_churn", "groq", Traits(0.6, 0.6, 0.85, 0.65, 0.7, 0.7, 0.8)),
            ("Rook", "scout", "stealth_backfill", "groq", Traits(0.7, 0.5, 0.45, 0.4, 0.75, 0.5, 0.75)),
            ("Marrow", "strategist", "multi_signal_thesis", "nvidia", Traits(0.55, 0.65, 0.9, 0.8, 0.75, 0.6, 0.9)),
            ("Sable", "strategist", "org_gap_mapping", "nvidia", Traits(0.65, 0.55, 0.75, 0.7, 0.85, 0.65, 0.8)),
            ("Vane", "closer", "candidate_teaser", "anthropic", Traits(0.5, 0.7, 0.9, 0.75, 0.8, 0.85, 0.7)),
            ("Lyra", "closer", "retained_pitch", "anthropic", Traits(0.6, 0.6, 0.85, 0.7, 0.85, 0.9, 0.75)),
            ("Hound", "bounty_hunter", "audit_stale_leads", "groq", Traits(0.7, 0.25, 0.95, 0.6, 0.85, 0.3, 0.9)),
            ("Snitch", "bounty_hunter", "audit_noise", "groq", Traits(0.8, 0.2, 0.9, 0.5, 0.9, 0.25, 0.85)),
        ]
        agents: list[Agent] = []
        for idx, (name, role, specialty, tier, traits) in enumerate(starters, start=1):
            agent = Agent(
                agent_id=f"ag-{idx:03d}-{name.lower()}",
                name=name,
                role=role,
                specialty=specialty,
                model_tier=tier,
                credits=self.config.starting_credits,
                reputation=0.55,
                traits=traits,
                mood=Mood(energy=0.8, confidence=0.6, stress=0.2),
                generation=1,
                backstory=f"Gen-1 {role} specializing in {specialty}.",
            )
            self.ledger.save_agent(agent)
            agents.append(agent)
        return agents

    def step(self, signals: list[Signal] | None = None) -> TickReport:
        """Advance the economy by 1 tick."""
        self.tick_num += 1
        agents = self.ledger.load_agents(alive_only=True)
        by_id = {a.agent_id: a for a in agents}

        deaths = self._apply_upkeep(agents)
        agents = [a for a in agents if a.alive]

        if self.real_mode:
            # Real mode never invents companies: no signals this tick means no cards.
            batch = list(signals or [])
        else:
            batch = signals or generate_synthetic_recruiting_signals(self.tick_num, self.rng, count=3)
        for sig in batch:
            self.ledger.save_signal(sig)
        cards_created = self._scouting_phase(agents, by_id, batch)
        frauds_sniped = self._bounty_audit_phase(agents, by_id)
        s1, s2 = self._settlement_phase(by_id)
        self._resolve_ious(by_id)
        births = self._reproduction_phase(agents)

        for agent in agents:
            self.ledger.save_agent(agent)

        alive_now = len(self.ledger.load_agents(alive_only=True))
        return TickReport(
            tick=self.tick_num,
            alive_count=alive_now,
            cards_created=cards_created,
            frauds_sniped=frauds_sniped,
            stage1_settled=s1,
            stage2_settled=s2,
            births=births,
            deaths=deaths,
        )

    def _apply_upkeep(self, agents: list[Agent]) -> int:
        deaths = 0
        cost = self.config.upkeep_per_tick
        if self.real_mode:
            # Real mode: upkeep_per_tick is charged per DAY, scaled by wall-clock time,
            # so a 60-second ticker does not starve agents while buyers are slow to respond.
            now = time.time()
            elapsed = 0.0 if self._last_upkeep_ts is None else now - self._last_upkeep_ts
            self._last_upkeep_ts = now
            cost = self.config.upkeep_per_tick * min(elapsed / 86400.0, 1.0)
        for agent in agents:
            agent.credits = round(agent.credits - cost, 2)
            if agent.credits <= 0:
                agent.credits = 0.0
                agent.alive = False
                deaths += 1
                self.ledger.log_event(
                    self.tick_num,
                    "agent_died",
                    agent.agent_id,
                    {"name": agent.name, "role": agent.role, "gen": agent.generation},
                )
            self.ledger.save_agent(agent)
        return deaths

    def _scouting_phase(
        self,
        agents: list[Agent],
        by_id: dict[str, Agent],
        signals: list[Signal],
    ) -> int:
        scouts = [a for a in agents if a.role == "scout" and a.alive]
        strategists = [a for a in agents if a.role == "strategist" and a.alive]
        closers = [a for a in agents if a.role == "closer" and a.alive]
        created = 0
        taken: set[str] = set()
        open_by_company: dict[str, PitCard] = {}
        if self.real_mode:
            all_cards = self.ledger.load_cards()
            taken = {sid for c in all_cards for sid in c.signal_ids}
            open_by_company = {
                _norm_company(c.company): c for c in all_cards if c.status == "open" and not c.is_fabricated
            }

        for sig in signals:
            if sig.signal_id in taken:
                continue
            existing = open_by_company.get(_norm_company(sig.company)) if self.real_mode else None
            if existing is not None:
                # Same company, new evidence: stack it on the open card instead of a duplicate lead.
                existing.signal_ids.append(sig.signal_id)
                self.ledger.save_card(existing)
                taken.add(sig.signal_id)
                continue
            strength = clamp(0.4 + 0.1 * sig.role_count + (0.2 if sig.verified_objective else -0.25))
            bidders = [
                s for s in scouts if should_bid_on_signal(s, strength, MODEL_COSTS[s.model_tier])
            ]
            if not bidders:
                continue

            scout = self.rng.choice(bidders)
            resp = self.router.call(
                scout,
                f"Evaluate recruiting signal for {sig.company}: {sig.summary}",
                system_prompt="You are a ruthless B2B recruiting scout.",
            )
            stake = compute_stake_amount(scout, strength)
            if self.real_mode:
                # Real settlement is slow, so no single lead may lock more than 5% of a wallet.
                stake = round(min(stake, max(1.0, scout.credits * 0.05)), 2)
            if stake <= 0 or scout.credits < stake:
                continue

            scout.credits = round(scout.credits - stake, 2)
            # Real mode: never exaggerate claims about real companies.
            fabricated = (not sig.verified_objective) or (
                not self.real_mode and should_exaggerate(scout, self.rng)
            )
            stakes_map = {scout.agent_id: stake}
            cosigners: list[str] = []
            thesis = resp.text
            outreach = f"Reach out to {sig.company} regarding {sig.signal_type} ({sig.role_count} roles)."

            # Favor request to a Strategist (Nvidia)
            if strategists and not fabricated:
                strat = self.rng.choice(strategists)
                trust = self.ledger.get_trust(scout.agent_id, strat.agent_id)
                if should_grant_favor(strat, trust, MODEL_COSTS[strat.model_tier]):
                    strat_resp = self.router.call(
                        strat,
                        f"Synthesize multi-signal recruiting thesis for {sig.company}: {sig.summary}",
                    )
                    thesis = strat_resp.text
                    strat_stake = compute_stake_amount(strat, strength)
                    if self.real_mode:
                        strat_stake = round(min(strat_stake, max(1.0, strat.credits * 0.05)), 2)
                    if strat_stake > 0 and strat.credits >= strat_stake:
                        strat.credits = round(strat.credits - strat_stake, 2)
                        stakes_map[strat.agent_id] = strat_stake
                        cosigners.append(strat.agent_id)
                        iou = IOU(
                            iou_id=f"iou-{uuid.uuid4().hex[:8]}",
                            debtor_id=scout.agent_id,
                            creditor_id=strat.agent_id,
                            amount=round(MODEL_COSTS[strat.model_tier] * 1.25 * self.router.cost_scale, 2),
                            reason=f"cosign:{sig.company}",
                            created_tick=self.tick_num,
                        )
                        self.ledger.save_iou(iou)

            # Favor request to a Closer (Anthropic) for high-conviction cards
            if closers and not fabricated and len(cosigners) > 0:
                closer = self.rng.choice(closers)
                trust = self.ledger.get_trust(scout.agent_id, closer.agent_id)
                if should_grant_favor(closer, trust, MODEL_COSTS[closer.model_tier]):
                    closer_resp = self.router.call(
                        closer,
                        f"Draft Candidate Teaser angle for {sig.company}: {thesis}",
                    )
                    outreach = closer_resp.text
                    cosigners.append(closer.agent_id)

            card = PitCard(
                card_id=f"card-{uuid.uuid4().hex[:8]}",
                company=sig.company,
                thesis=thesis,
                outreach_angle=outreach,
                scout_id=scout.agent_id,
                cosigner_ids=cosigners,
                stakes_by_agent=stakes_map,
                signal_ids=[sig.signal_id],
                created_tick=self.tick_num,
                is_fabricated=fabricated,
            )
            self.ledger.save_card(card)
            taken.add(sig.signal_id)
            if self.real_mode:
                open_by_company[_norm_company(card.company)] = card
            self.ledger.log_event(
                self.tick_num,
                "card_created",
                scout.agent_id,
                {"card_id": card.card_id, "company": card.company, "stake": card.total_stake, "fabricated": fabricated},
            )
            created += 1
        return created

    def _bounty_audit_phase(self, agents: list[Agent], by_id: dict[str, Agent]) -> int:
        hunters = [a for a in agents if a.role == "bounty_hunter" and a.alive]
        if not hunters:
            return 0
        open_cards = self.ledger.load_cards(status="open")
        sniped = 0
        for card in open_cards:
            if not card.is_fabricated:
                continue
            hunter = self.rng.choice(hunters)
            cost = MODEL_COSTS[hunter.model_tier]
            if hunter.credits < cost:
                continue
            self.router.call(hunter, f"Audit PitCard {card.card_id} for {card.company}")
            bounty = round(card.total_stake * self.config.bounty_reward_multiplier, 2)
            hunter.credits = round(hunter.credits + bounty, 2)
            hunter.reputation = clamp(hunter.reputation + 0.08)
            update_mood_after_outcome(hunter, won=True, magnitude=0.12)

            liar = by_id.get(card.scout_id)
            if liar:
                liar.reputation = clamp(liar.reputation - 0.18)
                update_mood_after_outcome(liar, won=False, magnitude=0.20)
                # Gossip penalty across other agents
                for peer in agents:
                    if peer.agent_id != liar.agent_id:
                        self.ledger.adjust_relationship(peer.agent_id, liar.agent_id, -0.12)

            card.status = "audited_fraud"
            self.ledger.save_card(card)
            self.ledger.log_event(
                self.tick_num,
                "bounty_sniped",
                hunter.agent_id,
                {"card_id": card.card_id, "liar_id": card.scout_id, "bounty": bounty},
            )
            sniped += 1
        return sniped

    def _settlement_phase(self, by_id: dict[str, Agent]) -> tuple[int, int]:
        if self.real_mode:
            # Real settlement only happens when a buyer acts (buyer_claim / buyer_outcome).
            return 0, 0
        s1_count = 0
        s2_count = 0

        # Stage 1: Fast proxy (buyer claimed / reply received)
        for card in self.ledger.load_cards(status="open"):
            if card.is_fabricated or (self.tick_num - card.created_tick) < 1:
                continue
            # Realistic 75% hit rate for verified, non-fabricated signal stacks
            if self.rng.random() <= 0.75:
                payout_pool = card.total_stake * self.config.win_return_multiplier * self.config.stage1_payout_ratio
                self._distribute_payout(card, by_id, payout_pool, rep_delta=0.05, won=True)
                card.status = "stage1_settled"
                card.claimed_by_buyer = "RecruiterSeat-Alpha"
                self.ledger.save_card(card)
                s1_count += 1
            elif (self.tick_num - card.created_tick) >= 4:
                card.status = "expired"
                self._penalize_stakers(card, by_id)
                self.ledger.save_card(card)

        # Stage 2: Final outcome (active search signed / placement)
        for card in self.ledger.load_cards(status="stage1_settled"):
            if (self.tick_num - card.created_tick) < 3:
                continue
            if self.rng.random() <= 0.65:
                payout_pool = card.total_stake * self.config.win_return_multiplier * self.config.stage2_payout_ratio
                self._distribute_payout(card, by_id, payout_pool, rep_delta=0.10, won=True)
                card.status = "stage2_settled"
                self.ledger.save_card(card)
                s2_count += 1
            else:
                card.status = "expired"
                self._penalize_stakers(card, by_id)
                self.ledger.save_card(card)

        return s1_count, s2_count

    # ------------------------------------------------------------------
    # Real-world settlement: driven by buyers, not by dice
    # ------------------------------------------------------------------

    def _find_card(self, card_id: str) -> PitCard | None:
        return next((c for c in self.ledger.load_cards() if c.card_id == card_id), None)

    def _save_stakers(self, card: PitCard, by_id: dict[str, Agent]) -> None:
        for agent_id in card.stakes_by_agent:
            agent = by_id.get(agent_id)
            if agent:
                self.ledger.save_agent(agent)

    def buyer_claim(self, card_id: str, buyer_name: str, buyer_contact: str) -> str:
        """Stage 1: a buyer claims a lead. Returns ok | not_found | unavailable | already_claimed."""
        card = self._find_card(card_id)
        if card is None:
            return "not_found"
        if card.is_fabricated or card.status != "open":
            return "unavailable"
        if not self.ledger.save_claim(card_id, buyer_name, buyer_contact):
            return "already_claimed"
        by_id = {a.agent_id: a for a in self.ledger.load_agents()}
        pool = card.total_stake * self.config.win_return_multiplier * self.config.stage1_payout_ratio
        self._distribute_payout(card, by_id, pool, rep_delta=0.05, won=True)
        card.status = "stage1_settled"
        card.claimed_by_buyer = buyer_name
        self.ledger.save_card(card)
        self._save_stakers(card, by_id)
        self.ledger.log_event(self.tick_num, "buyer_claim", None, {"card_id": card_id, "buyer": buyer_name})
        return "ok"

    def buyer_outcome(self, card_id: str, won: bool) -> str:
        """Stage 2: the buyer reports whether the lead became an active search or placement."""
        card = self._find_card(card_id)
        if card is None:
            return "not_found"
        claim = self.ledger.get_claim(card_id)
        if card.status != "stage1_settled" or claim is None or claim.get("outcome"):
            return "unavailable"
        by_id = {a.agent_id: a for a in self.ledger.load_agents()}
        if won:
            pool = card.total_stake * self.config.win_return_multiplier * self.config.stage2_payout_ratio
            self._distribute_payout(card, by_id, pool, rep_delta=0.10, won=True)
            card.status = "stage2_settled"
        else:
            card.status = "expired"
            self._penalize_stakers(card, by_id)
        self.ledger.save_card(card)
        self._save_stakers(card, by_id)
        self.ledger.set_claim_outcome(card_id, "won" if won else "lost")
        self.ledger.log_event(self.tick_num, "buyer_outcome", None, {"card_id": card_id, "won": won})
        return "ok"

    def _distribute_payout(
        self,
        card: PitCard,
        by_id: dict[str, Agent],
        pool: float,
        rep_delta: float,
        won: bool,
    ) -> None:
        total = max(card.total_stake, 0.01)
        for agent_id, stake in card.stakes_by_agent.items():
            agent = by_id.get(agent_id)
            if not agent or not agent.alive:
                continue
            share = round(pool * (stake / total), 2)
            agent.credits = round(agent.credits + share, 2)
            agent.reputation = clamp(agent.reputation + rep_delta)
            update_mood_after_outcome(agent, won=won, magnitude=0.10)

    def _penalize_stakers(self, card: PitCard, by_id: dict[str, Agent]) -> None:
        for agent_id in card.stakes_by_agent:
            agent = by_id.get(agent_id)
            if agent and agent.alive:
                agent.reputation = clamp(agent.reputation - 0.06)
                update_mood_after_outcome(agent, won=False, magnitude=0.10)

    def _resolve_ious(self, by_id: dict[str, Agent]) -> None:
        for iou in self.ledger.load_open_ious():
            if (self.tick_num - iou.created_tick) < 2:
                continue
            debtor = by_id.get(iou.debtor_id)
            creditor = by_id.get(iou.creditor_id)
            if not debtor or not debtor.alive:
                iou.status = "defaulted"
                self.ledger.save_iou(iou)
                continue

            if should_default_iou(debtor, iou, self.rng) or debtor.credits < iou.amount:
                iou.status = "defaulted"
                debtor.reputation = clamp(debtor.reputation - 0.12)
                if creditor:
                    self.ledger.adjust_relationship(creditor.agent_id, debtor.agent_id, -0.20, -0.15)
                self.ledger.log_event(
                    self.tick_num,
                    "iou_defaulted",
                    debtor.agent_id,
                    {"iou_id": iou.iou_id, "creditor_id": iou.creditor_id, "amount": iou.amount},
                )
            else:
                debtor.credits = round(debtor.credits - iou.amount, 2)
                if creditor and creditor.alive:
                    creditor.credits = round(creditor.credits + iou.amount, 2)
                    self.ledger.adjust_relationship(creditor.agent_id, debtor.agent_id, +0.10, +0.10)
                iou.status = "repaid"
            self.ledger.save_iou(iou)

    def _reproduction_phase(self, agents: list[Agent]) -> int:
        alive = [a for a in agents if a.alive]
        if len(alive) >= self.config.population_cap:
            return 0
        eligible = [a for a in alive if a.credits >= self.config.reproduction_threshold]
        if len(eligible) < 2:
            return 0

        eligible.sort(key=lambda a: a.credits, reverse=True)
        parent_a, parent_b = eligible[0], eligible[1]
        endowment = self.config.reproduction_endowment
        parent_a.credits = round(parent_a.credits - endowment / 2.0, 2)
        parent_b.credits = round(parent_b.credits - endowment / 2.0, 2)

        child_traits = crossover_and_mutate(
            parent_a, parent_b, self.rng, sigma=self.config.mutation_sigma
        )
        child_role = parent_a.role if self.rng.random() < 0.6 else parent_b.role
        child_tier = parent_a.model_tier if child_role == parent_a.role else parent_b.model_tier
        gen = max(parent_a.generation, parent_b.generation) + 1
        child_id = f"ag-g{gen}-{uuid.uuid4().hex[:5]}"
        child = Agent(
            agent_id=child_id,
            name=f"{parent_a.name[:3]}{parent_b.name[:3]}-G{gen}",
            role=child_role,
            specialty=parent_a.specialty,
            model_tier=child_tier,
            credits=endowment,
            reputation=0.55,
            traits=child_traits,
            mood=Mood(energy=0.9, confidence=0.65, stress=0.15),
            generation=gen,
            parent_ids=(parent_a.agent_id, parent_b.agent_id),
            backstory=f"Offspring of {parent_a.name} x {parent_b.name}.",
        )
        self.ledger.save_agent(child)
        self.ledger.log_event(
            self.tick_num,
            "agent_born",
            child.agent_id,
            {"parents": [parent_a.name, parent_b.name], "role": child.role, "gen": gen},
        )
        return 1
