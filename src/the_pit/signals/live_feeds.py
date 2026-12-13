"""Live public B2B recruiting signals ($0, no API keys, standard library only).

Three signal families from the blueprint:
  * mandate  - fresh funding round and/or senior hire (Google News RSS)
  * bleed    - senior departure (Google News RSS)
  * overload - several senior roles open and no recruiter role listed on the
               company's public Greenhouse / Lever / Ashby job board

Only public, company-level information is collected. Executive names are never
stored in summaries; the source link carries the full story. Headline parsing is
heuristic: a headline that cannot be parsed is skipped, never guessed.
"""

from __future__ import annotations

import hashlib
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Callable

from the_pit.models import Signal
from the_pit.signals.seed_leads import LEADS

USER_AGENT = "ThePit-Scout/0.2 (public signals only)"

# How old a signal may be and still count as objectively fresh, per signal type.
MAX_AGE_HOURS: dict[str, float] = {
    "mandate": 24.0 * 60,
    "bleed": 24.0 * 45,
    "overload": 24.0 * 30,
}

DEFAULT_NEWS_QUERIES: list[str] = [
    '("Series A" OR "Series B" OR "Series C") raises hiring when:14d',
    '("appoints" OR "names") ("Chief Revenue Officer" OR "Chief Technology Officer" OR "VP of Engineering" OR "VP of Sales") when:14d',
    '("steps down" OR "departs") ("Chief Revenue Officer" OR "Chief Technology Officer" OR "VP of Sales") startup when:14d',
]

Fetch = Callable[[str], "bytes | None"]


def http_get(url: str, timeout: float = 8.0, max_bytes: int = 2_000_000) -> bytes | None:
    """GET a public URL. Returns None on any network or HTTP error."""
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read(max_bytes)
    except (urllib.error.URLError, TimeoutError, ValueError, OSError):
        return None


def stable_id(prefix: str, *parts: str) -> str:
    """Deterministic short id (Python's hash() changes between runs)."""
    digest = hashlib.sha1("|".join(parts).encode("utf-8")).hexdigest()[:12]
    return f"{prefix}-{digest}"


def _age_hours(then: datetime | None, now: datetime) -> float | None:
    if then is None:
        return None
    if then.tzinfo is None:
        then = then.replace(tzinfo=timezone.utc)
    return max(0.0, (now - then).total_seconds() / 3600.0)


# --------------------------------------------------------------------------
# Headline parsing (Google News RSS)
# --------------------------------------------------------------------------

_NAME = r"[A-Za-z0-9][\w&.'\u2019\-]*(?: [A-Za-z0-9][\w&.'\u2019\-]*){0,3}"
_ROLE = (
    r"(?i:chief [a-z]+ officer|cro|cto|cfo|coo|ceo|cmo|cpo|chro|ciso"
    r"|vp(?: of)? [a-z]+(?: [a-z]+)?|vice president(?: of)? [a-z]+(?: [a-z]+)?"
    r"|head of [a-z]+(?: [a-z]+)?)"
)
_STOP_FIRST = {
    "how", "why", "what", "when", "this", "these", "the", "a", "an", "new", "top",
    "best", "is", "are", "can", "will", "after", "as", "report", "exclusive",
}

FUNDING_RE = re.compile(
    rf"^(?P<company>{_NAME})\s+(?i:raises|raised|secures|secured|closes|closed|lands|nabs|bags|snags|banks)\b(?P<rest>.*)$"
)
APPOINT_RE = re.compile(
    rf"^(?P<company>{_NAME})\s+(?i:appoints|names|hires|taps|welcomes|adds|promotes)\b.*?\b(?i:as|to)\s+"
    rf"(?:(?i:its|new|first|a)\s+)*(?P<role>{_ROLE})"
)
DEPART_RE = re.compile(
    rf"^(?P<company>{_NAME})\s+(?:(?:'s|\u2019s)\s+)?(?P<role>{_ROLE})\b.*?\b"
    r"(?i:steps down|stepping down|departs|is leaving|leaves|exits|resigns|to leave|to depart)\b"
)
_ROUND_RE = re.compile(r"(?i)\b(pre-seed|seed|series [a-f])\b")
_AMOUNT_RE = re.compile(r"[$\u20ac\u00a3]\s?[\d.,]+\s?(?:[MBK]\b|million|billion)?", re.I)


_DESCRIPTORS = {"startup", "company", "firm", "unicorn", "maker", "scaleup", "scale-up", "vendor", "giant", "based"}


def _clean_company(raw: str) -> str | None:
    name = raw.strip(" ,:-\u2013\u2014'\"")
    words = name.split()
    # "Warsaw-Based Viktor" / "AI startup Viktor" -> "Viktor"
    for i in range(len(words) - 1, -1, -1):
        w = words[i].lower()
        if w in _DESCRIPTORS or w.endswith("-based"):
            words = words[i + 1 :]
            break
    name = " ".join(words).strip(" ,:-\u2013\u2014'\"")
    if not name or name.split()[0].lower() in _STOP_FIRST:
        return None
    return name


def _norm_role(raw: str) -> str:
    role = raw.strip().rstrip(",.")
    if len(role) <= 5:
        return role.upper()
    return role[0].upper() + role[1:]


def parse_news_title(title: str) -> dict | None:
    """Parse a headline into {company, signal_type, summary, role_count} or None."""
    text = title.strip()
    m = FUNDING_RE.match(text)
    if m:
        company = _clean_company(m.group("company"))
        rest = m.group("rest")
        round_m = _ROUND_RE.search(rest)
        amount_m = _AMOUNT_RE.search(rest)
        if company and (round_m or amount_m):
            bits = [b.group(0).strip() for b in (amount_m, round_m) if b]
            return {
                "company": company,
                "signal_type": "mandate",
                "summary": f"Raised {' '.join(bits)}; a hiring ramp usually follows a round.",
                "role_count": 2,
            }
    m = APPOINT_RE.match(text)
    if m:
        company = _clean_company(m.group("company"))
        if company:
            return {
                "company": company,
                "signal_type": "mandate",
                "summary": f"Appointed a new {_norm_role(m.group('role'))}; new leaders tend to build their teams.",
                "role_count": 2,
            }
    m = DEPART_RE.match(text)
    if m:
        company = _clean_company(m.group("company"))
        if company:
            return {
                "company": company,
                "signal_type": "bleed",
                "summary": f"{_norm_role(m.group('role'))} is stepping down; a backfill search is likely.",
                "role_count": 1,
            }
    return None


def collect_news_signals(
    queries: list[str] | None = None,
    fetch: Fetch = http_get,
    now: datetime | None = None,
    limit_per_query: int = 15,
) -> list[Signal]:
    """Fetch Google News RSS for each query and return parsed, de-duplicated signals."""
    now = now or datetime.now(timezone.utc)
    out: dict[str, Signal] = {}
    for query in queries or DEFAULT_NEWS_QUERIES:
        url = (
            "https://news.google.com/rss/search?q="
            + urllib.parse.quote_plus(query)
            + "&hl=en-US&gl=US&ceid=US:en"
        )
        raw = fetch(url)
        if raw is None:
            continue
        try:
            root = ET.fromstring(raw)
        except ET.ParseError:
            continue
        for item in root.findall("./channel/item")[:limit_per_query]:
            title = (item.findtext("title") or "").strip()
            link = (item.findtext("link") or "").strip()
            publisher = (item.findtext("source") or "").strip()
            if publisher and title.endswith(f" - {publisher}"):
                title = title[: -len(publisher) - 3].strip()
            parsed = parse_news_title(title)
            if not parsed or not link:
                continue
            published: datetime | None = None
            try:
                published = parsedate_to_datetime(item.findtext("pubDate") or "")
            except (TypeError, ValueError):
                pass
            age = _age_hours(published, now)
            if age is None:
                continue  # without a date we cannot call it fresh
            sig_type = parsed["signal_type"]
            sid = stable_id("news", parsed["company"].lower(), sig_type, link)
            out[sid] = Signal(
                signal_id=sid,
                company=parsed["company"],
                signal_type=sig_type,
                summary=parsed["summary"] + (f" ({publisher})" if publisher else ""),
                source_url=link,
                fresh_hours=round(age, 1),
                role_count=parsed["role_count"],
                verified_objective=age <= MAX_AGE_HOURS[sig_type],
                raw_payload={"headline": title, "publisher": publisher},
            )
    return list(out.values())


# --------------------------------------------------------------------------
# Public job boards (Greenhouse / Lever / Ashby)
# --------------------------------------------------------------------------

_SENIOR_RE = re.compile(
    r"(?i)\b(staff|principal|vp|vice president|head of|director|senior|sr\.?|lead|founding|chief)\b"
)
_TA_RE = re.compile(
    r"(?i)\b(recruiter|recruiting|talent acquisition|sourcer|talent partner|people partner|head of talent)\b"
)
BOARD_URLS = {
    "greenhouse": "https://boards.greenhouse.io/{slug}",
    "lever": "https://jobs.lever.co/{slug}",
    "ashby": "https://jobs.ashbyhq.com/{slug}",
}
_ATS_PATTERNS = {
    "greenhouse": re.compile(r"(?:boards|job-boards)\.greenhouse\.io/(?:embed/job_board\?for=)?([A-Za-z0-9_\-]+)"),
    "lever": re.compile(r"jobs\.lever\.co/([A-Za-z0-9_\-]+)"),
    "ashby": re.compile(r"jobs\.ashbyhq\.com/([A-Za-z0-9_\-.%]+)"),
}


def _parse_dt(value: object) -> datetime | None:
    if isinstance(value, (int, float)):  # epoch milliseconds (Lever)
        try:
            return datetime.fromtimestamp(value / 1000.0, tz=timezone.utc)
        except (OverflowError, OSError, ValueError):
            return None
    if isinstance(value, str) and value:
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    return None


def fetch_jobs(ats: str, slug: str, fetch: Fetch = http_get) -> list[dict] | None:
    """Return [{title, posted(datetime|None), url}] from a public board, or None on failure."""
    endpoints = {
        "greenhouse": f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs",
        "lever": f"https://api.lever.co/v0/postings/{slug}?mode=json",
        "ashby": f"https://api.ashbyhq.com/posting-api/job-board/{slug}",
    }
    if ats not in endpoints:
        return None
    raw = fetch(endpoints[ats])
    if raw is None:
        return None
    try:
        data = json.loads(raw.decode("utf-8", "replace"))
    except ValueError:
        return None
    jobs: list[dict] = []
    if ats == "greenhouse" and isinstance(data, dict):
        for j in data.get("jobs", []):
            jobs.append({"title": j.get("title") or "", "posted": _parse_dt(j.get("updated_at")), "url": j.get("absolute_url") or ""})
    elif ats == "lever" and isinstance(data, list):
        for j in data:
            jobs.append({"title": j.get("text") or "", "posted": _parse_dt(j.get("createdAt")), "url": j.get("hostedUrl") or ""})
    elif ats == "ashby" and isinstance(data, dict):
        for j in data.get("jobs", []):
            jobs.append({"title": j.get("title") or "", "posted": _parse_dt(j.get("publishedAt") or j.get("publishedDate")), "url": j.get("jobUrl") or ""})
    else:
        return None
    return jobs


def overload_signal(company: str, ats: str, slug: str, jobs: list[dict], now: datetime | None = None) -> Signal | None:
    """The Overload: 3+ senior roles in 30 days and no recruiter role on the board."""
    now = now or datetime.now(timezone.utc)
    if any(_TA_RE.search(j["title"]) for j in jobs):
        return None
    window = MAX_AGE_HOURS["overload"]
    senior: list[dict] = []
    for j in jobs:
        if not _SENIOR_RE.search(j["title"]):
            continue
        age = _age_hours(j["posted"], now)
        if age is None or age <= window:
            senior.append(j)
    if len(senior) < 3:
        return None
    ages = [a for a in (_age_hours(j["posted"], now) for j in senior) if a is not None]
    fresh = round(min(ages), 1) if ages else 24.0
    week = now.strftime("%G-W%V")
    sample = ", ".join(j["title"] for j in senior[:3])
    return Signal(
        signal_id=stable_id("ats", ats, slug, week),
        company=company,
        signal_type="overload",
        summary=f"{len(senior)} senior roles open on {ats.title()} (e.g. {sample}); no recruiter or talent role listed on the board.",
        source_url=BOARD_URLS[ats].format(slug=slug),
        fresh_hours=fresh,
        role_count=len(senior),
        verified_objective=fresh <= window,
        raw_payload={"total_jobs": len(jobs), "senior_count": len(senior), "ats": ats},
    )


def discover_ats(html: str) -> tuple[str, str] | None:
    """Find a company's Greenhouse/Lever/Ashby slug inside its careers page HTML."""
    for ats, pattern in _ATS_PATTERNS.items():
        m = pattern.search(html)
        if m and m.group(1).lower() not in {"embed", "api"}:
            return ats, m.group(1)
    return None


@dataclass
class WatchItem:
    company: str
    ats: str = ""
    slug: str = ""
    careers_url: str = ""


def load_watchlist(path: str | Path | None, fetch: Fetch = http_get) -> list[WatchItem]:
    """Load [{company, ats, slug} or {company, careers_url}] from a JSON file."""
    if not path or not Path(path).exists():
        return []
    try:
        entries = json.loads(Path(path).read_text(encoding="utf-8"))
    except ValueError:
        return []
    items: list[WatchItem] = []
    for e in entries if isinstance(entries, list) else []:
        item = WatchItem(
            company=str(e.get("company", "")).strip(),
            ats=str(e.get("ats", "")).lower(),
            slug=str(e.get("slug", "")),
            careers_url=str(e.get("careers_url", "")),
        )
        if item.company and not (item.ats and item.slug) and item.careers_url:
            raw = fetch(item.careers_url)
            found = discover_ats(raw.decode("utf-8", "replace")) if raw else None
            if found:
                item.ats, item.slug = found
        if item.company and item.ats and item.slug:
            items.append(item)
    return items


# --------------------------------------------------------------------------
# Seeds and the polling feed
# --------------------------------------------------------------------------

def seed_signals(now: datetime | None = None) -> list[Signal]:
    """Signals for the hand-verified leads in seed_leads.py, aged from their publish date."""
    now = now or datetime.now(timezone.utc)
    out: list[Signal] = []
    for lead in LEADS:
        published = datetime.fromisoformat(lead["published"]).replace(tzinfo=timezone.utc)
        age = _age_hours(published + timedelta(hours=12), now) or 0.0
        sig_type = lead["signal_type"]
        out.append(
            Signal(
                signal_id=stable_id("seed", lead["company"].lower(), sig_type, lead["published"]),
                company=lead["company"],
                signal_type=sig_type,
                summary=lead["summary"],
                source_url=lead["source_url"],
                fresh_hours=round(age, 1),
                role_count=int(lead.get("role_count", 1)),
                verified_objective=age <= MAX_AGE_HOURS[sig_type],
                raw_payload={"seed": True, "published": lead["published"]},
            )
        )
    return out


class LiveFeed:
    """Polls public feeds on a schedule and hands the engine a few new signals per tick."""

    def __init__(
        self,
        watchlist: list[WatchItem] | None = None,
        news_queries: list[str] | None = None,
        refresh_seconds: float = 1800.0,
        batch_size: int = 6,
        fetch: Fetch = http_get,
        clock: Callable[[], float] = time.time,
        sleep: Callable[[float], None] = time.sleep,
        known_ids: set[str] | None = None,
        include_seeds: bool = True,
        verify_urls: bool = False,
    ) -> None:
        self.watchlist = watchlist or []
        self.news_queries = news_queries
        self.refresh_seconds = refresh_seconds
        self.batch_size = batch_size
        self.fetch = fetch
        self.clock = clock
        self.sleep = sleep
        self.seen: set[str] = set(known_ids or ())
        self.include_seeds = include_seeds
        self.verify_urls = verify_urls
        self.queue: list[Signal] = []
        self.last_refresh: float | None = None
        self.stats = {"refreshes": 0, "queued": 0, "dropped_stale": 0, "dropped_dead": 0}

    def _alive(self, url: str) -> bool:
        if "news.google.com" in url:
            return True  # redirect links cannot be probed reliably
        return self.fetch(url) is not None

    def _gather(self, now: datetime) -> list[Signal]:
        found: list[Signal] = []
        if self.include_seeds:
            found += seed_signals(now)
        found += collect_news_signals(self.news_queries, self.fetch, now)
        for item in self.watchlist:
            jobs = fetch_jobs(item.ats, item.slug, self.fetch)
            self.sleep(0.25)  # be polite to public endpoints
            if jobs:
                sig = overload_signal(item.company, item.ats, item.slug, jobs, now)
                if sig:
                    found.append(sig)
        return found

    def refresh(self) -> int:
        """Pull all feeds now; queue new, fresh, live signals. Returns how many were queued."""
        now = datetime.fromtimestamp(self.clock(), tz=timezone.utc)
        fresh: list[Signal] = []
        for sig in self._gather(now):
            if sig.signal_id in self.seen:
                continue
            self.seen.add(sig.signal_id)
            if not sig.verified_objective:
                self.stats["dropped_stale"] += 1
                continue
            if self.verify_urls and not self._alive(sig.source_url):
                self.stats["dropped_dead"] += 1
                continue
            fresh.append(sig)
        fresh.sort(key=lambda s: s.fresh_hours)
        self.queue.extend(fresh)
        self.last_refresh = self.clock()
        self.stats["refreshes"] += 1
        self.stats["queued"] += len(fresh)
        return len(fresh)

    def poll(self, force: bool = False) -> list[Signal]:
        """Refresh if due, then release up to batch_size queued signals."""
        due = self.last_refresh is None or (self.clock() - self.last_refresh) >= self.refresh_seconds
        if force or due:
            self.refresh()
        batch, self.queue = self.queue[: self.batch_size], self.queue[self.batch_size :]
        return batch
