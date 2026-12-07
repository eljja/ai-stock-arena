from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
import re

import httpx

from app.news.dedup import is_duplicate_article, news_item_keys, register_article_keys
from app.news.rss import parse_rss_xml

SUMMARY_LIMIT = 220
YAHOO_HEADLINE_RSS_URL = "https://feeds.finance.yahoo.com/rss/2.0/headline"
USER_AGENT = "Mozilla/5.0 (compatible; AIStockArenaBot/2.0; +https://aistockarena.com)"

# Rotating groups of US & KR universe symbols for Yahoo Finance official ticker headline RSS
SYMBOL_BATCHES: tuple[tuple[str, ...], ...] = (
    ("SPY", "QQQ", "NVDA", "AAPL", "MSFT", "TSLA"),
    ("AMZN", "META", "GOOGL", "AMD", "AVGO", "NFLX"),
    ("005930.KS", "000660.KS", "005380.KS", "035420.KS", "LLY", "JPM"),
)


@dataclass(slots=True)
class YahooNewsItem:
    title: str
    summary: str
    source: str | None
    url: str | None
    published_at: datetime | None
    tickers: list[str]
    significance_score: float

    @property
    def dedupe_keys(self) -> list[str]:
        return news_item_keys(self.url, self.title)

    @property
    def dedupe_key(self) -> str:
        keys = self.dedupe_keys
        return keys[0] if keys else f"title::{self.title}"


class YahooFinanceNewsClient:
    def __init__(self, timeout_seconds: float = 15.0) -> None:
        self.timeout_seconds = timeout_seconds

    def fetch_recent_news(
        self,
        *,
        published_after: datetime,
        published_before: datetime,
        target_count: int = 8,
        existing_keys: set[str] | None = None,
    ) -> list[YahooNewsItem]:
        existing_keys = existing_keys or set()
        seen_keys = set(existing_keys)
        items: list[YahooNewsItem] = []

        # Rotate across 2 batches each 20m cycle (covers US mega-cap + KR bellwethers)
        slot = int(published_before.timestamp() // 1200)
        batches = [
            SYMBOL_BATCHES[slot % len(SYMBOL_BATCHES)],
            SYMBOL_BATCHES[(slot + 1) % len(SYMBOL_BATCHES)],
        ]

        # 3-hour lookback; 24h dedup prevents repeats
        effective_after = min(published_after, published_before - timedelta(hours=3))

        with httpx.Client(
            timeout=self.timeout_seconds,
            follow_redirects=True,
            headers={"User-Agent": USER_AGENT},
        ) as client:
            for symbols in batches:
                rss_xml = self._fetch_rss(client, symbols)
                if not rss_xml:
                    continue
                for rss_item in parse_rss_xml(rss_xml, feed_name="Yahoo Finance"):
                    if rss_item.published_at is not None:
                        if rss_item.published_at < effective_after or rss_item.published_at > published_before + timedelta(minutes=5):
                            continue
                    if is_duplicate_article(rss_item.url, rss_item.title, seen_keys):
                        continue
                    register_article_keys(rss_item.url, rss_item.title, seen_keys)
                    matched_tickers = _match_tickers(rss_item.title, rss_item.summary, symbols)
                    items.append(
                        YahooNewsItem(
                            title=rss_item.title,
                            summary=rss_item.summary,
                            source="Yahoo Finance",
                            url=rss_item.url,
                            published_at=rss_item.published_at,
                            tickers=matched_tickers,
                            significance_score=1.3 if matched_tickers else 1.0,
                        )
                    )

        items.sort(
            key=lambda x: (x.published_at or datetime.min.replace(tzinfo=UTC), x.significance_score),
            reverse=True,
        )
        return items[:target_count]

    def _fetch_rss(self, client: httpx.Client, symbols: tuple[str, ...]) -> str | None:
        try:
            resp = client.get(
                YAHOO_HEADLINE_RSS_URL,
                params={"s": ",".join(symbols), "region": "US", "lang": "en-US"},
            )
            resp.raise_for_status()
            return resp.text
        except Exception:
            return None

    def _parse_item(self, raw_item: dict, *, symbol: str) -> YahooNewsItem | None:
        """Retained for unit/dict payload compatibility."""
        if not isinstance(raw_item, dict):
            return None
        content = raw_item.get("content") if isinstance(raw_item.get("content"), dict) else raw_item
        title = str(content.get("title") or raw_item.get("title") or "").strip()
        if not title:
            return None
        raw_summary = str(
            content.get("summary")
            or content.get("description")
            or raw_item.get("summary")
            or title
        ).strip()
        summary = _summarize_text(raw_summary)
        provider = content.get("provider")
        if isinstance(provider, dict):
            raw_source = str(provider.get("displayName") or "").strip()
        else:
            raw_source = str(raw_item.get("publisher") or "").strip()
        source = f"Yahoo ({raw_source})" if raw_source else "Yahoo Finance"
        canonical = content.get("canonicalUrl")
        click_through = content.get("clickThroughUrl")
        url = (
            (canonical.get("url") if isinstance(canonical, dict) else None)
            or (click_through.get("url") if isinstance(click_through, dict) else None)
            or raw_item.get("link")
        )
        url = str(url).strip() if url else None
        published_at = _parse_datetime(
            content.get("pubDate")
            or content.get("displayTime")
            or raw_item.get("providerPublishTime")
        )
        tickers: list[str] = [symbol]
        for rel in raw_item.get("relatedTickers") or []:
            sym = str(rel).strip().upper()
            if sym and sym not in tickers:
                tickers.append(sym)
        return YahooNewsItem(
            title=title,
            summary=summary,
            source=source,
            url=url,
            published_at=published_at,
            tickers=tickers[:6],
            significance_score=1.2,
        )


def _match_tickers(title: str, summary: str, symbols: tuple[str, ...]) -> list[str]:
    haystack = f"{title} {summary}".upper()
    name_map = {
        "NVDA": ("NVDA", "NVIDIA"),
        "AAPL": ("AAPL", "APPLE"),
        "MSFT": ("MSFT", "MICROSOFT"),
        "TSLA": ("TSLA", "TESLA"),
        "AMZN": ("AMZN", "AMAZON"),
        "META": ("META",),
        "GOOGL": ("GOOGL", "ALPHABET", "GOOGLE"),
        "AMD": ("AMD",),
        "AVGO": ("AVGO", "BROADCOM"),
        "NFLX": ("NFLX", "NETFLIX"),
        "LLY": ("LLY", "ELI LILLY"),
        "JPM": ("JPM", "JPMORGAN"),
        "SPY": ("SPY", "S&P 500"),
        "QQQ": ("QQQ", "NASDAQ"),
        "005930.KS": ("SAMSUNG",),
        "000660.KS": ("HYNIX",),
        "005380.KS": ("HYUNDAI",),
        "035420.KS": ("NAVER",),
    }
    matched: list[str] = []
    for sym in symbols:
        keywords = name_map.get(sym, (sym,))
        if any(re.search(rf"\b{re.escape(kw)}\b", haystack) for kw in keywords):
            matched.append(sym)
    return matched[:5]


def _parse_datetime(value: object) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        try:
            return datetime.fromtimestamp(float(value), tz=UTC)
        except (ValueError, OSError):
            return None
    text = str(value).strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
        return parsed.astimezone(UTC) if parsed.tzinfo else parsed.replace(tzinfo=UTC)
    except ValueError:
        return None


def _summarize_text(text: str) -> str:
    cleaned = re.sub(r"<[^>]+>", " ", text)
    normalized = re.sub(r"\s+", " ", cleaned).strip()
    if len(normalized) <= SUMMARY_LIMIT:
        return normalized
    return normalized[: SUMMARY_LIMIT - 3].rstrip() + "..."
