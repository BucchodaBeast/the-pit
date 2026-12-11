"""Core domain models for The Pit."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


def clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    """Clamp a floating-point value into [low, high]."""
    return max(low, min(high, value))


@dataclass
class Traits:
    """Heritable numerical personality genes in [0.0, 1.0]."""

    risk_appetite: float = 0.5
    generosity: float = 0.5
    honesty: float = 0.7
    patience: float = 0.5
    ambition: float = 0.6
    sociability: float = 0.5
    curiosity: float = 0.6

    def __post_init__(self) -> None:
        for field_name in self.__dataclass_fields__:
            setattr(self, field_name, clamp(float(getattr(self, field_name))))

    def to_dict(self) -> dict[str, float]:
        return asdict(self)


@dataclass
class Mood:
    """Dynamic psychological state shifted by wins, losses, and social events."""

    energy: float = 0.8
    confidence: float = 0.6
    stress: float = 0.2

    def __post_init__(self) -> None:
        for field_name in self.__dataclass_fields__:
            setattr(self, field_name, clamp(float(getattr(self, field_name))))

    def to_dict(self) -> dict[str, float]:
        return asdict(self)


@dataclass
class Agent:
    """An autonomous participant in The Pit economy."""

    agent_id: str
    name: str
    role: str  # scout | strategist | closer | bounty_hunter
    specialty: str
    model_tier: str  # groq | nvidia | anthropic
    credits: float
    reputation: float = 0.5
    traits: Traits = field(default_factory=Traits)
    mood: Mood = field(default_factory=Mood)
    generation: int = 1
    parent_ids: tuple[str, ...] = ()
    alive: bool = True
    backstory: str = ""


@dataclass
class Signal:
    """A public B2B buying signal detected by a scout."""

    signal_id: str
    company: str
    signal_type: str  # overload | mandate | bleed
    summary: str
    source_url: str
    fresh_hours: float
    role_count: int = 1
    verified_objective: bool = True
    raw_payload: dict[str, Any] = field(default_factory=dict)


@dataclass
class PitCard:
    """An underwritten, staked B2B recruiting lead surfaced to buyers."""

    card_id: str
    company: str
    thesis: str
    outreach_angle: str
    scout_id: str
    cosigner_ids: list[str]
    stakes_by_agent: dict[str, float]
    signal_ids: list[str]
    created_tick: int
    status: str = "open"  # open | audited_fraud | stage1_settled | stage2_settled | expired
    claimed_by_buyer: str | None = None
    is_fabricated: bool = False

    @property
    def total_stake(self) -> float:
        return round(sum(self.stakes_by_agent.values()), 2)


@dataclass
class IOU:
    """A favor or credit obligation between two agents."""

    iou_id: str
    debtor_id: str
    creditor_id: str
    amount: float
    reason: str
    created_tick: int
    status: str = "open"  # open | repaid | defaulted
