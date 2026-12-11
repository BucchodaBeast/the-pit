"""SQLite-backed credit ledger, IOU ledger, relationship graph, and event log."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from the_pit.models import Agent, IOU, Mood, PitCard, Traits, clamp


class PitLedger:
    """Persistent zero-cost SQLite store for The Pit economy."""

    def __init__(self, db_path: str | Path = "the_pit.db") -> None:
        self.db_path = str(db_path)
        self.conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        cur = self.conn.cursor()
        cur.executescript(
            """
            CREATE TABLE IF NOT EXISTS agents (
                agent_id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                role TEXT NOT NULL,
                specialty TEXT NOT NULL,
                model_tier TEXT NOT NULL,
                credits REAL NOT NULL,
                reputation REAL NOT NULL,
                traits_json TEXT NOT NULL,
                mood_json TEXT NOT NULL,
                generation INTEGER NOT NULL,
                parent_ids_json TEXT NOT NULL,
                alive INTEGER NOT NULL,
                backstory TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS pit_cards (
                card_id TEXT PRIMARY KEY,
                company TEXT NOT NULL,
                thesis TEXT NOT NULL,
                outreach_angle TEXT NOT NULL,
                scout_id TEXT NOT NULL,
                cosigner_ids_json TEXT NOT NULL,
                stakes_json TEXT NOT NULL,
                signal_ids_json TEXT NOT NULL,
                created_tick INTEGER NOT NULL,
                status TEXT NOT NULL,
                claimed_by_buyer TEXT,
                is_fabricated INTEGER NOT NULL
            );

            CREATE TABLE IF NOT EXISTS ious (
                iou_id TEXT PRIMARY KEY,
                debtor_id TEXT NOT NULL,
                creditor_id TEXT NOT NULL,
                amount REAL NOT NULL,
                reason TEXT NOT NULL,
                created_tick INTEGER NOT NULL,
                status TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS relationships (
                agent_a TEXT NOT NULL,
                agent_b TEXT NOT NULL,
                trust REAL NOT NULL,
                affinity REAL NOT NULL,
                PRIMARY KEY (agent_a, agent_b)
            );

            CREATE TABLE IF NOT EXISTS events (
                event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                tick INTEGER NOT NULL,
                event_type TEXT NOT NULL,
                actor_id TEXT,
                payload_json TEXT NOT NULL
            );
            """
        )
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()

    def save_agent(self, agent: Agent) -> None:
        self.conn.execute(
            """
            INSERT INTO agents (
                agent_id, name, role, specialty, model_tier, credits, reputation,
                traits_json, mood_json, generation, parent_ids_json, alive, backstory
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(agent_id) DO UPDATE SET
                credits=excluded.credits,
                reputation=excluded.reputation,
                mood_json=excluded.mood_json,
                alive=excluded.alive
            """,
            (
                agent.agent_id,
                agent.name,
                agent.role,
                agent.specialty,
                agent.model_tier,
                round(agent.credits, 2),
                round(agent.reputation, 4),
                json.dumps(agent.traits.to_dict()),
                json.dumps(agent.mood.to_dict()),
                agent.generation,
                json.dumps(list(agent.parent_ids)),
                1 if agent.alive else 0,
                agent.backstory,
            ),
        )
        self.conn.commit()

    def load_agents(self, alive_only: bool = False) -> list[Agent]:
        query = "SELECT * FROM agents"
        if alive_only:
            query += " WHERE alive = 1"
        rows = self.conn.execute(query).fetchall()
        agents: list[Agent] = []
        for row in rows:
            agents.append(
                Agent(
                    agent_id=row["agent_id"],
                    name=row["name"],
                    role=row["role"],
                    specialty=row["specialty"],
                    model_tier=row["model_tier"],
                    credits=row["credits"],
                    reputation=row["reputation"],
                    traits=Traits(**json.loads(row["traits_json"])),
                    mood=Mood(**json.loads(row["mood_json"])),
                    generation=row["generation"],
                    parent_ids=tuple(json.loads(row["parent_ids_json"])),
                    alive=bool(row["alive"]),
                    backstory=row["backstory"],
                )
            )
        return agents

    def save_card(self, card: PitCard) -> None:
        self.conn.execute(
            """
            INSERT INTO pit_cards (
                card_id, company, thesis, outreach_angle, scout_id,
                cosigner_ids_json, stakes_json, signal_ids_json,
                created_tick, status, claimed_by_buyer, is_fabricated
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(card_id) DO UPDATE SET
                cosigner_ids_json=excluded.cosigner_ids_json,
                stakes_json=excluded.stakes_json,
                status=excluded.status,
                claimed_by_buyer=excluded.claimed_by_buyer
            """,
            (
                card.card_id,
                card.company,
                card.thesis,
                card.outreach_angle,
                card.scout_id,
                json.dumps(card.cosigner_ids),
                json.dumps(card.stakes_by_agent),
                json.dumps(card.signal_ids),
                card.created_tick,
                card.status,
                card.claimed_by_buyer,
                1 if card.is_fabricated else 0,
            ),
        )
        self.conn.commit()

    def load_cards(self, status: str | None = None) -> list[PitCard]:
        if status:
            rows = self.conn.execute(
                "SELECT * FROM pit_cards WHERE status = ?", (status,)
            ).fetchall()
        else:
            rows = self.conn.execute("SELECT * FROM pit_cards").fetchall()
        return [
            PitCard(
                card_id=r["card_id"],
                company=r["company"],
                thesis=r["thesis"],
                outreach_angle=r["outreach_angle"],
                scout_id=r["scout_id"],
                cosigner_ids=json.loads(r["cosigner_ids_json"]),
                stakes_by_agent=json.loads(r["stakes_json"]),
                signal_ids=json.loads(r["signal_ids_json"]),
                created_tick=r["created_tick"],
                status=r["status"],
                claimed_by_buyer=r["claimed_by_buyer"],
                is_fabricated=bool(r["is_fabricated"]),
            )
            for r in rows
        ]

    def save_iou(self, iou: IOU) -> None:
        self.conn.execute(
            """
            INSERT INTO ious (iou_id, debtor_id, creditor_id, amount, reason, created_tick, status)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(iou_id) DO UPDATE SET status=excluded.status
            """,
            (
                iou.iou_id,
                iou.debtor_id,
                iou.creditor_id,
                round(iou.amount, 2),
                iou.reason,
                iou.created_tick,
                iou.status,
            ),
        )
        self.conn.commit()

    def load_open_ious(self) -> list[IOU]:
        rows = self.conn.execute("SELECT * FROM ious WHERE status = 'open'").fetchall()
        return [
            IOU(
                iou_id=r["iou_id"],
                debtor_id=r["debtor_id"],
                creditor_id=r["creditor_id"],
                amount=r["amount"],
                reason=r["reason"],
                created_tick=r["created_tick"],
                status=r["status"],
            )
            for r in rows
        ]

    def get_trust(self, agent_a: str, agent_b: str) -> float:
        row = self.conn.execute(
            "SELECT trust FROM relationships WHERE agent_a = ? AND agent_b = ?",
            (agent_a, agent_b),
        ).fetchone()
        return float(row["trust"]) if row else 0.5

    def adjust_relationship(
        self,
        agent_a: str,
        agent_b: str,
        trust_delta: float,
        affinity_delta: float = 0.0,
    ) -> None:
        row = self.conn.execute(
            "SELECT trust, affinity FROM relationships WHERE agent_a = ? AND agent_b = ?",
            (agent_a, agent_b),
        ).fetchone()
        cur_trust = float(row["trust"]) if row else 0.5
        cur_aff = float(row["affinity"]) if row else 0.5
        new_trust = clamp(cur_trust + trust_delta)
        new_aff = clamp(cur_aff + affinity_delta)
        self.conn.execute(
            """
            INSERT INTO relationships (agent_a, agent_b, trust, affinity)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(agent_a, agent_b) DO UPDATE SET
                trust=excluded.trust,
                affinity=excluded.affinity
            """,
            (agent_a, agent_b, new_trust, new_aff),
        )
        self.conn.commit()

    def log_event(
        self,
        tick: int,
        event_type: str,
        actor_id: str | None,
        payload: dict[str, Any],
    ) -> None:
        self.conn.execute(
            "INSERT INTO events (tick, event_type, actor_id, payload_json) VALUES (?, ?, ?, ?)",
            (tick, event_type, actor_id, json.dumps(payload)),
        )
        self.conn.commit()
