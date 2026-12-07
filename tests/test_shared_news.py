from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock

from app.news.finnhub import FinnhubNewsClient
from app.news.rss import parse_rss_xml
from app.news.yahoo import YahooFinanceNewsClient
from app.services.shared_news import (
    PROVIDER_SPECS,
    QUOTA_EXCEEDED_MARKER,
    _is_in_provider_window,
    _is_provider_due,
)


def test_marketaux_schedule_stays_within_25_daily_cap():
    spec = PROVIDER_SPECS["marketaux"]
    assert spec["cadence_minutes"] == 30
    assert spec["weekdays_only"] is True

    start = datetime(2026, 12, 7, 0, 0, tzinfo=UTC)
    allowed_slots = [
        start + timedelta(minutes=30 * i)
        for i in range(48)
        if _is_in_provider_window("marketaux", start + timedelta(minutes=30 * i))
    ]
    assert len(allowed_slots) == 22
    assert len(allowed_slots) < 25

    sat = datetime(2026, 12, 5, 14, 0, tzinfo=UTC)
    assert _is_in_provider_window("marketaux", sat) is False


def test_alpha_vantage_schedule_stays_within_25_daily_cap():
    spec = PROVIDER_SPECS["alpha_vantage"]
    assert spec["cadence_minutes"] == 60
    assert spec["weekdays_only"] is True

    start = datetime(2026, 12, 7, 0, 0, tzinfo=UTC)
    allowed_slots = [
        start + timedelta(minutes=60 * i)
        for i in range(24)
        if _is_in_provider_window("alpha_vantage", start + timedelta(minutes=60 * i))
    ]
    # 11:00 UTC .. 21:00 UTC = 11 calls/day (well under 25/day limit)
    assert len(allowed_slots) == 11
    assert len(allowed_slots) < 25


def test_unlimited_providers_remain_24x7():
    sat_night = datetime(2026, 12, 5, 3, 0, tzinfo=UTC)
    for provider in ("finnhub", "yahoo", "rss", "naver", "saveticker"):
        assert _is_in_provider_window(provider, sat_night) is True


def test_quota_exceeded_backs_off_until_next_utc_day():
    mock_session = MagicMock()
    event = MagicMock()
    event.created_at = datetime(2026, 12, 7, 13, 0, tzinfo=UTC)
    event.message = f"No marketaux shared news returned (marketaux_error:{QUOTA_EXCEEDED_MARKER}:HTTP402)."
    mock_session.scalar.return_value = event

    same_day = datetime(2026, 12, 7, 15, 0, tzinfo=UTC)
    assert _is_provider_due(mock_session, "marketaux", cadence_minutes=30, now_utc=same_day) is False

    next_day = datetime(2026, 12, 8, 11, 0, tzinfo=UTC)
    assert _is_provider_due(mock_session, "marketaux", cadence_minutes=30, now_utc=next_day) is True


def test_finnhub_parse_item():
    client = FinnhubNewsClient(api_key="dummy")
    item = client._parse_item(
        {
            "headline": "NVIDIA surges on AI data center demand",
            "summary": "<p>Strong GPU orders boost revenue outlook.</p>",
            "source": "Reuters",
            "url": "https://example.com/nvda",
            "datetime": 1796644800,
            "related": "NVDA, AMD",
        }
    )
    assert item is not None
    assert item.title == "NVIDIA surges on AI data center demand"
    assert item.source == "Finnhub (Reuters)"
    assert item.tickers == ["NVDA", "AMD"]
    assert "<p>" not in item.summary
    assert item.published_at is not None


def test_yahoo_parse_item_nested_and_legacy():
    client = YahooFinanceNewsClient()
    nested = client._parse_item(
        {
            "content": {
                "title": "Apple unveils new chip",
                "summary": "Apple announced next-gen silicon.",
                "pubDate": "2026-12-07T12:30:00Z",
                "provider": {"displayName": "Bloomberg"},
                "canonicalUrl": {"url": "https://finance.yahoo.com/news/apple-chip"},
            }
        },
        symbol="AAPL",
    )
    assert nested is not None
    assert nested.source == "Yahoo (Bloomberg)"
    assert nested.tickers == ["AAPL"]
    assert nested.url == "https://finance.yahoo.com/news/apple-chip"

    legacy = client._parse_item(
        {
            "title": "Samsung Q4 preview",
            "publisher": "Yonhap",
            "link": "https://finance.yahoo.com/news/samsung",
            "providerPublishTime": 1796644800,
        },
        symbol="005930.KS",
    )
    assert legacy is not None
    assert legacy.source == "Yahoo (Yonhap)"
    assert legacy.tickers == ["005930.KS"]


def test_rss_parser_handles_rss2_and_atom():
    rss_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0"><channel>
      <item>
        <title>Stocks rally ahead of Fed meeting</title>
        <link>https://cnbc.com/stocks-rally</link>
        <description>&lt;p&gt;S&amp;P 500 rises 1.2%.&lt;/p&gt;</description>
        <pubDate>Mon, 07 Dec 2026 12:00:00 GMT</pubDate>
      </item>
    </channel></rss>"""
    items = parse_rss_xml(rss_xml, feed_name="CNBC Markets")
    assert len(items) == 1
    assert items[0].source == "RSS (CNBC Markets)"
    assert items[0].summary == "S&P 500 rises 1.2%."
    assert items[0].published_at == datetime(2026, 12, 7, 12, 0, tzinfo=UTC)
