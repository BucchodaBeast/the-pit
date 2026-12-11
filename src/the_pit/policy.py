"""Layer 0 ($0/call) trait-driven decision policies and evolutionary genetics."""

from __future__ import annotations

import random

from the_pit.models import Agent, IOU, Traits, clamp


def should_bid_on_signal(agent: Agent, signal_strength: float, call_cost: float) -> bool:
    """Decide whether an agent wakes its LLM for a signal without spending tokens."""
    if not agent.alive or agent.credits <= call_cost + 5.0:
        return False
    drive = (
        0.45 * agent.traits.ambition
        + 0.35 * agent.traits.curiosity
        + 0.20 * agent.mood.energy
    )
    threshold = 0.55 - 0.25 * agent.traits.risk_appetite + 0.15 * agent.mood.stress
    return (signal_strength * drive) >= threshold * 0.5


def compute_stake_amount(agent: Agent, signal_strength: float) -> float:
    """Compute how many credits an agent puts behind a PitCard."""
    if not agent.alive or agent.credits <= 2.0:
        return 0.0
    max_risk_fraction = 0.08 + 0.24 * agent.traits.risk_appetite
    conviction = clamp(0.5 * signal_strength + 0.5 * agent.mood.confidence)
    stress_brake = 1.0 - 0.45 * agent.mood.stress
    raw_stake = agent.credits * max_risk_fraction * conviction * stress_brake
    return round(max(2.0, min(raw_stake, agent.credits * 0.40)), 2)


def should_grant_favor(
    granter: Agent,
    trust_score: float,
    amount: float,
) -> bool:
    """Decide whether a specialist grants a favor/co-sign on an IOU."""
    if not granter.alive or granter.credits < amount + 10.0:
        return False
    score = (
        0.45 * granter.traits.generosity
        + 0.35 * clamp(trust_score)
        + 0.20 * granter.traits.sociability
        - 0.30 * granter.mood.stress
    )
    return score >= 0.42


def should_default_iou(debtor: Agent, iou: IOU, rng: random.Random) -> bool:
    """Low honesty + high stress increases the chance of defaulting on an IOU."""
    if debtor.credits >= iou.amount * 1.5 and debtor.traits.honesty >= 0.6:
        return False
    default_prob = clamp(
        (1.0 - debtor.traits.honesty) * 0.65 + debtor.mood.stress * 0.25 - 0.15
    )
    return rng.random() < default_prob


def should_exaggerate(agent: Agent, rng: random.Random) -> bool:
    """Agents under financial stress with low honesty may push a weak/stale lead."""
    desperation = 0.5 if agent.credits < 35.0 else 0.0
    lie_prob = clamp(
        (1.0 - agent.traits.honesty) * 0.55 + agent.mood.stress * 0.25 + desperation - 0.20
    )
    return rng.random() < lie_prob


def update_mood_after_outcome(agent: Agent, won: bool, magnitude: float = 0.15) -> None:
    """Shift confidence, stress, and energy after settlement or audit."""
    if won:
        agent.mood.confidence = clamp(agent.mood.confidence + magnitude)
        agent.mood.stress = clamp(agent.mood.stress - magnitude * 0.8)
        agent.mood.energy = clamp(agent.mood.energy + magnitude * 0.5)
    else:
        agent.mood.confidence = clamp(agent.mood.confidence - magnitude * 1.1)
        agent.mood.stress = clamp(agent.mood.stress + magnitude * 1.2)
        agent.mood.energy = clamp(agent.mood.energy - magnitude * 0.6)


def crossover_and_mutate(
    parent_a: Agent,
    parent_b: Agent,
    rng: random.Random,
    sigma: float = 0.08,
) -> Traits:
    """Produce child traits by crossing over two parents and adding Gaussian mutation."""
    child_values: dict[str, float] = {}
    for field_name in Traits.__dataclass_fields__:
        val_a = getattr(parent_a.traits, field_name)
        val_b = getattr(parent_b.traits, field_name)
        base = val_a if rng.random() < 0.5 else (val_a + val_b) / 2.0
        mutated = clamp(base + rng.gauss(0.0, sigma))
        child_values[field_name] = round(mutated, 4)
    return Traits(**child_values)
