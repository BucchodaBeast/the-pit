"""Multi-model router with real-proportional credit metabolism and $0 dry-run mode."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass

from the_pit.config import DEFAULT_MODELS, MODEL_COSTS
from the_pit.models import Agent


@dataclass
class ModelResponse:
    """Result of an LLM call or dry-run synthesis."""

    text: str
    provider: str
    model: str
    credits_burned: float
    live: bool


class ModelRouter:
    """Routes reasoning calls across Groq, Nvidia Nemotron, and Anthropic."""

    def __init__(self, dry_run: bool = False, timeout: float = 20.0, cost_scale: float = 1.0) -> None:
        self.dry_run = dry_run
        self.cost_scale = cost_scale  # <1 softens metabolism when payouts are slow (real mode)
        self.timeout = timeout

    def call(
        self,
        agent: Agent,
        prompt: str,
        system_prompt: str = "",
        max_tokens: int = 300,
    ) -> ModelResponse:
        """Burn agent credits for compute and invoke the agent's model tier."""
        tier = agent.model_tier if agent.model_tier in MODEL_COSTS else "groq"
        cost = round(MODEL_COSTS[tier] * self.cost_scale, 4)
        if agent.credits < cost:
            raise ValueError(
                f"Agent {agent.name} ({agent.credits:.2f} cr) cannot afford {tier} ({cost} cr)"
            )

        agent.credits = round(agent.credits - cost, 2)
        model_name = DEFAULT_MODELS.get(tier, tier)

        if not self.dry_run:
            live_text = self._try_live_call(tier, model_name, prompt, system_prompt, max_tokens)
            if live_text is not None:
                return ModelResponse(
                    text=live_text,
                    provider=tier,
                    model=model_name,
                    credits_burned=cost,
                    live=True,
                )

        # $0 dry-run / fallback synthesis
        return ModelResponse(
            text=self._dry_run_synthesis(agent, tier, prompt),
            provider=tier,
            model=f"{model_name} (dry-run)",
            credits_burned=cost,
            live=False,
        )

    def _try_live_call(
        self,
        tier: str,
        model_name: str,
        prompt: str,
        system_prompt: str,
        max_tokens: int,
    ) -> str | None:
        if tier == "groq":
            key = os.getenv("GROQ_API_KEY", "").strip()
            if not key:
                return None
            return self._openai_compatible_post(
                "https://api.groq.com/openai/v1/chat/completions",
                key,
                model_name,
                prompt,
                system_prompt,
                max_tokens,
            )
        if tier == "nvidia":
            key = os.getenv("NVIDIA_API_KEY", "").strip()
            if not key:
                return None
            return self._openai_compatible_post(
                "https://integrate.api.nvidia.com/v1/chat/completions",
                key,
                model_name,
                prompt,
                system_prompt,
                max_tokens,
            )
        if tier == "anthropic":
            key = os.getenv("ANTHROPIC_API_KEY", "").strip()
            if not key:
                return None
            return self._anthropic_post(key, model_name, prompt, system_prompt, max_tokens)
        return None

    def _openai_compatible_post(
        self,
        url: str,
        api_key: str,
        model: str,
        prompt: str,
        system_prompt: str,
        max_tokens: int,
    ) -> str | None:
        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})

        payload = json.dumps(
            {
                "model": model,
                "messages": messages,
                "max_tokens": max_tokens,
                "temperature": 0.4,
            }
        ).encode("utf-8")

        req = urllib.request.Request(
            url,
            data=payload,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {api_key}",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            return data["choices"][0]["message"]["content"].strip()
        except (urllib.error.URLError, KeyError, IndexError, TimeoutError):
            return None

    def _anthropic_post(
        self,
        api_key: str,
        model: str,
        prompt: str,
        system_prompt: str,
        max_tokens: int,
    ) -> str | None:
        body: dict[str, object] = {
            "model": model,
            "max_tokens": max_tokens,
            "messages": [{"role": "user", "content": prompt}],
        }
        if system_prompt:
            body["system"] = system_prompt

        req = urllib.request.Request(
            "https://api.anthropic.com/v1/messages",
            data=json.dumps(body).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "x-api-key": api_key,
                "anthropic-version": "2023-06-01",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            return data["content"][0]["text"].strip()
        except (urllib.error.URLError, KeyError, IndexError, TimeoutError):
            return None

    @staticmethod
    def _dry_run_synthesis(agent: Agent, tier: str, prompt: str) -> str:
        snippet = " ".join(prompt.split())[:140]
        if tier == "anthropic":
            return (
                f"[{agent.name}/Closer] Trigger-anchored Candidate Teaser: "
                f"Reference the immediate hiring bottleneck ({snippet}) and pitch a vetted shortlist within 72h."
            )
        if tier == "nvidia":
            return (
                f"[{agent.name}/Strategist] Multi-signal thesis: "
                f"Compounding headcount pressure + leadership mandate ({snippet}). High probability of retained search."
            )
        return f"[{agent.name}/Scout] Verified signal stack: {snippet}"
