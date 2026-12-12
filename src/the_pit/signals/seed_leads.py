"""Hand-verified real leads (hunted 11 Dec 2026) used to seed the buyer board.

Company-level facts only, each taken from public press coverage. Role titles are
listed, individual names are not. Freshness is computed from `published`, so these
age out on their own once past the signal-type window in live_feeds.MAX_AGE_HOURS.
"""

from __future__ import annotations

LEADS: list[dict] = [
    {
        "company": "Model ML",
        "signal_type": "mandate",
        "summary": "Closed a $250M Series B (General Atlantic, QED) and opened a new 16,183 sq ft New York HQ; plans 250 hires there over 12 months, plus a Sydney office in Q1 2027 (20 hires).",
        "source_url": "https://ffnews.com/news/model-ml-opens-nyc-hq-on-bryant-park-6x-the-size-of-its-last-office-ed62b57c",
        "published": "2026-12-07",
        "role_count": 6,
    },
    {
        "company": "Conduct",
        "signal_type": "mandate",
        "summary": "Raised a $100M Series B led by ICONIQ at a $1.35B valuation; expanding engineering and customer teams in London and New York.",
        "source_url": "https://www.thesaasnews.com/news/conduct-raises-100m-series-b/",
        "published": "2026-12-10",
        "role_count": 4,
    },
    {
        "company": "Brain Co.",
        "signal_type": "mandate",
        "summary": "Raised a $150M Series B led by Kleiner Perkins at a $1B valuation; expanding engineering and deployment teams and growing internationally.",
        "source_url": "https://thesaasnews.com/news/brain-co-raises-150m-series-b",
        "published": "2026-12-08",
        "role_count": 4,
    },
    {
        "company": "gaiia",
        "signal_type": "mandate",
        "summary": "Expanded its Series B to $62.5M (JMI Equity, Inovia); hiring engineering talent across the US, UK and Europe.",
        "source_url": "https://www.thesaasnews.com/news/gaiia-expands-series-b-to-us-62-5-million/",
        "published": "2026-12-01",
        "role_count": 3,
    },
    {
        "company": "Opmed",
        "signal_type": "mandate",
        "summary": "Raised a $30M Series B led by Viola Growth; using the funds to expand to more health systems and drive hiring across the company.",
        "source_url": "https://thesaasnews.com/news/opmed-raises-30m-series-b",
        "published": "2026-12-08",
        "role_count": 3,
    },
    {
        "company": "Karman Industries",
        "signal_type": "mandate",
        "summary": "Raised a $320M Series B at a $1.6B valuation; hiring engineers and manufacturing workers around Los Angeles for a new 150,000 sq ft Torrance factory (hardware, not software).",
        "source_url": "https://jbiznews.com/karman-raises-320-million-to-cool-ai-data-centers/",
        "published": "2026-12-11",
        "role_count": 3,
    },
    {
        "company": "ContextPath",
        "signal_type": "mandate",
        "summary": "15-person startup raised $6.5M led by DIG Ventures; plans to hire engineers and researchers and build a sales team beyond its two founders.",
        "source_url": "https://news.crunchbase.com/ai/contextpath-enterprise-ai-sabir-alizada-majdi-haouech-meta/",
        "published": "2026-12-10",
        "role_count": 3,
    },
    {
        "company": "Finite State",
        "signal_type": "mandate",
        "summary": "Appointed a new Chief Revenue Officer following its $27M Series C, to scale global growth in product security.",
        "source_url": "https://www.businesswire.com/news/home/20261117765151/en/Finite-State-Appoints-Mukesh-Singh-as-Chief-Revenue-Officer-to-Scale-Global-Growth-in-Product-Security",
        "published": "2026-11-17",
        "role_count": 2,
    },
    {
        "company": "Sanas",
        "signal_type": "mandate",
        "summary": "New Chief Revenue Officer joined as annual recurring revenue grew 5x in two years; a go-to-market build-out is likely to follow.",
        "source_url": "https://www.morningstar.com/news/accesswire/1548113msn/sanas-names-former-five9-president-and-cro-dan-burkland-chief-revenue-officer-as-annual-recurring-revenue-grows-5x-in-two-years",
        "published": "2026-12-02",
        "role_count": 2,
    },
    {
        "company": "Smallest AI",
        "signal_type": "mandate",
        "summary": "Appointed a third co-founder as Chief Revenue Officer after revenue grew more than 20x; investors tie the move to its next commercial expansion.",
        "source_url": "https://itbrief.news/story/smallest-ai-names-anant-singh-as-co-founder-chief-revenue-officer",
        "published": "2026-12-09",
        "role_count": 2,
    },
    {
        "company": "Stacks",
        "signal_type": "bleed",
        "summary": "Chief Operating Officer stepped down after a two-year tenure (announced 1 Dec); UK accounting-AI platform, so a COO backfill is likely.",
        "source_url": "https://www.fintechfutures.com/job-cuts-new-hires/stacks-coo-farid-sedjelmaci-departure",
        "published": "2026-12-01",
        "role_count": 1,
    },
]
