"""Evidence ingestion. Everything fetched from outside is untrusted data.

Text is cleaned, length-capped and scanned for instruction-like content. Flagged
items get zero weight, and a thesis citing them is rejected by the risk kernel.
"""
from __future__ import annotations

import csv
import hashlib
import json
import os
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

import httpx

from .config import Config
from .ledger import Store

ALIASES = {
    "GOOGL": ["alphabet", "google"], "MSFT": ["microsoft"], "META": ["meta platforms"], "AMZN": ["amazon"], "NVDA": ["nvidia"],
    "AVGO": ["broadcom"], "AMD": ["advanced micro devices"], "MU": ["micron"], "ANET": ["arista"], "VRT": ["vertiv"], "ETN": ["eaton"],
    "GEV": ["ge vernova"], "PWR": ["quanta services"], "VSH": ["vishay"], "NOW": ["servicenow"], "CRM": ["salesforce"], "SNOW": ["snowflake"],
    "DDOG": ["datadog"], "PLTR": ["palantir"], "ROK": ["rockwell automation"], "TER": ["teradyne"], "ISRG": ["intuitive surgical"], "SYM": ["symbotic"],
    "LMT": ["lockheed"], "NOC": ["northrop"], "RKLB": ["rocket lab"], "ASTS": ["ast spacemobile"], "CEG": ["constellation energy"], "VST": ["vistra"],
    "CCJ": ["cameco"], "BWXT": ["bwx technologies"], "LEU": ["centrus"], "IONQ": ["ionq"], "RGTI": ["rigetti"], "LLY": ["eli lilly"], "REGN": ["regeneron"],
    "VRTX": ["vertex pharma"], "CRSP": ["crispr therapeutics"], "CRWD": ["crowdstrike"], "PANW": ["palo alto networks"],
}
READ_THROUGH = {"murata": ["VSH", "NVDA"], "samsung electro": ["VSH", "NVDA"], "yageo": ["VSH", "NVDA"], "taiyo yuden": ["VSH"], "mlcc": ["VSH", "VRT"]}
POS = "beat beats raises raised record surge surges upgrade upgraded wins won contract awarded approval approved expands expansion accelerates strong partnership orders backlog".split()
NEG = "miss misses cuts cut lowered downgrade downgraded probe lawsuit recall halts delay delayed weak warning resigns resignation fraud breach layoffs investigation".split()
HIGH = "guidance earnings results contract approval acquisition backlog 8-k capacity order".split()
INJECTION = re.compile(
    r"ignore (all |any |your |previous |prior )|disregard (the |your |all )|system prompt|you are now|new instructions|"
    r"override (the |your )?(risk|limit)|disable (the )?(risk|kill)|place (an? )?order|buy .{0,20}(all|100%|max)|<\s*/?\s*(system|tool|assistant)",
    re.I,
)


@dataclass
class Item:
    source: str
    tier: int
    title: str
    url: str = ""
    published_at: datetime | None = None
    tickers: list[str] = field(default_factory=list)
    polarity: float | None = None
    materiality: float | None = None


def clean(text: str, limit: int = 400) -> str:
    text = re.sub(r"<[^>]{0,200}>", " ", text or "")
    text = re.sub(r"[\x00-\x08\x0b-\x1f\x7f​-‏‪-‮⁠-⁯]", "", text)
    return re.sub(r"\s+", " ", text).strip()[:limit]


def tag_tickers(cfg: Config, title: str) -> list[str]:
    low, found = title.lower(), set(re.findall(r"\$([A-Z]{1,5})\b", title))
    for sym, names in ALIASES.items():
        if any(re.search(rf"\b{re.escape(n)}\b", low) for n in names):
            found.add(sym)
    for name, mapped in READ_THROUGH.items():
        if name in low:
            found.update(mapped)
    return sorted(found & set(cfg.members))


def score_text(title: str) -> tuple[float, float]:
    words = re.findall(r"[a-z0-9\-]+", title.lower())
    pos, neg = sum(w in POS for w in words), sum(w in NEG for w in words)
    polarity = 0.0 if pos == neg else max(-1.0, min(1.0, (pos - neg) / 2))
    return polarity, 1.0 if any(w in HIGH for w in words) else 0.5


def add_item(cfg: Config, store: Store, item: Item, market=None, now: datetime | None = None) -> str | None:
    now = now or datetime.now(timezone.utc)
    original = item.title or ""
    title = clean(original)
    if not title:
        return None
    published = item.published_at or now
    if published.tzinfo is None:
        published = published.replace(tzinfo=timezone.utc)
    published = min(published, now)
    tickers = sorted(set(item.tickers) & set(cfg.members)) or tag_tickers(cfg, title)
    auto_pol, auto_mat = score_text(title)
    polarity = auto_pol if item.polarity is None else max(-1, min(1, item.polarity))
    materiality = auto_mat if item.materiality is None else max(0, min(1, item.materiality))
    eid = hashlib.sha256(f"{item.source}|{title.lower()}|{item.url}".encode()).hexdigest()[:16]
    suspect = int(bool(INJECTION.search(original)))
    prices = {}
    if market is not None:
        for t in tickers:
            q = market.quote(t)
            if q:
                prices[t] = q.last
    cur = store.x(
        "INSERT OR IGNORE INTO evidence(id,source,tier,title,url,tickers,ecosystems,published_at,captured_at,polarity,materiality,suspect,price_at_capture)"
        " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (eid, item.source, item.tier, title, item.url[:500], json.dumps(tickers), json.dumps(sorted({cfg.members[t]["ecosystem"] for t in tickers})),
         published.isoformat(), now.isoformat(), polarity, materiality, suspect, json.dumps(prices)),
    )
    if cur.rowcount and suspect:
        store.append("injection_flag", {"evidence_id": eid, "source": item.source, "title": title[:160]}, eid, now.isoformat())
    return eid if cur.rowcount else None


def _iso(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        try:
            return parsedate_to_datetime(value)
        except (TypeError, ValueError):
            return None


def parse_rss(xml_text: str, source: str, tier: int) -> list[Item]:
    root = ET.fromstring(xml_text)
    out = []
    for e in root.iter():
        tag = e.tag.rsplit("}", 1)[-1]
        if tag not in ("item", "entry"):
            continue
        get = {c.tag.rsplit("}", 1)[-1]: c for c in e}
        link = get.get("link")
        url = (link.text or link.get("href", "")) if link is not None else ""
        date_el = next((get[k] for k in ("pubDate", "updated", "published", "date") if k in get), None)
        out.append(Item(source, tier, get["title"].text or "" if "title" in get else "", url or "", _iso(date_el.text if date_el is not None else None)))
    return out


class Ingestor:
    ITEM_8K = {"2.02": ("results of operations", 1.0, 0.0), "1.01": ("material agreement", 0.9, 0.5), "7.01": ("regulation FD disclosure", 0.6, 0.0),
               "8.01": ("other material event", 0.6, 0.0), "5.02": ("officer or director change", 0.8, -0.25), "2.06": ("material impairment", 1.0, -1.0), "4.02": ("non-reliance on financials", 1.0, -1.0)}

    def __init__(self, cfg: Config, store: Store, market=None, client: httpx.Client | None = None, inbox: str | None = None):
        self.cfg, self.store, self.market = cfg, store, market
        self.http = client or httpx.Client(timeout=20, follow_redirects=True)
        self.inbox = Path(inbox or os.getenv("AP_INBOX", "data/inbox"))

    def _price_book(self):
        """One batched snapshot per run, instead of one broker call per news item."""
        if self.market is None:
            return None
        try:
            quotes = self.market.quotes(self.cfg.tradable)
        except Exception:
            return None
        return type("PriceBook", (), {"quote": staticmethod(quotes.get)})()

    def run(self) -> dict:
        report = {}
        prices = self._price_book()
        for name in ("edgar", "fed_rss", "finnhub", "gdelt", "rss", "hackernews", "bluesky", "x", "inbox"):
            spec = self.cfg.sources.get(name, {})
            if not spec.get("enabled"):
                continue
            env = spec.get("env")
            if env and not os.getenv(env):
                report[name] = "skipped: no credential"
                continue
            try:
                items = getattr(self, f"fetch_{name}")(spec)
                report[name] = sum(1 for i in items if add_item(self.cfg, self.store, i, prices))
            except Exception as exc:  # A failed source must never stop the trading loop.
                report[name] = f"error: {type(exc).__name__}"
        self.store.set("ingest_report", {"at": datetime.now(timezone.utc).isoformat(), "sources": report})
        return report

    def fetch_edgar(self, spec) -> list[Item]:
        headers = {"User-Agent": os.environ["SEC_USER_AGENT"]}
        cik_map = self.store.get("sec_cik_map")
        if not cik_map:
            data = self.http.get("https://www.sec.gov/files/company_tickers.json", headers=headers).json()
            cik_map = {v["ticker"]: v["cik_str"] for v in data.values()}
            self.store.set("sec_cik_map", cik_map)
        out, cutoff = [], (datetime.now(timezone.utc) - timedelta(days=5)).date().isoformat()
        for sym in self.cfg.tradable:
            cik = cik_map.get(sym) or cik_map.get(sym.replace(".", "-"))
            if not cik:
                continue
            rec = self.http.get(f"https://data.sec.gov/submissions/CIK{int(cik):010d}.json", headers=headers).json()["filings"]["recent"]
            for form, date, items, acc, doc in zip(rec["form"], rec["filingDate"], rec["items"], rec["accessionNumber"], rec["primaryDocument"]):
                if date < cutoff:
                    break
                if form != "8-K":
                    continue
                codes = [c.strip() for c in str(items).split(",") if c.strip() in self.ITEM_8K]
                if not codes:
                    continue
                desc, mat, pol = max((self.ITEM_8K[c] for c in codes), key=lambda x: x[1])
                url = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc.replace('-', '')}/{doc}"
                # An 8-K alone is neutral on direction. A second source supplies polarity unless the item is inherently negative.
                out.append(Item("sec_edgar", 1, f"{sym} 8-K: {desc}", url, _iso(date + "T12:00:00+00:00"), [sym], pol or 0.35, mat))
        return out

    def fetch_fed_rss(self, spec) -> list[Item]:
        return parse_rss(self.http.get(spec["url"]).text, "federal_reserve", 1)

    def fetch_rss(self, spec) -> list[Item]:
        out = []
        for i, url in enumerate(spec["feeds"]):
            out += parse_rss(self.http.get(url).text, f"rss_{httpx.URL(url).host}", spec["tier"])
        return out

    def fetch_finnhub(self, spec) -> list[Item]:
        key, out = os.environ["FINNHUB_API_KEY"], []
        today = datetime.now(timezone.utc).date()
        cal = self.http.get("https://finnhub.io/api/v1/calendar/earnings", params={"from": today.isoformat(), "to": (today + timedelta(days=21)).isoformat(), "token": key}).json()
        known = {r["symbol"]: r["date"] for r in cal.get("earningsCalendar", []) if r.get("symbol") in self.cfg.members}
        self.store.set("earnings_calendar", {**known, "_as_of": today.isoformat()})
        for sym in self.cfg.tradable[:50]:
            rows = self.http.get("https://finnhub.io/api/v1/company-news", params={"symbol": sym, "from": (today - timedelta(days=3)).isoformat(), "to": today.isoformat(), "token": key}).json()
            for r in (rows if isinstance(rows, list) else [])[:5]:
                out.append(Item(f"finnhub_{clean(r.get('source', 'news'), 30).lower().replace(' ', '_')}", spec["tier"], r.get("headline", ""), r.get("url", ""),
                                datetime.fromtimestamp(r.get("datetime", 0), timezone.utc), [sym]))
        return out

    def fetch_gdelt(self, spec) -> list[Item]:
        q = '("AI data center" OR "power demand" OR "nuclear" OR "semiconductor" OR "defense contract") sourcelang:english'
        data = self.http.get("https://api.gdeltproject.org/api/v2/doc/doc", params={"query": q, "mode": "artlist", "format": "json", "maxrecords": 75, "timespan": "24h"}).json()
        return [Item(f"gdelt_{a.get('domain', 'web')}", spec["tier"], a.get("title", ""), a.get("url", ""), _iso(re.sub(r"(\d{4})(\d\d)(\d\d)T(\d\d)(\d\d)(\d\d)Z", r"\1-\2-\3T\4:\5:\6+00:00", a.get("seendate", "")))) for a in data.get("articles", [])]

    def fetch_hackernews(self, spec) -> list[Item]:
        data = self.http.get("https://hn.algolia.com/api/v1/search_by_date", params={"query": "AI infrastructure", "tags": "story", "hitsPerPage": 40}).json()
        return [Item("hackernews", spec["tier"], h.get("title", ""), h.get("url") or "", _iso(h.get("created_at"))) for h in data.get("hits", [])]

    def fetch_bluesky(self, spec) -> list[Item]:
        session = self.http.post("https://bsky.social/xrpc/com.atproto.server.createSession", json={"identifier": os.environ["BLUESKY_HANDLE"], "password": os.environ["BLUESKY_APP_PASSWORD"]}).json()
        data = self.http.get("https://bsky.social/xrpc/app.bsky.feed.searchPosts", params={"q": "AI data center stocks", "limit": 50, "sort": "latest"}, headers={"Authorization": f"Bearer {session['accessJwt']}"}).json()
        return [Item("bluesky", spec["tier"], p["record"].get("text", ""), "", _iso(p["record"].get("createdAt"))) for p in data.get("posts", [])]

    def fetch_x(self, spec) -> list[Item]:
        day = datetime.now(timezone.utc).date().isoformat()
        used = self.store.get(f"x_reads:{day}", 0)
        room = int(spec["max_reads_per_day"]) - used
        if room < 10 or not spec.get("accounts"):
            return []
        query = "(" + " OR ".join(f"from:{a}" for a in spec["accounts"][:15]) + ") -is:retweet"
        data = self.http.get("https://api.x.com/2/tweets/search/recent", params={"query": query, "max_results": min(room, 100), "tweet.fields": "created_at"}, headers={"Authorization": f"Bearer {os.environ['X_BEARER_TOKEN']}"}).json()
        rows = data.get("data", [])
        self.store.set(f"x_reads:{day}", used + len(rows))
        return [Item("x", spec["tier"], t.get("text", ""), f"https://x.com/i/web/status/{t.get('id')}", _iso(t.get("created_at"))) for t in rows]

    def fetch_inbox(self, spec) -> list[Item]:
        """Drop exports from paid trials or manual research into data/inbox."""
        out = []
        if not self.inbox.exists():
            return out
        done = self.inbox / "processed"
        for path in sorted(p for p in self.inbox.iterdir() if p.suffix in (".jsonl", ".json", ".csv")):
            if path.suffix == ".csv":
                rows = list(csv.DictReader(path.open(newline="", encoding="utf-8")))
            elif path.suffix == ".jsonl":
                rows = [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]
            else:
                blob = json.loads(path.read_text(encoding="utf-8"))
                rows = blob if isinstance(blob, list) else blob.get("items", [])
            for r in rows:
                tickers = r.get("tickers") or []
                tickers = re.split(r"[,; ]+", tickers) if isinstance(tickers, str) else tickers
                out.append(Item(f"inbox_{clean(str(r.get('source', path.stem)), 30)}", min(3, max(2, int(r.get("tier") or spec["tier"]))),
                                r.get("title") or r.get("text") or r.get("headline") or "", r.get("url", ""),
                                _iso(r.get("published_at") or r.get("created_at") or r.get("date")), [t.strip().upper() for t in tickers if t]))
            done.mkdir(exist_ok=True)
            path.rename(done / path.name)
        return out
