from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
import html
import re
import xml.etree.ElementTree as ET

import httpx

from app.news.dedup import is_duplicate_article, news_item_keys, register_article_keys

SUMMARY_LIMIT = 220

# Curated, high-signal, API-key-free financial RSS feeds (US + KR)
FINANCIAL_RSS_FEEDS: tuple[tuple[str, str], ...] = (
    ("CNBC Markets", "https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=15839135"),
    ("CNBC Top News", "https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=100003114"),
    ("MarketWatch", "https://feeds.content.dowjones.io/public/rss/mw_topstories"),
    ("한국경제 증권", "https://www.hankyung.com/feed/finance"),
    ("매일경제 증권", "https://www.mk.co.kr/rss/50200011/"),
)

USER_AGENT = "Mozilla/5.0 (compatible; AIStockArenaBot/2.0; +https://aistockarena.com)"


@dataclass(slots=True)
class RSSNewsItem:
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


class FinancialRSSNewsClient:
    def __init__(
        self,
        feeds: tuple[tuple[str, str], ...] = FINANCIAL_RSS_FEEDS,
        timeout_seconds: float = 15.0,
    ) -> None:
        self.feeds = feeds
        self.timeout_seconds = timeout_seconds

    def fetch_recent_news(
        self,
        *,
        published_after: datetime,
        published_before: datetime,
        target_count: int = 8,
        existing_keys: set[str] | None = None,
    ) -> list[RSSNewsItem]:
        existing_keys = existing_keys or set()
        seen_keys = set(existing_keys)
        items: list[RSSNewsItem] = []

        # Allow a 90-minute lookback window so RSS feed caching delays do not drop fresh items
        effective_after = min(published_after, published_before - timedelta(minutes=90))

        with httpx.Client(
            timeout=self.timeout_seconds,
            follow_redirects=True,
            headers={"User-Agent": USER_AGENT},
        ) as client:
            for feed_name, feed_url in self.feeds:
                xml_text = self._fetch_feed(client, feed_url)
                if not xml_text:
                    continue
                for item in parse_rss_xml(xml_text, feed_name=feed_name):
                    if item.published_at is not None:
                        if item.published_at < effective_after or item.published_at > published_before + timedelta(minutes=5):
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

    def _fetch_feed(self, client: httpx.Client, url: str) -> str | None:
        try:
            resp = client.get(url)
            resp.raise_for_status()
            return resp.text
        except Exception:
            return None


def parse_rss_xml(xml_text: str, *, feed_name: str) -> list[RSSNewsItem]:
    try:
        root = ET.fromstring(xml_text.strip())
    except ET.ParseError:
        return []

    results: list[RSSNewsItem] = []
    # Support both RSS 2.0 (<item>) and Atom (<entry>)
    nodes = root.findall(".//item") or root.findall(".//{http://www.w3.org/2005/Atom}entry")
    for node in nodes[:15]:
        title = _clean_text(_child_text(node, "title"))
        if not title:
            continue
        link = _extract_link(node)
        raw_desc = _child_text(node, "description") or _child_text(node, "summary") or title
        summary = _summarize_text(_clean_text(raw_desc) or title)
        pub_raw = (
            _child_text(node, "pubDate")
            or _child_text(node, "published")
            or _child_text(node, "updated")
        )
        published_at = _parse_rss_date(pub_raw)
        results.append(
            RSSNewsItem(
                title=title,
                summary=summary,
                source=f"RSS ({feed_name})",
                url=link,
                published_at=published_at,
                tickers=[],
                significance_score=1.0,
            )
        )
    return results


def _child_text(node: ET.Element, tag_name: str) -> str:
    for child in node:
        local = child.tag.rsplit("}", 1)[-1]
        if local == tag_name and child.text:
            return child.text.strip()
    return ""


def _extract_link(node: ET.Element) -> str | None:
    for child in node:
        local = child.tag.rsplit("}", 1)[-1]
        if local == "link":
            href = child.attrib.get("href")
            if href:
                return href.strip()
            if child.text and child.text.strip():
                return child.text.strip()
    return None


def _parse_rss_date(value: str) -> datetime | None:
    if not value:
        return None
    text = value.strip()
    try:
        parsed = parsedate_to_datetime(text)
        return parsed.astimezone(UTC) if parsed.tzinfo else parsed.replace(tzinfo=UTC)
    except (TypeError, ValueError):
        pass
    try:
        iso = text[:-1] + "+00:00" if text.endswith("Z") else text
        parsed = datetime.fromisoformat(iso)
        return parsed.astimezone(UTC) if parsed.tzinfo else parsed.replace(tzinfo=UTC)
    except ValueError:
        return None


def _clean_text(text: str) -> str:
    unescaped = html.unescape(text or "")
    stripped = re.sub(r"<[^>]+>", " ", unescaped)
    return re.sub(r"\s+", " ", stripped).strip()


def _summarize_text(text: str) -> str:
    if len(text) <= SUMMARY_LIMIT:
        return text
    return text[: SUMMARY_LIMIT - 3].rstrip() + "..."
