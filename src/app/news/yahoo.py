from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
import re

import yfinance as yf

from app.news.dedup import is_duplicate_article, news_item_keys, register_article_keys

SUMMARY_LIMIT = 220
# Rotating mix of US & KR bellwethers + major US indices
WATCH_SYMBOLS = (
    "SPY",
    "QQQ",
    "NVDA",
    "AAPL",
    "MSFT",
    "TSLA",
    "AMZN",
    "META",
    "GOOGL",
    "AMD",
    "005930.KS",
    "000660.KS",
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

        # Query 6 rotating symbols per 20m cycle (covers full 12-symbol list every 40m)
        slot = int(published_before.timestamp() // 1200)
        batch_size = 6
        start_idx = (slot * batch_size) % len(WATCH_SYMBOLS)
        symbols = [WATCH_SYMBOLS[(start_idx + i) % len(WATCH_SYMBOLS)] for i in range(batch_size)]

        # Use a slightly wider lookback (min 60m) because Yahoo timestamps sometimes lag publication slightly
        effective_after = min(published_after, published_before - timedelta(minutes=60))

        for symbol in symbols:
            raw_news = self._fetch_symbol_news(symbol)
            for raw_item in raw_news[:8]:
                item = self._parse_item(raw_item, symbol=symbol)
                if item is None:
                    continue
                if item.published_at is not None:
                    if item.published_at < effective_after or item.published_at > published_before:
                        continue
                if is_duplicate_article(item.url, item.title, seen_keys):
                    continue
                register_article_keys(item.url, item.title, seen_keys)
                items.append(item)

        items.sort(
            key=lambda x: (x.published_at or datetime.min.replace(tzinfo=UTC), x.significance_score),
            reverse=True,
        )
        return items[:target_count]

    def _fetch_symbol_news(self, symbol: str) -> list[dict]:
        try:
            news = yf.Ticker(symbol).news
            return news if isinstance(news, list) else []
        except Exception:
            return []

    def _parse_item(self, raw_item: dict, *, symbol: str) -> YahooNewsItem | None:
        if not isinstance(raw_item, dict):
            return None

        # yfinance >= 0.2.50 nests fields under "content"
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
