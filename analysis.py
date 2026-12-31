#!/usr/bin/env python3
"""The market note the page publishes: what moved the Nifty, why, and what to watch.

This is not the model. `daily.py` produces the probabilities and the close levels, and nothing
here recomputes or edits them: the note reads the published `web/data/nifty.json` and quotes it.
What this file adds is the part the model cannot say, the cause and effect around the number.

How it is built, and what it refuses to do:

* Every number in the note is measured. Prices come from the same Yahoo Finance chart endpoint
  the model uses, so the note has no second market-data dependency. Headlines come from public
  RSS feeds and are linked, dated and attributed, never paraphrased into a claim.
* Cause is labelled as judgment. A cross-asset move is a fact; that it explains the Nifty's move
  is an inference, and each one is written as an inference with the channel it travels through
  (oil into import bill and inflation, US yields into the discount rate on expensive equities,
  the rupee into exporters' earnings), not as a discovered cause.
* Nothing is invented to fill a gap. When a source is missing or late, the note says which one
  and what that costs the reader, and still publishes.
* The previous call is kept and checked. A pre-open note names the session it is for; once that
  session closes, the next note compares the call with the outcome and says plainly when it was
  wrong and which measured signal it underweighted.

Usage:
  python3 analysis.py pre-open     # before the 09:15 IST open
  python3 analysis.py post-close   # after the 15:30 IST close
  python3 analysis.py              # the slot the clock is in

It writes `runs/<date>-<slot>-analysis.json` and prints a summary. `run_analysis.py` is the one
command that also publishes it to the page.
"""
from __future__ import annotations

import datetime as dt
import html
import http.cookiejar
import json
import re
import sys
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from decimal import ROUND_HALF_UP, Decimal
from email.utils import parsedate_to_datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
RUNS = HERE / "runs"
MODEL_FILE = HERE / "web" / "data" / "nifty.json"
HISTORY_FILE = HERE / "web" / "data" / "analysis_history.json"

USER_AGENT = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"

# The NSE equity holidays, the same list make_publish.py carries: 2026, then 2027 from the annual
# circular of 22 December 2026. A year is added here each December when the exchange publishes the
# next list; until it is, that year falls back to weekdays only, which treats a holiday as a
# session. Both lists have to be updated together.
NSE_HOLIDAYS = {
    "2026-01-26", "2026-03-03", "2026-03-26", "2026-03-31", "2026-04-03", "2026-04-14",
    "2026-05-01", "2026-05-28", "2026-06-26", "2026-09-14", "2026-10-02", "2026-10-20",
    "2026-11-10", "2026-11-24", "2026-12-25",
    # 2027, from NSE circular NSE/CMTR/78111 (22 Dec 2026). BSE's notice for the same year,
    # 20261222-8, lists the same ten dates. The nine that fall on a weekend are left out: they
    # take nothing away from a weekday that would otherwise be a session.
    "2027-01-26", "2027-03-10", "2027-03-22", "2027-03-26", "2027-04-14",
    "2027-04-15", "2027-04-19", "2027-05-17", "2027-06-16", "2027-10-29",
}

# What each symbol is called in the note, and which market it belongs to. The Indian ones are
# read for the session that closed; the world ones are read for the overnight move that the
# Indian open reacts to.
INDIA_SYMBOLS = {
    "nifty": ("^NSEI", "Nifty 50"),
    "vix": ("^INDIAVIX", "India VIX"),
    "bank": ("^NSEBANK", "Nifty Bank"),
    "it": ("^CNXIT", "Nifty IT"),
    "auto": ("^CNXAUTO", "Nifty Auto"),
    "fmcg": ("^CNXFMCG", "Nifty FMCG"),
    "metal": ("^CNXMETAL", "Nifty Metal"),
    "pharma": ("^CNXPHARMA", "Nifty Pharma"),
    "energy": ("^CNXENERGY", "Nifty Energy"),
    "realty": ("^CNXREALTY", "Nifty Realty"),
    "psubank": ("^CNXPSUBANK", "Nifty PSU Bank"),
}
WORLD_SYMBOLS = {
    "spx": ("^GSPC", "S&P 500"),
    "ndq": ("^IXIC", "Nasdaq Composite"),
    "tnx": ("^TNX", "US 10-year yield"),
    "dxy": ("DX-Y.NYB", "Dollar index"),
    "usdinr": ("INR=X", "USD/INR"),
    "brent": ("BZ=F", "Brent crude"),
    "gold": ("GC=F", "Gold"),
}

FEEDS = {
    "Economic Times - Markets": "https://economictimes.indiatimes.com/markets/rssfeeds/1977021501.cms",
    "Economic Times - Stocks": "https://economictimes.indiatimes.com/markets/stocks/rssfeeds/2146842.cms",
    "Business Standard - Markets": "https://www.business-standard.com/rss/markets-106.rss",
    "Mint - Markets": "https://www.livemint.com/rss/markets",
    "The Hindu BusinessLine - Markets": "https://www.thehindubusinessline.com/markets/feeder/default.rss",
    "NDTV Profit": "https://feeds.feedburner.com/ndtvprofit-latest",
    "Moneycontrol - Markets": "https://www.moneycontrol.com/rss/marketreports.xml",
    "CNBC - World Markets": "https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=100003114",
}


def is_session(day: dt.date) -> bool:
    return day.weekday() < 5 and day.isoformat() not in NSE_HOLIDAYS


def last_session_on_or_before(day: dt.date) -> dt.date:
    for _ in range(30):
        if is_session(day):
            return day
        day -= dt.timedelta(days=1)
    raise SystemExit(f"no trading session found before {day}")


def next_session_after(day: dt.date) -> dt.date:
    day += dt.timedelta(days=1)
    for _ in range(30):
        if is_session(day):
            return day
        day += dt.timedelta(days=1)
    raise SystemExit(f"no trading session found after {day}")


def pct0(value: float) -> str:
    """A probability as a whole percent, a half rounded up.

    The page's card uses Math.round, which rounds a half up; Python's :.0% rounds a half to even.
    On 30 December 2026 a 12.5% chance read "13%" in the card and "12%" in the note's own prose,
    from the same number. One of them had to move, and half up is what a reader expects.
    """
    return f"{Decimal(repr(value * 100)).quantize(Decimal('1'), rounding=ROUND_HALF_UP)}%"


def with_late_bar(result: dict, out: dict[dt.date, float], now: dt.datetime) -> dict[dt.date, float]:
    """The closes, with the feed's own last price standing in for a bar it has not filled yet.

    Yahoo sometimes leaves the latest daily bar blank until well after the close: on 29 December
    it answered with bars through the 24th while its own meta block carried the 28th's close. The
    model fills that gap from the same field, so without this the note was written a session behind
    the numbers it was quoting. Only outside market hours, and only for a day the bars do not have.
    """
    meta = result.get("meta") or {}
    price, stamp = meta.get("regularMarketPrice"), meta.get("regularMarketTime")
    if not price or not stamp or not out:
        return out
    day = dt.datetime.fromtimestamp(stamp, IST).date()
    minutes = now.hour * 60 + now.minute
    if day > max(out) and (minutes < 9 * 60 + 15 or minutes >= 15 * 60 + 30):
        out = dict(out)
        out[day] = float(price)
    return out


def get(symbol: str, attempts: int = 2, timeout: int = 10) -> list[tuple[dt.date, float]]:
    """Daily closes for one symbol, oldest first.

    The query is the one `daily.py` uses, character for character: the same period window, the
    same interval, the same user agent. That matters. Yahoo rate-limits the `range=` form of this
    endpoint from datacenter addresses while answering the period form, and the model's fetch is
    the proof of which one works from a runner. The second host is the fallback when the first
    refuses.

    The timeout is short on purpose: a note that names a missing symbol is worth more than a job
    sitting on a stalled socket.
    """
    quoted = urllib.parse.quote(symbol, safe="")
    err: Exception | None = None
    for host in ("query1.finance.yahoo.com", "query2.finance.yahoo.com"):
        url = (f"https://{host}/v8/finance/chart/{quoted}"
               f"?period1=1000000000&period2=1896600000&interval=1d")
        tries = attempts if host.startswith("query1") else 1
        for attempt in range(tries):
            if attempt:
                time.sleep(2)  # a 429 is a rate limit, not a broken symbol
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
                with urllib.request.urlopen(req, timeout=timeout) as fh:
                    payload = json.load(fh)
                result = payload["chart"]["result"][0]
                stamps = result["timestamp"]
                closes = result["indicators"]["quote"][0]["close"]
                out: dict[dt.date, float] = {}
                for stamp, close in zip(stamps, closes, strict=False):
                    if close is None:
                        continue
                    out[dt.datetime.fromtimestamp(stamp, IST).date()] = float(close)
                series = sorted(with_late_bar(result, out, dt.datetime.now(IST)).items())
                if not series:
                    raise ValueError(f"{symbol} returned no closes")
                return series
            except Exception as exc:  # the last error is what gets raised
                err = exc
    raise RuntimeError(f"could not fetch {symbol}: {err}")


def pct(series: list[tuple[dt.date, float]], n: int = 1) -> float | None:
    """Percent change over the last `n` sessions."""
    if len(series) <= n:
        return None
    now, then = series[-1][1], series[-1 - n][1]
    if not then:
        return None
    return (now / then - 1) * 100


def delta(series: list[tuple[dt.date, float]], n: int = 1) -> float | None:
    """Absolute change over the last `n` sessions."""
    if len(series) <= n:
        return None
    return series[-1][1] - series[-1 - n][1]


def level(series: list[tuple[dt.date, float]]) -> float:
    return series[-1][1]


def day_of(series: list[tuple[dt.date, float]]) -> dt.date:
    return series[-1][0]


def signed(x: float | None, deadband: float) -> int:
    """-1, 0 or 1, with a deadband so noise is not read as a signal."""
    if x is None or abs(x) < deadband:
        return 0
    return 1 if x > 0 else -1


def fmt_inr(x: float) -> str:
    """Indian digit grouping: 25,280.40 and 12,34,567.50 (lakh and crore, not thousands)."""
    whole, _, frac = f"{abs(x):.2f}".partition(".")
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        whole = ",".join([*groups, tail])
    return ("-" if x < 0 else "") + whole + "." + frac


def fmt_level(x: float) -> str:
    """A model level: Indian grouping, no cents, because the levels are whole points."""
    return fmt_inr(float(x)).replace(".00", "")


def pct_text(x: float | None, places: int = 2) -> str:
    if x is None:
        return "not available"
    return f"{x:+.{places}f}%"


# ---------------------------------------------------------------------------------------------
# Headlines
# ---------------------------------------------------------------------------------------------

THEMES = [
    ("Rates and policy", ("rbi", "repo", "rate cut", "rate hike", "monetary policy", "inflation",
                          "cpi", "wpi", "fiscal", "budget", "gst", "policy")),
    ("Oil and energy", ("crude", "brent", "opec", "oil", "lng", "petrol", "diesel", "gas price")),
    ("Foreign flows", ("fii", "fpi", "foreign investor", "block deal", "bulk deal", "stake sale",
                       "inflow", "outflow")),
    ("Earnings", ("q3", "q4", "results", "profit", "revenue", "earnings", "margin", "guidance",
                  "net loss", "beats", "misses")),
    ("Global and geopolitics", ("fed", "powell", "tariff", "china", "trump", "war", "sanction",
                                "trade deal", "dollar index", "wall street", "nasdaq", "s&p")),
    ("Rupee", ("rupee", "forex", "currency", "usd/inr", "dollar")),
    ("Banks and financials", ("bank", "nbfc", "loan", "credit growth", "npa", "hdfc", "icici",
                              "sbi", "axis bank", "kotak")),
    ("Technology", ("infosys", "tcs", "wipro", "hcl", "tech mahindra", "it sector", "software",
                    "semiconductor", "artificial intelligence", "ai ") ),
    ("Primary market", ("ipo", "listing", "sme ipo", "qip", "offer for sale", "anchor investor")),
    ("Autos and consumption", ("auto", "ev ", "vehicle", "sales", "consumer demand", "retail sales")),
    ("Metals and commodities", ("steel", "metal", "gold", "silver", "aluminium", "copper", "zinc")),
    ("Realty and infrastructure", ("realty", "housing", "property", "infrastructure", "capex",
                                   "order book")),
    ("Regulation", ("sebi", "nse", "bse", "probe", "penalty", "insider", "circular")),
]

THEME_WHY = {
    "Rates and policy": "sets the discount rate on every Indian equity and the cost of money for banks",
    "Oil and energy": "India imports most of its crude, so this lands on the import bill, the rupee and pump-priced sectors",
    "Foreign flows": "foreign money is the marginal buyer at the index level, so its direction sets the tone",
    "Earnings": "the only input that changes what the index is actually worth",
    "Global and geopolitics": "risk appetite and the dollar arrive from abroad before they show up in Indian prices",
    "Rupee": "moves exporter earnings and the import bill at the same time, in opposite directions",
    "Banks and financials": "the heaviest weight in the index, so their move is most of the Nifty's move",
    "Technology": "the sector most geared to the US cycle and to the rupee",
    "Primary market": "supply of paper competes with the secondary market for the same money",
    "Autos and consumption": "the clearest read on domestic demand",
    "Metals and commodities": "the global cycle, and input costs for the rest of the market",
    "Realty and infrastructure": "the most rate-sensitive part of domestic demand",
    "Regulation": "changes the rules a sector earns under, and usually reprices it the same day",
}


def fetch_feed(name: str, url: str, limit: int = 12) -> list[dict]:
    """Headlines from one RSS feed: title, link, source, published time. Never the body."""
    try:
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=8) as fh:
            raw = fh.read()
    except Exception as exc:  # a dead feed is reported, not fatal
        return [{"source": name, "error": str(exc)[:120]}]
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        return [{"source": name, "error": f"unparseable feed: {exc}"}]

    items = root.findall(".//item")
    if not items:  # Atom
        items = root.findall(".//{http://www.w3.org/2005/Atom}entry")

    def text_of(item, tag: str) -> str:
        # Not `find(tag) or find(atom)`: an Element with no children is falsy, so a leaf like
        # <title>short headline</title> would fall through to the Atom lookup and come back empty.
        node = item.find(tag)
        if node is None:
            node = item.find(f"{{http://www.w3.org/2005/Atom}}{tag}")
        text = (node.text or "").strip() if node is not None else ""
        # Feeds carry entities and stray tags in titles: "day#39;s" is a reader's complaint,
        # not a headline.
        return html.unescape(re.sub(r"<[^>]+>", "", text)).strip()

    out = []
    for item in items[:limit]:
        title = text_of(item, "title")
        link = text_of(item, "link")
        if not link:
            node = item.find("{http://www.w3.org/2005/Atom}link")
            link = node.get("href", "") if node is not None else ""
        stamp = text_of(item, "pubDate") or text_of(item, "updated") or text_of(item, "published")
        when = None
        if stamp:
            try:
                when = parsedate_to_datetime(stamp).astimezone(IST)
            except (TypeError, ValueError):
                try:
                    when = dt.datetime.fromisoformat(stamp.replace("Z", "+00:00")).astimezone(IST)
                except ValueError:
                    when = None
        if title and link:
            out.append({"title": title, "url": link, "source": name,
                        "at": when.isoformat(timespec="minutes") if when else None})
    return out


FLOW_PATTERN = re.compile(
    r"\b(FII|FPI|DII)s?\b[^.]{0,90}?\b(bought|buy|sold|sell|purchased|offloaded|pulled out|pull out|"
    r"invested|inflow|outflow|net buyers|net sellers)\b[^.]{0,60}?"
    r"(?:Rs\.?|₹|INR)?\s*([\d,]+(?:\.\d+)?)\s*(crore|cr)\b", re.IGNORECASE)


def flows_from_headlines(news: list[dict]) -> dict | None:
    """A foreign-flow figure the wires are reporting, with the headline that carries it.

    This is not an exchange print and the note never presents it as one: it is what a named
    publication said, quoted with its link, so a reader can check it.
    """
    for item in news:
        match = FLOW_PATTERN.search(item["title"])
        if not match:
            continue
        who, verb, amount = match.group(1).upper(), match.group(2).lower(), match.group(3)
        try:
            crore = float(amount.replace(",", ""))
        except ValueError:
            continue
        sold = any(word in verb for word in ("sold", "sell", "offloaded", "pulled", "pull", "outflow"))
        bought = any(word in verb for word in ("bought", "buy", "purchased", "invest", "inflow"))
        if not (sold or bought):
            continue
        return {"who": who, "direction": "sold" if sold else "bought", "crore": crore,
                "headline": item["title"], "source": item["source"], "url": item["url"],
                "at": item.get("at"), "basis": "as reported by the publication, not an exchange print"}
    return None


def nse_flows(timeout: int = 10) -> dict | None:
    """The NSE provisional cash print, when the endpoint answers.

    NSE refuses datacenter addresses often enough that this is best effort: it is tried, and a
    refusal simply means the note falls back to what the wires report.
    """
    opener = urllib.request.build_opener(
        urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json, text/plain, */*",
               "Accept-Language": "en-US,en;q=0.9", "Referer": "https://www.nseindia.com/"}
    try:
        opener.open(urllib.request.Request("https://www.nseindia.com/",
                                           headers={**headers, "Accept": "text/html"}),
                    timeout=timeout).read()
        raw = opener.open(urllib.request.Request("https://www.nseindia.com/api/fiidiiTradeReact",
                                                 headers=headers), timeout=timeout).read()
        rows = json.loads(raw)
    except Exception:  # a refusal is the normal case here, not an error to raise
        return None
    out = {"date": None, "fii_cr": None, "dii_cr": None, "basis": "NSE provisional cash print"}
    for row in rows if isinstance(rows, list) else []:
        name = str(row.get("category", "")).upper()
        value = row.get("netValue")
        try:
            value = float(str(value).replace(",", ""))
        except (TypeError, ValueError):
            continue
        if "FII" in name or "FPI" in name:
            out["fii_cr"] = value
        elif "DII" in name:
            out["dii_cr"] = value
        out["date"] = row.get("date") or out["date"]
    return out if (out["fii_cr"] is not None or out["dii_cr"] is not None) else None


def theme_of(title: str) -> str:
    low = " " + title.lower() + " "
    best, hits = "Other", 0
    for theme, words in THEMES:
        score = sum(1 for w in words if w in low)
        if score > hits:
            best, hits = theme, score
    return best


def gather_news(now: dt.datetime, max_items: int = 12) -> tuple[list[dict], list[dict]]:
    """The day's headlines, newest first, and the feeds that did not answer."""
    collected: list[dict] = []
    broken: list[dict] = []
    deadline = time.monotonic() + 60
    for name, url in FEEDS.items():
        if time.monotonic() > deadline:
            broken.append({"source": name, "error": "skipped: the feed budget ran out"})
            continue
        got = fetch_feed(name, url)
        if got and "error" in got[0]:
            broken.append({"source": name, "error": got[0]["error"]})
            continue
        for item in got:
            item["theme"] = theme_of(item["title"])
            collected.append(item)

    def when(item: dict) -> str:
        return item.get("at") or ""

    # Not everything a business feed publishes is about the market. A box-office number and a
    # city-wise gold rate are both real headlines and neither tells anyone anything about the
    # Nifty, so they are dropped before the note sees them.
    noise = ("box office", "gold rate today", "gold and silver rate", "city-wise", "horoscope",
             "viral", "photos:", "web story", "watch:", "in pics", "recipe")
    market_words = ("nifty", "sensex", "stock", "market", "equity", "rbi", "fii", "dii", "rupee",
                    "crude", "earnings", "ipo", "bank", "inflation", "bond", "yield", "sebi")

    def keep(item: dict) -> bool:
        low = item["title"].lower()
        return not any(word in low for word in noise)

    def relevance(item: dict) -> tuple:
        low = item["title"].lower()
        market = sum(1 for word in market_words if word in low)
        themed = 1 if item.get("theme") != "Other" else 0
        return (themed, market, when(item))

    collected = [item for item in collected if keep(item)]
    collected.sort(key=relevance, reverse=True)

    seen: set[str] = set()
    per_source: dict[str, int] = {}
    picked: list[dict] = []
    for item in collected:
        key = re.sub(r"[^a-z0-9]+", "", item["title"].lower())[:60]
        if key in seen or per_source.get(item["source"], 0) >= 3:
            continue
        seen.add(key)
        per_source[item["source"]] = per_source.get(item["source"], 0) + 1
        picked.append(item)
        if len(picked) >= max_items:
            break
    return picked, broken


def fresh_news(news: list[dict], since: dt.date) -> tuple[list[dict], list[dict]]:
    """Split the headlines into the ones newer than the note's own close, and the rest.

    A feed that has stopped updating, or a cached copy of one, serves two-year-old items in
    exactly the shape of this morning's. Nothing in the item says "old", so a stale headline reads
    as current news and costs the reader trust in every number printed beside it. The note is
    written on a named close, so that close is the cut: a story older than it cannot be what the
    market is trading on now. A headline that cannot be dated is treated the same way, because
    there is no way to show that it is current.
    """
    fresh: list[dict] = []
    stale: list[dict] = []
    for item in news:
        stamp = item.get("at") or ""
        try:
            day = dt.date.fromisoformat(stamp[:10])
        except ValueError:
            day = None
        (fresh if day and day >= since else stale).append(item)
    return fresh, stale


# ---------------------------------------------------------------------------------------------
# Signals: one measured reading, the channel it travels through, and what it means for India
# ---------------------------------------------------------------------------------------------

def build_signals(ind: dict, world: dict) -> list[dict]:
    """Each entry is a measured move plus the inference drawn from it.

    `direction` is the effect on Indian equities as this note reads it: +1 a tailwind, -1 a
    headwind, 0 no signal. `basis` says which part is measurement and which is inference.
    """
    signals: list[dict] = []

    def add(key, name, reading, direction, channel, impact, sectors, weight):
        signals.append({"key": key, "name": name, "reading": reading, "direction": direction,
                        "channel": channel, "impact": impact, "sectors": sectors,
                        "weight": weight, "basis": "measured reading, inferred effect"})

    # --- oil -------------------------------------------------------------------------------
    brent = world.get("brent")
    if brent:
        ch = pct(brent)
        d = signed(ch, 0.7)
        if d > 0:
            impact = ("Costlier crude widens India's import bill, which is paid in dollars, so it "
                      "pressures the rupee and the current account at the same time. Fuel prices at "
                      "the pump are administered, so the first hit lands on the oil marketing "
                      "companies' margins rather than on consumers. Negative for autos, paints, "
                      "tyres and aviation; a tailwind for upstream producers.")
            sectors = ["Oil marketing companies", "Autos", "Paints", "Aviation", "Upstream oil"]
        elif d < 0:
            impact = ("Cheaper crude eases the import bill and the rupee, and restores margin to "
                      "the oil marketing companies. Positive for autos, paints, tyres and aviation; "
                      "a headwind for upstream producers.")
            sectors = ["Autos", "Paints", "Aviation", "Oil marketing companies", "Upstream oil"]
        else:
            impact = "Little changed, so oil is not the story for this session."
            sectors = []
        add("brent", "Brent crude", f"${level(brent):.2f}, {pct_text(ch)} overnight", -d,
            "import bill, inflation, and administered pump prices", impact, sectors, 1.0)

    # --- US 10-year ------------------------------------------------------------------------
    tnx = world.get("tnx")
    if tnx:
        bp = delta(tnx) * 100 if delta(tnx) is not None else None
        d = signed(bp, 4.0)
        if d > 0:
            impact = ("A higher risk-free rate cuts the present value of future earnings, and it "
                      "does that hardest where valuations are richest. It also narrows the carry "
                      "that pulls foreign money into emerging markets, so it usually precedes "
                      "outflows from India rather than following them.")
            sectors = ["High-multiple consumer", "Realty", "Long-duration growth"]
        elif d < 0:
            impact = ("Falling US yields lift the present value of future earnings and improve the "
                      "carry for emerging-market money. Supportive for the expensive end of the "
                      "Indian market and for realty.")
            sectors = ["High-multiple consumer", "Realty", "Long-duration growth"]
        else:
            impact = "Barely moved, so the discount rate is not driving the session."
            sectors = []
        add("tnx", "US 10-year yield", f"{level(tnx):.2f}%, {bp:+.0f} bp overnight" if bp is not None
            else f"{level(tnx):.2f}%", -d, "the discount rate on future earnings, and the carry for "
            "foreign money", impact, sectors, 1.0)

    # --- dollar ----------------------------------------------------------------------------
    dxy = world.get("dxy")
    if dxy:
        ch = pct(dxy)
        d = signed(ch, 0.25)
        if d > 0:
            impact = ("A firmer dollar tightens global liquidity and pulls capital toward US "
                      "assets. Emerging-market currencies, the rupee included, usually weaken "
                      "with it, and that is a headwind for foreign flows into Indian equities.")
            sectors = ["Foreign-flow sensitive", "Importers"]
        elif d < 0:
            impact = ("A softer dollar eases global liquidity and is usually followed by money "
                      "moving out along the risk curve, emerging markets included. Supportive for "
                      "the rupee and for foreign flows.")
            sectors = ["Foreign-flow sensitive", "Importers"]
        else:
            impact = "Flat, so the dollar is not adding or removing pressure."
            sectors = []
        add("dxy", "Dollar index", f"{level(dxy):.2f}, {pct_text(ch)} overnight", -d,
            "global liquidity and the direction of foreign flows", impact, sectors, 0.7)

    # --- rupee -----------------------------------------------------------------------------
    fx = world.get("usdinr")
    if fx:
        ch = pct(fx)
        d = signed(ch, 0.15)
        if d > 0:
            impact = ("A weaker rupee is two things at once: a tailwind for IT and pharma, whose "
                      "revenue is in dollars and costs are in rupees, and a cost for importers of "
                      "oil, electronics and fertiliser. At the index level the two roughly cancel, "
                      "which is why the rupee rarely moves the Nifty on its own.")
            sectors = ["IT", "Pharma", "Oil importers", "Electronics"]
        elif d < 0:
            impact = ("A stronger rupee flatters importers and squeezes the rupee earnings of IT "
                      "and pharma exporters. At the index level the effect is usually small.")
            sectors = ["Oil importers", "IT", "Pharma"]
        else:
            impact = "Steady, so the currency is not a factor today."
            sectors = []
        # The rupee is context, not a tilt: at index level the exporter gain and the importer
        # cost roughly cancel, so it is reported and left out of the score.
        add("usdinr", "USD/INR", f"{level(fx):.2f}, {pct_text(ch)} overnight", 0,
            "exporter earnings and the import bill, in opposite directions", impact, sectors, 0.4)

    # --- the US session --------------------------------------------------------------------
    spx, ndq = world.get("spx"), world.get("ndq")
    if spx:
        ch = pct(spx)
        nd = pct(ndq) if ndq else None
        d = signed(ch, 0.3)
        if d > 0:
            impact = ("A firmer US close sets a risk-on tone for the Indian open, and it matters "
                      "most for IT, which earns in dollars and takes its cue from US technology "
                      "spending. The effect is usually a gap at the open that fades unless Indian "
                      "specifics take over.")
            sectors = ["IT", "Index heavyweight"]
        elif d < 0:
            impact = ("A weaker US close usually means a soft Indian open, again mostly through IT "
                      "and through risk appetite rather than through Indian earnings.")
            sectors = ["IT", "Index heavyweight"]
        else:
            impact = "The US session was flat, so the Indian open has no external lead."
            sectors = []
        reading = f"S&P 500 {pct_text(ch)}" + (f", Nasdaq {pct_text(nd)}" if nd is not None else "")
        add("spx", "US session", reading, d, "risk appetite at the open, and the IT sector's own "
            "cycle", impact, sectors, 1.0)

    # --- volatility ------------------------------------------------------------------------
    vix = ind.get("vix")
    if vix:
        ch = pct(vix)
        d = signed(ch, 4.0)
        lvl = level(vix)
        band = "calm" if lvl < 13 else ("normal" if lvl < 18 else ("elevated" if lvl < 25 else "stressed"))
        if d > 0:
            impact = ("Rising implied volatility widens the expected range and usually comes with "
                      "defensive positioning: high-beta and small caps fall harder than the index.")
        elif d < 0:
            impact = ("Falling implied volatility narrows the expected range and supports carry "
                      "trades and the more levered parts of the market.")
        else:
            impact = "Implied volatility barely moved."
        add("vix", "India VIX", f"{lvl:.2f} ({band}), {pct_text(ch)} on the day", -d,
            "the width of the expected range, and appetite for risk", impact,
            ["High-beta", "Small caps"], 1.0)

    # --- momentum --------------------------------------------------------------------------
    nifty = ind.get("nifty")
    if nifty:
        wk = pct(nifty, 5)
        d = signed(wk, 0.8)
        add("momentum", "Nifty 5-session", f"{fmt_inr(level(nifty))}, {pct_text(wk)} over five "
            "sessions", d, "trend and positioning, not fundamentals",
            "Short-horizon momentum tends to persist in Indian index moves, but it is the weakest "
            "of these signals and it is the first one to fail after a shock.",
            ["Index"], 0.5)
    return signals


def stance_of(signals: list[dict], model: dict | None) -> dict:
    """The tilt, as a rule over the measured moves. Deliberately not the model's number."""
    score = 0.0
    drivers = []
    for s in signals:
        if s["key"] == "usdinr":
            continue  # the rupee cancels at index level; it is context, not a tilt
        score += s["weight"] * s["direction"]
        if s["direction"]:
            drivers.append((abs(s["weight"]), s))

    if score >= 1.2:
        direction, word = "up", "point up"
    elif score <= -1.2:
        direction, word = "down", "point down"
    else:
        direction, word = "two-way", "point both ways"

    confidence = "moderate" if abs(score) >= 2.2 else "low"
    drivers.sort(key=lambda pair: -pair[0])
    named = ", ".join(s["name"] for _, s in drivers[:3]) or "nothing above its deadband"
    short_word = {"up": "Leans up", "down": "Leans down", "two-way": "Two-way"}[direction]
    short = (f"{short_word} for this session, {confidence} confidence. A rule over the measured "
             f"moves above, not the model.")
    text = (f"Read as a rule over the measured moves above, the odds {word} for this session "
            f"(score {score:+.1f}, weighting oil, US yields, the dollar and the US session). The "
            f"signals doing the work: {named}. This is a rule, not the model, and it is a tilt in "
            f"the odds rather than a forecast.")
    if model:
        text += (f" The number that gets scored is the model's {pct0(model['p_fall1'])} chance of a "
                 f"1% fall, from the {model['run']} run.")
    return {"direction": direction, "confidence": confidence, "score": round(score, 2),
            "short": short, "text": text}


def scenarios_of(model: dict | None, spot: float) -> list[dict]:
    """Three scenarios built from the model's own quantiles, so the chances are the model's."""
    if not model:
        return []
    lv = model["levels"]
    return [
        {"name": "Downside", "chance": "25%", "range": f"below {fmt_level(lv['25'])}",
         "reading": f"the model's 25th percentile, a move of {pct_text((lv['25'] / spot - 1) * 100)}"},
        {"name": "Base", "chance": "50%", "range": f"{fmt_level(lv['25'])} to {fmt_level(lv['75'])}",
         "reading": "the middle half of the model's distribution"},
        {"name": "Upside", "chance": "25%", "range": f"above {fmt_level(lv['75'])}",
         "reading": f"the model's 75th percentile, a move of {pct_text((lv['75'] / spot - 1) * 100)}"},
    ]


def call_for(history: list[dict], session: dt.date) -> dict | None:
    """The note that called `session`: its own pre-open note, or the close before it.

    A session carries two records. The pre-open note written for it is the call. The post-close
    note written after it is not: its stance is a call for the *next* session. Reading the newest
    record for the session therefore reads a call that was never made for it, which on 28 Dec 2026
    printed "missed" against a call that had held. The only other note that calls a session is the
    previous session's close.
    """
    before = None
    try:
        before = last_session_on_or_before(session - dt.timedelta(days=1))
    except SystemExit:
        before = None
    previous_close = None
    for rec in reversed(history):
        stamp = rec.get("for_session")
        if stamp == session.isoformat() and rec.get("slot") == "pre-open":
            return rec
        if before is not None and stamp == before.isoformat() and rec.get("slot") == "post-close":
            previous_close = previous_close or rec
    return previous_close


def check_previous(history: list[dict], session: dt.date, move: float | None) -> dict | None:
    """The call made for `session`, held against what the session actually did."""
    if move is None:
        return None
    prev = call_for(history, session)
    if prev is None:
        return None
    said = (prev.get("stance") or {}).get("direction", "two-way")
    actual = "up" if move > 0.15 else ("down" if move < -0.15 else "flat")
    held = (said == actual) or (said == "two-way" and actual == "flat")
    verdict = "held" if held else "missed"
    if said == "up" and actual == "down":
        why = ("It leaned up and the session fell. The signals it leaned on were real, but the "
               "market traded the other side of them: that is what a rule over overnight moves "
               "cannot see coming, an Indian-specific seller or a mid-session reversal.")
    elif said == "down" and actual == "up":
        why = ("It leaned down and the session rose. The headwinds it named did not reach Indian "
               "prices, which usually means domestic money absorbed what foreign flows did not.")
    elif said == "two-way" and actual != "flat":
        why = ("It called a two-way session and the market picked a direction with enough size to "
               "matter. Reading a range is not the same as calling a quiet day.")
    elif held:
        why = "The call matched the session."
    else:
        why = "The call was close to the outcome but on the wrong side of the threshold."
    return {"for_session": session.isoformat(), "said": said, "actual": actual,
            "move_pct": round(move, 2), "verdict": verdict, "why": why,
            "note_at": prev.get("generated_at"), "headline": prev.get("headline")}


# ---------------------------------------------------------------------------------------------
# The note itself
# ---------------------------------------------------------------------------------------------

def read_model() -> dict | None:
    """The published model run, quoted as it stands. Never recomputed here."""
    try:
        live = json.loads(MODEL_FILE.read_text())
    except (OSError, ValueError):
        return None
    try:
        stamp = dt.datetime.fromisoformat(live["generated_at"]).astimezone(IST)
    except (KeyError, ValueError):
        return None
    return {"run": f"{live.get('mode', 'run')} {stamp.date().isoformat()}",
            "p_fall1": live.get("p_fall1"), "p_up": live.get("p_up"),
            "levels": live.get("levels"), "alert": live.get("alert"),
            "asof": live.get("asof_close_date"), "mode": live.get("mode"),
            "normal_p_fall1": live.get("normal_p_fall1", 0.14),
            "normal_p_up": live.get("normal_p_up", 0.53)}


def read_history() -> list[dict]:
    try:
        payload = json.loads(HISTORY_FILE.read_text())
    except (OSError, ValueError):
        return []
    runs = payload.get("runs") if isinstance(payload, dict) else None
    return runs if isinstance(runs, list) else []


def sector_table(ind: dict) -> list[dict]:
    rows = []
    for key, name in (("bank", "Nifty Bank"), ("it", "Nifty IT"), ("auto", "Nifty Auto"),
                      ("fmcg", "Nifty FMCG"), ("metal", "Nifty Metal"), ("pharma", "Nifty Pharma"),
                      ("energy", "Nifty Energy"), ("realty", "Nifty Realty"),
                      ("psubank", "Nifty PSU Bank")):
        series = ind.get(key)
        if not series:
            continue
        rows.append({"name": name, "level": fmt_inr(level(series)), "day": pct_text(pct(series)),
                     "week": pct_text(pct(series, 5))})
    return rows


def breadth_line(ind: dict) -> str:
    moved = [(k, pct(v)) for k, v in ind.items() if k not in ("nifty", "vix") and pct(v) is not None]
    if not moved:
        return ""
    up = sum(1 for _, ch in moved if ch > 0)
    best = max(moved, key=lambda kv: kv[1])
    worst = min(moved, key=lambda kv: kv[1])
    names = dict(INDIA_SYMBOLS)
    return (f"{up} of {len(moved)} sector indices closed higher. The best was "
            f"{names[best[0]][1].replace('Nifty ', '')} at {pct_text(best[1])}, the worst "
            f"{names[worst[0]][1].replace('Nifty ', '')} at {pct_text(worst[1])}.")


def flows_reading(flows: dict) -> str:
    if flows.get("basis", "").startswith("NSE"):
        parts = []
        if flows.get("fii_cr") is not None:
            parts.append(f"FIIs {'sold' if flows['fii_cr'] < 0 else 'bought'} "
                         f"{abs(flows['fii_cr']):,.0f} crore")
        if flows.get("dii_cr") is not None:
            parts.append(f"DIIs {'sold' if flows['dii_cr'] < 0 else 'bought'} "
                         f"{abs(flows['dii_cr']):,.0f} crore")
        return f"NSE provisional, {flows.get('date') or 'latest'}: " + ", ".join(parts)
    return (f"{flows['who']}s {flows['direction']} {flows['crore']:,.0f} crore, "
            f"as reported by {flows['source']}")


def flows_sentence(flows: dict) -> str:
    if flows.get("basis", "").startswith("NSE"):
        return (f"Flows — the exchange's provisional cash print has {flows_reading(flows)}. "
                f"Provisional means it can be revised, usually the same evening, but it is the "
                f"number the market trades on the next morning.")
    return (f"Flows — {flows['source']} reports that {flows['who']}s {flows['direction']} "
            f"₹{flows['crore']:,.0f} crore of Indian equities: \"{flows['headline']}\". That "
            f"is the publication's figure and not an exchange print, so it is quoted with its link "
            f"rather than stated as a fact.")


def compose(now: dt.datetime, slot: str, model: dict | None, ind: dict, world: dict,
            news: list[dict], broken_feeds: list[dict], history: list[dict],
            flows: dict | None = None, stale_news: list[dict] | None = None) -> dict:
    today = now.date()
    if slot == "pre-open":
        session = today if is_session(today) and (now.hour, now.minute) < (9, 15) else next_session_after(today)
    else:
        session = today if is_session(today) else next_session_after(today)
    expected_close = last_session_on_or_before(session - dt.timedelta(days=1))

    nifty = ind.get("nifty")
    if nifty is None:
        raise SystemExit("analysis: no Nifty series, so there is nothing to write a note around")

    asof = day_of(nifty)
    spot = level(nifty)
    move = pct(nifty)
    week = pct(nifty, 5)
    vix = ind.get("vix")
    vix_level = level(vix) if vix else None
    sigma_pts = spot * (vix_level / 100) / (252 ** 0.5) if vix_level else None

    signals = build_signals(ind, world)
    stance = stance_of(signals, model)
    scenarios = scenarios_of(model, spot)

    missing = [INDIA_SYMBOLS[k][1] for k in INDIA_SYMBOLS if k not in ind]
    missing += [WORLD_SYMBOLS[k][1] for k in WORLD_SYMBOLS if k not in world]
    late = asof < expected_close
    health = "late" if late else ("partial" if (missing or broken_feeds) else "ok")
    health_note = ""
    if late:
        health_note = (f"Yahoo has not published the {expected_close.isoformat()} bar for the Nifty, "
                       f"so this note is written on the {asof.isoformat()} close. The levels and "
                       f"probabilities below are the model's most recent run and are labelled as such.")
    elif missing:
        health_note = "Some inputs did not load: " + ", ".join(missing) + ". Their signals are absent, not zero."
    elif broken_feeds:
        health_note = ("Some news feeds did not answer: "
                       + ", ".join(f["source"] for f in broken_feeds) + ".")

    sectors = sector_table(ind)
    breadth = breadth_line(ind)

    # ---- headline -------------------------------------------------------------------------
    tape = {"up": "the overnight tape leans up", "down": "the overnight tape leans down",
            "two-way": "the overnight tape gives no clear lead"}[stance["direction"]]
    if slot == "pre-open":
        headline = (f"Nifty {fmt_inr(spot)} into the {session.strftime('%d %b')} session: {tape}")
    elif move is not None and move < 0:
        headline = (f"Nifty {fmt_inr(spot)} after a {abs(move):.2f}% fall: "
                    f"what to watch on {session.strftime('%d %b')}")
    else:
        headline = (f"Nifty {fmt_inr(spot)} after a {pct_text(move)} session: "
                    f"what to watch on {session.strftime('%d %b')}")

    # ---- section 1: where the market stands ------------------------------------------------
    stand = []
    if move is not None:
        stand.append(f"The Nifty closed at {fmt_inr(spot)} on {asof.strftime('%d %b %Y')}, "
                     f"{pct_text(move)} that session and {pct_text(week)} over the last five.")
    if vix_level:
        stand.append(f"India VIX is at {vix_level:.2f}, which prices a one-day one-standard-deviation "
                     f"move of about {sigma_pts:,.0f} points, or {sigma_pts / spot * 100:.1f}%. "
                     f"That is the range the options market expects, not a forecast.")
    if model:
        stand.append(f"The model's last run ({model['run']}) put the chance of a 1% fall in the next "
                     f"session at {pct0(model['p_fall1'])} against a normal "
                     f"{pct0(model['normal_p_fall1'])}, and the chance of a rise at {pct0(model['p_up'])}.")
    section1 = {"n": 1, "title": "Where the market stands", "label": "Facts",
                "paragraphs": stand, "table": None}

    # ---- section 2: the setup -------------------------------------------------------------
    setup = []
    if slot == "pre-open":
        rows = []
        for key in ("spx", "ndq", "tnx", "dxy", "usdinr", "brent", "gold"):
            series = world.get(key)
            if not series:
                continue
            name = WORLD_SYMBOLS[key][1]
            if key == "tnx":
                rows.append([name, f"{level(series):.2f}%", f"{(delta(series) or 0) * 100:+.0f} bp"])
            else:
                rows.append([name, f"{level(series):,.2f}", pct_text(pct(series))])
        setup.append("The Indian open takes its first cue from what happened while it was shut. "
                     "These are the overnight moves, measured at their last close.")
        table2 = {"columns": ["Market", "Last", "Overnight"], "rows": rows}
    else:
        setup.append("What the tape did in the session that just closed, and what led it.")
        if breadth:
            setup.append(breadth)
        table2 = {"columns": ["Sector", "Close", "Day", "Five sessions"],
                  "rows": [[r["name"], r["level"], r["day"], r["week"]] for r in sectors]}
    section2 = {"n": 2, "title": "The overnight setup" if slot == "pre-open" else "What moved the market today",
                "label": "Facts", "paragraphs": setup, "table": table2}

    # ---- section 3: signals ---------------------------------------------------------------
    sig_rows = [[s["name"], s["reading"], s["channel"]] for s in signals]
    sig_paras = []
    # Only the signals that actually point somewhere get a paragraph: the ones inside their
    # deadband have nothing to say and would push the real drivers off the list.
    pointing = sorted((s for s in signals if s["direction"]), key=lambda s: -abs(s["weight"]))
    for s in pointing[:4]:
        lead = ("Supports" if s["direction"] > 0 else "Weighs on")
        sig_paras.append(f"{lead} — {s['name']}, {s['reading']}. {s['impact']}")
    if flows:
        sig_paras.append(flows_sentence(flows))
        sig_rows.append(["Foreign flows", flows_reading(flows),
                         "the marginal buyer at the index level"])
    if not sig_paras:
        sig_paras.append("No measured signal is far enough from its own noise to be worth reading "
                         "as a driver today. That is itself information: a quiet overnight tape.")
    section3 = {"n": 3, "title": "Each signal, and how it reaches India", "label": "Measured readings, inferred effects",
                "paragraphs": sig_paras,
                "table": {"columns": ["Signal", "Reading", "Channel into India"], "rows": sig_rows}}

    # ---- section 4: the view --------------------------------------------------------------
    view = [stance["text"]]
    driver = max((s for s in signals if s["direction"]), key=lambda s: s["weight"], default=None)
    counter = max((s for s in signals if s["direction"] and driver and s["direction"] != driver["direction"]),
                  key=lambda s: s["weight"], default=None)
    if slot == "pre-open":
        change = "What would change this read: a reversal in "
        change += driver["name"] if driver else "the signals above"
        if counter:
            change += f", or {counter['name']} turning the other way"
        view.append(change + ", or an Indian-specific event between now and the open. The note is "
                    "written before the open and is not updated during the session.")
    else:
        view.append("What to watch in the next session: whether the same signals persist, and "
                    "whether the sector that led today keeps leading. A single session rarely "
                    "changes a trend, but a second day in the same direction usually does.")
    section4 = {"n": 4, "title": "What to expect in today's session" if slot == "pre-open"
                else "What to watch in the next session",
                "label": "Judgment", "paragraphs": view,
                "table": {"columns": ["Scenario", "Chance", "Close", "What it is"],
                          "rows": [[s["name"], s["chance"], s["range"], s["reading"]]
                                   for s in scenarios]} if scenarios else None}

    # ---- section 5: news ------------------------------------------------------------------
    news_rows = []
    for item in news:
        news_rows.append({"title": item["title"], "source": item["source"],
                          "at": item.get("at") or "", "theme": item.get("theme", "Other"),
                          "url": item["url"],
                          "why": THEME_WHY.get(item.get("theme", "Other"), "context for the session")})
    news_paras = ["The wires below are what the market is reading this morning, ranked by how "
                  "much they bear on Indian equities and newest first within that, with the "
                  "channel each theme normally travels through. A headline is not a cause: "
                  "nothing here claims a link between a story and a price unless the price is in "
                  "the story itself."]
    if slot == "post-close":
        news_paras[0] = news_paras[0].replace("this morning", "this evening")
    if not news:
        news_paras[0] = (f"No headline published since the {asof.isoformat()} close is shown here: "
                         f"the feeds either did not answer or carried nothing newer than that close.")
    section5 = {"n": 5, "title": "The news the market is trading on", "label": "Sources, linked",
                "paragraphs": news_paras, "table": None, "news": news_rows}

    # ---- section 6: the previous call -----------------------------------------------------
    # Which call is on the hook: a pre-open note answers for the session that just closed, a
    # post-close note answers for the one it wrote about this morning.
    checked = session if slot == "post-close" else expected_close
    checked_move = pct(nifty) if day_of(nifty) == checked else None
    previous = check_previous(history, checked, checked_move)
    sections = [section1, section2, section3, section4, section5]
    if previous:
        verdict_word = "held" if previous["verdict"] == "held" else "was wrong"
        para = (f"The note written for {checked.strftime('%d %b')} said the session "
                f"{previous['said']}. The Nifty {previous['actual']} {pct_text(previous['move_pct'])}. "
                f"The call {verdict_word}. {previous['why']}")
        sections.append({"n": 6, "title": "The previous call, checked", "label": "Accountability",
                         "paragraphs": [para], "table": None})

    # ---- what it does not know ------------------------------------------------------------
    gaps = []
    if flows:
        gaps.append(f"The foreign-flow figure above is {flows['basis']}. A provisional print can "
                    f"be revised, and a reported one is a publication's number rather than the "
                    f"exchange's.")
    else:
        gaps.append("There is no cash-market FII/DII print in this note. Foreign flow is read "
                    "through the rupee and the dollar, which is a proxy, not the number.")
    gaps.append("There are no analyst estimates, no positioning or order-book data, and no intraday "
                "tape. The note is written twice a day around the open and the close.")
    gaps.append("Headlines are listed, not interpreted by a person. Where a story matters, the "
                "price it moved is in the tables above; the note does not guess at causes it "
                "cannot measure.")
    if missing:
        gaps.append("Missing inputs this run: " + ", ".join(missing) + ".")
    if broken_feeds:
        gaps.append("Feeds that did not answer this run: "
                    + ", ".join(f["source"] for f in broken_feeds) + ".")
    if stale_news:
        dropped = len(stale_news)
        gaps.append(
            f"{dropped} headline{'s' if dropped != 1 else ''} from the feeds "
            f"{'were' if dropped != 1 else 'was'} published before the {asof.isoformat()} close "
            f"this note is written on, so {'they are' if dropped != 1 else 'it is'} not shown: an "
            f"older story presented as today's news is worse than a shorter list. What is shown is "
            f"newer than that close.")
    sections.append({"n": len(sections) + 1, "title": "What this note does not know", "label": "Limits",
                     "paragraphs": gaps, "table": None})

    sources = [{"name": "Yahoo Finance chart API",
                "detail": "daily closes for the Nifty 50, India VIX, nine sector indices and seven "
                          "global markets, the same endpoint the model uses",
                "url": "https://query1.finance.yahoo.com/v8/finance/chart/%5ENSEI"},
               {"name": "Published model run", "detail": f"web/data/nifty.json, the {model['run']} run"
                if model else "web/data/nifty.json (unavailable this run)",
                "url": "https://nifty.yatintaluja.com/data/nifty.json"}]
    for name, url in FEEDS.items():
        if name not in {f["source"] for f in broken_feeds}:
            sources.append({"name": name, "detail": "headlines", "url": url})

    method = ("Every number here is measured at its source and written with the time it was read. "
              "The channel each signal travels through is an inference and is labelled as one; the "
              "directional read is a fixed rule over the measured moves, not the model, and it is "
              "not scored. The model's probability is the number that gets scored, and its own "
              "record is on the outlook page.")

    return {
        "run_id": f"{today.isoformat()}-{slot}",
        "generated_at": now.replace(microsecond=0).isoformat(),
        "slot": slot,
        "for_session": session.isoformat(),
        "asof_close_date": asof.isoformat(),
        "spot": round(spot, 2),
        "session_move_pct": round(move, 2) if move is not None else None,
        "headline": headline,
        "stance": stance,
        "judgement": None,
        "model": model,
        "scenarios": scenarios,
        "signals": signals,
        "news": news_rows,
        "previous_call": previous,
        "data_health": {"status": health, "note": health_note, "missing": missing,
                        "late_expected_close": expected_close.isoformat() if late else None},
        "sections": sections,
        "sources": sources,
        "method": method,
    }


def main(argv: list[str]) -> int:
    now = dt.datetime.now(IST)
    slot = argv[1] if len(argv) > 1 else None
    if slot not in ("pre-open", "post-close"):
        slot = "pre-open" if (now.hour, now.minute) < (15, 30) else "post-close"

    model = read_model()
    # A whole run gets about three minutes for prices. Eighteen symbols at ten seconds and one
    # retry each is already more than that if the endpoint is refusing; past the budget the rest
    # are named as missing and the note is written on what arrived.
    deadline = time.monotonic() + 180
    ind: dict = {}
    missing_india = []
    for key, (symbol, name) in INDIA_SYMBOLS.items():
        if time.monotonic() > deadline:
            missing_india.append(f"{name}: skipped, the fetch budget ran out")
            continue
        try:
            ind[key] = get(symbol)
            time.sleep(0.3)  # eighteen symbols in a burst is what trips Yahoo's rate limit
        except RuntimeError as exc:
            missing_india.append(f"{name}: {exc}")
    world: dict = {}
    missing_world = []
    for key, (symbol, name) in WORLD_SYMBOLS.items():
        if time.monotonic() > deadline:
            missing_world.append(f"{name}: skipped, the fetch budget ran out")
            continue
        try:
            world[key] = get(symbol)
            time.sleep(0.3)
        except RuntimeError as exc:
            missing_world.append(f"{name}: {exc}")

    if "nifty" not in ind:
        for line in missing_india:
            print(f"analysis: {line}", file=sys.stderr)
        raise SystemExit("analysis: the Nifty series is unavailable, so no note can be written")

    news, broken = gather_news(now)
    # A headline is cut against the close the note is written on, not the calendar day: a Monday
    # pre-open note has to be able to carry Saturday's news and must never carry April's.
    news, stale = fresh_news(news, day_of(ind["nifty"]))
    history = read_history()
    # The exchange's own print first, then what the wires report. Neither is required: without
    # either, the note says foreign flow is missing rather than guessing at it.
    flows = nse_flows() or flows_from_headlines(news)
    record = compose(now, slot, model, ind, world, news, broken, history, flows, stale)

    RUNS.mkdir(exist_ok=True)
    out = RUNS / f"{now.date().isoformat()}-{slot}-analysis.json"
    out.write_text(json.dumps(record, indent=1, ensure_ascii=False) + "\n")

    print(f"ANALYSIS {slot} | for session {record['for_session']} | as of the "
          f"{record['asof_close_date']} close | data {record['data_health']['status']}")
    print(f"  {record['headline']}")
    print(f"  stance {record['stance']['direction']} ({record['stance']['confidence']} confidence), "
          f"{len(record['signals'])} signals, {len(record['news'])} headlines, "
          f"{len(record['sections'])} sections")
    print(f"  wrote {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
