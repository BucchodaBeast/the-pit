"""Free public B2B recruiting signal scouts ($0/mo)."""

from __future__ import annotations

import json
import random
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

from the_pit.models import Signal


def fetch_greenhouse_overload(company_slug: str, timeout: float = 8.0) -> Signal | None:
    """Query Greenhouse's free public job board API for hiring-overload signals."""
    url = f"https://boards-api.greenhouse.io/v1/boards/{company_slug}/jobs"
    req = urllib.request.Request(url, headers={"User-Agent": "ThePit-Scout/0.1"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, json.JSONDecodeError, TimeoutError):
        return None

    jobs = data.get("jobs", [])
    if not jobs:
        return None

    ta_keywords = ("recruiter", "talent acquisition", "sourcer", "people partner")
    has_internal_ta = any(
        any(kw in (j.get("title") or "").lower() for kw in ta_keywords) for j in jobs
    )
    senior_roles = [
        j for j in jobs if any(k in (j.get("title") or "").lower() for k in ("staff", "principal", "vp", "head", "lead", "director", "senior"))
    ]

    if len(senior_roles) < 3 or has_internal_ta:
        return None

    now = datetime.now(timezone.utc)
    fresh_hours = 24.0
    updated_at = senior_roles[0].get("updated_at")
    if updated_at:
        try:
            dt = datetime.fromisoformat(updated_at.replace("Z", "+00:00"))
            fresh_hours = max(1.0, (now - dt).total_seconds() / 3600.0)
        except ValueError:
            pass

    return Signal(
        signal_id=f"gh-{company_slug}-{len(senior_roles)}",
        company=company_slug.capitalize(),
        signal_type="overload",
        summary=f"{len(senior_roles)} senior roles open on Greenhouse with 0 internal TA/recruiter postings.",
        source_url=f"https://boards.greenhouse.io/{company_slug}",
        fresh_hours=round(fresh_hours, 1),
        role_count=len(senior_roles),
        verified_objective=fresh_hours <= 72.0,
        raw_payload={"total_jobs": len(jobs), "senior_count": len(senior_roles)},
    )


def fetch_google_news_rss(
    query: str = '"Series B" OR "Series A" raises',
    limit: int = 5,
    timeout: float = 8.0,
) -> list[Signal]:
    """Fetch free Google News RSS triggers for funding or executive moves."""
    encoded = urllib.parse.quote_plus(query)
    url = f"https://news.google.com/rss/search?q={encoded}&hl=en-US&gl=US&ceid=US:en"
    req = urllib.request.Request(url, headers={"User-Agent": "ThePit-Scout/0.1"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            xml_bytes = resp.read()
        root = ET.fromstring(xml_bytes)
    except (urllib.error.URLError, ET.ParseError, TimeoutError):
        return []

    signals: list[Signal] = []
    for idx, item in enumerate(root.findall("./channel/item")[:limit]):
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        if not title:
            continue
        company = title.split(" ")[0].strip(" ,:-")
        signals.append(
            Signal(
                signal_id=f"rss-{idx}-{abs(hash(title)) % 10000}",
                company=company,
                signal_type="mandate",
                summary=title,
                source_url=link,
                fresh_hours=18.0,
                role_count=1,
                verified_objective=bool(link),
            )
        )
    return signals


_SAMPLE_COMPANIES = [
    ("VektorAI", "mandate", "Raised $22M Series A + hired new VP of Engineering 12 days ago; 4 Staff ML roles open.", 4, 16.0),
    ("KestrelSec", "overload", "5 Senior Cloud Security & Go roles posted in 19 days; 0 internal recruiters on LinkedIn/ATS.", 5, 22.0),
    ("BrambleHealth", "bleed", "VP of Sales exited 9 days ago; 3 Enterprise AE backfills quietly opened.", 3, 11.0),
    ("CinderData", "mandate", "Closed $35M Series B; expanding Austin & London hubs with 6 Infra roles.", 6, 28.0),
    ("LatticeOps", "overload", "4 Founding/Principal Systems roles open >35 days with no internal TA lead.", 4, 41.0),
    ("QuarryFin", "bleed", "Head of Risk & Compliance departed; regulatory audit deadline in 60 days.", 2, 14.0),
]


def generate_synthetic_recruiting_signals(
    tick: int,
    rng: random.Random,
    count: int = 3,
) -> list[Signal]:
    """Generate realistic recruiting signal stacks for $0 offline simulation."""
    picks = rng.sample(_SAMPLE_COMPANIES, k=min(count, len(_SAMPLE_COMPANIES)))
    signals: list[Signal] = []
    for idx, (company, sig_type, summary, roles, fresh) in enumerate(picks):
        jitter_fresh = round(max(2.0, fresh + rng.uniform(-6.0, 12.0)), 1)
        signals.append(
            Signal(
                signal_id=f"sim-t{tick}-{idx}-{company.lower()}",
                company=f"{company}",
                signal_type=sig_type,
                summary=summary,
                source_url=f"https://boards.greenhouse.io/{company.lower()}",
                fresh_hours=jitter_fresh,
                role_count=roles,
                verified_objective=jitter_fresh <= 72.0 and roles >= 2,
            )
        )
    return signals
