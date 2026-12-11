"""Zero-cost defaults, model metabolism costs, and economy constants."""

from __future__ import annotations

import os
from dataclasses import dataclass


MODEL_COSTS: dict[str, float] = {
    "code": 0.0,
    "groq": 1.0,
    "nvidia": 8.0,
    "anthropic": 12.0,
}

DEFAULT_MODELS: dict[str, str] = {
    "groq": os.getenv("PIT_GROQ_MODEL", "llama-3.3-70b-versatile"),
    "nvidia": os.getenv("PIT_NVIDIA_MODEL", "nvidia/llama-3.1-nemotron-ultra-253b-v1"),
    "anthropic": os.getenv("PIT_ANTHROPIC_MODEL", "claude-sonnet-4-20250514"),
}


@dataclass(frozen=True)
class EconomyConfig:
    """Parameters governing survival, staking, reproduction, and settlement."""

    population_cap: int = 24
    starting_credits: float = 100.0
    upkeep_per_tick: float = 1.5
    reproduction_threshold: float = 210.0
    reproduction_endowment: float = 55.0
    mutation_sigma: float = 0.08
    stage1_payout_ratio: float = 0.30
    stage2_payout_ratio: float = 0.70
    bounty_reward_multiplier: float = 1.0
    win_return_multiplier: float = 2.2
    max_signal_age_hours: float = 72.0
