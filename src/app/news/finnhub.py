from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
import re

import httpx

from app.news.dedup import is_duplicate_article, news_item_keys, register_article_keys
from app.services.runtime_secrets import get_runtime_secret

GENERAL_NEWS_URL = "https://finnhub.io/api/v1/news"
COMPANY_NEWS_URL = "https://finnhub.io/api/v1/company-news"
SUMMARY_LIMIT = 220
KEY_US_TICKERS = ("NVDA", "AAPL", "MSFT", "TSLA", "AMZN", "META", "GOOGL", "AMD", "AVGO", "SPY", "QQQ")


@dataclass(slots=True)
class FinnhubNewsItem:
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


class FinnhubNewsClient:
    def __init__(self, api_key: str | None = None, timeout_seconds: float = 20.0) -> None:
        self.api_key = api_key or get_runtime_secret("finnhub_api_key")
        if not self.api_key:
            raise ValueError("FINNHUB_API_KEY is not configured.")
        self.timeout_seconds = timeout_seconds

    def fetch_recent_news(
        self,
        *,
        published_after: datetime,
        published_before: datetime,
        target_count: int = 8,
        existing_keys: set[str] | None = None,
    ) -> list[FinnhubNewsItem]:
        existing_keys = existing_keys or set()
        seen_keys = set(existing_keys)
        items: list[FinnhubNewsItem] = []

        # Finnhub publication timestamps often trail ingestion by 30-120m; dedup prevents 24h repeats
        effective_after = min(published_after, published_before - timedelta(hours=4))

        # 1. General market news (1 API call)
        general_rows = self._request_general_news()
        for raw_item in general_rows:
            item = self._parse_item(raw_item)
            if not self._accept_item(item, effective_after, published_before, seen_keys):
                continue
            assert item is not None
            register_article_keys(item.url, item.title, seen_keys)
            items.append(item)

        # 2. Rotating company-specific news for 3 core US tickers (3 API calls; free cap is 60/min)
        slot = int(published_before.timestamp() // 900)  # rotates every 15m
        selected_tickers = [
            KEY_US_TICKERS[(slot * 3 + offset) % len(KEY_US_TICKERS)]
            for offset in range(3)
        ]
        date_from = (published_after - timedelta(days=1)).astimezone(UTC).strftime("%Y-%m-%d")
        date_to = published_before.astimezone(UTC).strftime("%Y-%m-%d")

        for symbol in selected_tickers:
            company_rows = self._request_company_news(symbol, date_from=date_from, date_to=date_to)
            for raw_item in company_rows[:15]:
                item = self._parse_item(raw_item, fallback_ticker=symbol)
                if not self._accept_item(item, effective_after, published_before, seen_keys):
                    continue
                assert item is not None
                register_article_keys(item.url, item.title, seen_keys)
                items.append(item)

        items.sort(
            key=lambda x: (x.published_at or datetime.min.replace(tzinfo=UTC), x.significance_score),
            reverse=True,
        )
        return items[:target_count]

    def _accept_item(
        self,
        item: FinnhubNewsItem | None,
        published_after: datetime,
        published_before: datetime,
        seen_keys: set[str],
    ) -> bool:
        if item is None:
            return False
        if item.published_at is not None:
            if item.published_at < published_after or item.published_at > published_before:
                return False
        if is_duplicate_article(item.url, item.title, seen_keys):
            return False
        return True

    def _request_general_news(self) -> list[dict]:
        with httpx.Client(timeout=self.timeout_seconds) as client:
            response = client.get(
                GENERAL_NEWS_URL,
                params={"category": "general", "token": self.api_key},
            )
            response.raise_for_status()
            payload = response.json()
        return payload if isinstance(payload, list) else []

    def _request_company_news(self, symbol: str, *, date_from: str, date_to: str) -> list[dict]:
        try:
            with httpx.Client(timeout=self.timeout_seconds) as client:
                response = client.get(
                    COMPANY_NEWS_URL,
                    params={
                        "symbol": symbol,
                        "from": date_from,
                        "to": date_to,
                        "token": self.api_key,
                    },
                )
                response.raise_for_status()
                payload = response.json()
            return payload if isinstance(payload, list) else []
        except Exception:
            return []

    def _parse_item(self, raw_item: dict, fallback_ticker: str | None = None) -> FinnhubNewsItem | None:
        if not isinstance(raw_item, dict):
            return None
        title = str(raw_item.get("headline") or "").strip()
        if not title:
            return None
        raw_summary = str(raw_item.get("summary") or title).strip()
        summary = _summarize_text(raw_summary)
        raw_source = str(raw_item.get("source") or "").strip()
        source = f"Finnhub ({raw_source})" if raw_source else "Finnhub"
        url = str(raw_item.get("url") or "").strip() or None
        published_at = _parse_epoch(raw_item.get("datetime"))

        tickers: list[str] = []
        related = str(raw_item.get("related") or "").strip()
        if related:
            for part in related.split(","):
                sym = part.strip().upper()
                if sym and len(sym) <= 12:
                    tickers.append(sym)
        if fallback_ticker and fallback_ticker not in tickers:
            tickers.insert(0, fallback_ticker)

        significance_score = 1.5 if tickers else 1.0
        return FinnhubNewsItem(
            title=title,
            summary=summary,
            source=source,
            url=url,
            published_at=published_at,
            tickers=list(dict.fromkeys(tickers)),
            significance_score=significance_score,
        )


def _parse_epoch(value: object) -> datetime | None:
    if value is None:
        return None
    try:
        ts = float(value)
        if ts <= 0:
            return None
        return datetime.fromtimestamp(ts, tz=UTC)
    except (TypeError, ValueError, OSError):
        return None


def _summarize_text(text: str) -> str:
    cleaned = re.sub(r"<[^>]+>", " ", text)
    normalized = re.sub(r"\s+", " ", cleaned).strip()
    if len(normalized) <= SUMMARY_LIMIT:
        return normalized
    return normalized[: SUMMARY_LIMIT - 3].rstrip() + "..."
