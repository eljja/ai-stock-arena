from __future__ import annotations

import re
from datetime import UTC, datetime, time, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import AdminSetting, ExecutionEvent, SharedNewsBatch, SharedNewsItem
from app.news.alpha_vantage import AlphaVantageNewsClient
from app.news.dedup import is_duplicate_article, news_item_keys, register_article_keys
from app.news.finnhub import FinnhubNewsClient
from app.news.marketaux import MarketauxNewsClient
from app.news.naver import NaverNewsClient
from app.news.rss import FinancialRSSNewsClient
from app.news.saveticker import SaveTickerNewsClient
from app.news.yahoo import YahooFinanceNewsClient
from app.services.admin import get_runtime_settings
from app.services.execution_events import create_execution_event

NEWS_STATE_KEY = "shared_news_state"
DEFAULT_NEWS_REFRESH_INTERVAL_MINUTES = 30
RECENT_DEDUPE_HOURS = 24
CONTEXT_LOOKBACK_MINUTES = 60
DEFAULT_NEWS_MODE = "shared_multi_provider"
DEVELOPMENT_FALLBACK = "development_fallback"
LIVE_STRICT = "live_strict"
GLOBAL_NEWS_SCOPE = "GLOBAL"
PROVIDER_SPECS = {
    "finnhub": {"cadence_minutes": 15, "target_count": 8},
    "yahoo": {"cadence_minutes": 20, "target_count": 8},
    "rss": {"cadence_minutes": 20, "target_count": 8},
    "naver": {"cadence_minutes": 20, "target_count": 5},
    "saveticker": {"cadence_minutes": 15, "target_count": 5},
    "marketaux": {
        "cadence_minutes": 30,
        "target_count": 3,
        "window_start_utc": time(11, 0),  # 20:00 KST (US pre-market)
        "window_end_utc": time(22, 0),    # 07:00 KST (US close/after-hours); 30m -> max 22 calls/day (<25 free cap)
        "weekdays_only": True,
    },
    "alpha_vantage": {
        "cadence_minutes": 60,
        "target_count": 5,
        "window_start_utc": time(11, 0),  # 20:00 KST (US pre-market)
        "window_end_utc": time(22, 0),    # 07:00 KST; 60m -> max 11 calls/day (<25 free cap)
        "weekdays_only": True,
    },
}
DEFAULT_PROVIDER_FLAGS = {name: True for name in PROVIDER_SPECS}
QUOTA_EXCEEDED_MARKER = "QUOTA_EXCEEDED"


def get_shared_news_state(session: Session) -> dict:
    setting = session.scalar(select(AdminSetting).where(AdminSetting.key == NEWS_STATE_KEY))
    if setting is None:
        state = {"markets": {}}
        setting = AdminSetting(key=NEWS_STATE_KEY, value_json=state)
        session.add(setting)
        session.flush()
        return state
    value = setting.value_json or {}
    if "markets" not in value:
        value = {"markets": {**value.get("markets", {})}}
        setting.value_json = value
        session.flush()
    return value


def update_shared_news_state(
    session: Session,
    market_code: str,
    *,
    last_started_at: datetime | None = None,
    last_completed_at: datetime | None = None,
    last_status: str | None = None,
    last_message: str | None = None,
) -> dict:
    state = get_shared_news_state(session)
    markets = state.setdefault("markets", {})
    entry = {**markets.get(market_code, {})}
    if last_started_at is not None:
        entry["last_started_at"] = _serialize_datetime(last_started_at)
    if last_completed_at is not None:
        entry["last_completed_at"] = _serialize_datetime(last_completed_at)
    if last_status is not None:
        entry["last_status"] = last_status
    if last_message is not None:
        entry["last_message"] = last_message
    markets[market_code] = entry
    setting = session.scalar(select(AdminSetting).where(AdminSetting.key == NEWS_STATE_KEY))
    if setting is None:
        setting = AdminSetting(key=NEWS_STATE_KEY, value_json=state)
        session.add(setting)
    else:
        setting.value_json = state
        setting.updated_at = datetime.now(UTC)
    session.flush()
    return entry


def run_due_news_refreshes(session: Session) -> list[str]:
    runtime_settings = get_runtime_settings(session)
    if not runtime_settings.get("news_enabled", False):
        return []

    enabled_providers = {**DEFAULT_PROVIDER_FLAGS, **(runtime_settings.get("news_providers", {}) or {})}
    active_weekdays = runtime_settings.get("active_weekdays", [0, 1, 2, 3, 4])
    results: list[str] = []
    for provider in _enabled_providers(enabled_providers):
        cadence_minutes = _provider_cadence_minutes(provider)
        if not _is_provider_due(session, provider, cadence_minutes=cadence_minutes, active_weekdays=active_weekdays):
            continue
        try:
            results.append(refresh_shared_news_for_provider(session, provider, trigger_source="scheduler"))
            session.commit()
        except Exception as exc:
            session.rollback()
            message = f"{provider} refresh failed: {exc}"
            update_shared_news_state(
                session,
                GLOBAL_NEWS_SCOPE,
                last_completed_at=datetime.now(UTC),
                last_status="error",
                last_message=message,
            )
            create_execution_event(
                session,
                event_type="news",
                target_type="provider",
                market_code=GLOBAL_NEWS_SCOPE,
                trigger_source="scheduler",
                status="error",
                code=_provider_event_code(provider),
                message=message,
            )
            session.commit()
            results.append(message)
    return results


def refresh_shared_news_for_market(session: Session, market_code: str, *, trigger_source: str = "scheduler") -> str:
    return refresh_shared_news_all(session, trigger_source=trigger_source)


def refresh_shared_news_all(session: Session, *, trigger_source: str = "scheduler") -> str:
    runtime_settings = get_runtime_settings(session)
    enabled_providers = {**DEFAULT_PROVIDER_FLAGS, **(runtime_settings.get("news_providers", {}) or {})}
    messages: list[str] = []
    for provider in _enabled_providers(enabled_providers):
        try:
            messages.append(refresh_shared_news_for_provider(session, provider, trigger_source=trigger_source))
            session.commit()
        except Exception as exc:
            session.rollback()
            message = f"{provider} refresh failed: {exc}"
            update_shared_news_state(
                session,
                GLOBAL_NEWS_SCOPE,
                last_completed_at=datetime.now(UTC),
                last_status="error",
                last_message=message,
            )
            create_execution_event(
                session,
                event_type="news",
                target_type="provider",
                market_code=GLOBAL_NEWS_SCOPE,
                trigger_source=trigger_source,
                status="error",
                code=_provider_event_code(provider),
                message=message,
            )
            session.commit()
            messages.append(message)
    return " | ".join(messages) if messages else "No configured news providers."


def refresh_shared_news_for_provider(session: Session, provider: str, *, trigger_source: str = "scheduler") -> str:
    runtime_settings = get_runtime_settings(session)
    started_at = datetime.now(UTC)
    cadence_minutes = _provider_cadence_minutes(provider)
    target_count = _provider_target_count(provider)
    dedup_enabled = bool(runtime_settings.get("news_dedup_enabled", True))
    update_shared_news_state(
        session,
        GLOBAL_NEWS_SCOPE,
        last_started_at=started_at,
        last_status="running",
        last_message=f"Refreshing {provider} shared news.",
    )
    session.flush()

    window_end = datetime.now(UTC)
    window_start = window_end - timedelta(minutes=cadence_minutes)
    recent_keys = _recent_news_keys(session, now=window_end) if dedup_enabled else set()
    provider_items, provider_status = _collect_provider_news(
        provider=provider,
        published_after=window_start,
        published_before=window_end,
        existing_keys=recent_keys,
        target_count=target_count,
    )

    if not provider_items:
        message = f"No {provider} shared news returned in the last {cadence_minutes}m ({provider_status})."
        update_shared_news_state(
            session,
            GLOBAL_NEWS_SCOPE,
            last_completed_at=window_end,
            last_status="empty",
            last_message=message,
        )
        create_execution_event(
            session,
            event_type="news",
            target_type="provider",
            market_code=GLOBAL_NEWS_SCOPE,
            trigger_source=trigger_source,
            status="empty",
            code=_provider_event_code(provider),
            message=message,
        )
        return message

    provider_items.sort(key=lambda item: ((getattr(item, 'published_at', None) or datetime.min.replace(tzinfo=UTC)), float(getattr(item, 'significance_score', 0.0))), reverse=True)
    batch = _store_news_batch(session, provider, provider_items[:target_count], created_at=window_end, window_label=f"{cadence_minutes}m")
    if batch is None:
        message = f"No new unique {provider} shared news items to store in the last {cadence_minutes}m ({provider_status})."
        update_shared_news_state(
            session,
            GLOBAL_NEWS_SCOPE,
            last_completed_at=window_end,
            last_status="success",
            last_message=message,
        )
        create_execution_event(
            session,
            event_type="news",
            target_type="provider",
            market_code=GLOBAL_NEWS_SCOPE,
            trigger_source=trigger_source,
            status="success",
            code=_provider_event_code(provider),
            message=message,
        )
        return message

    if runtime_settings.get("news_mode") != DEFAULT_NEWS_MODE:
        runtime_settings["news_mode"] = DEFAULT_NEWS_MODE
        setting = session.scalar(select(AdminSetting).where(AdminSetting.key == "runtime_controls"))
        if setting is not None:
            setting.value_json = runtime_settings
            setting.updated_at = datetime.now(UTC)

    saved_count = getattr(batch, "_saved_count", len(provider_items[:target_count]))
    message = f"Stored {saved_count} {provider} shared news items in batch {batch.batch_key} using {cadence_minutes}m window ({provider_status})."
    update_shared_news_state(
        session,
        GLOBAL_NEWS_SCOPE,
        last_completed_at=window_end,
        last_status="success",
        last_message=message,
    )
    create_execution_event(
        session,
        event_type="news",
        target_type="provider",
        market_code=GLOBAL_NEWS_SCOPE,
        trigger_source=trigger_source,
        status="success",
        code=_provider_event_code(provider),
        message=message,
    )
    return message


def recent_news_context(session: Session, market_code: str, *, minutes: int = CONTEXT_LOOKBACK_MINUTES, limit: int = 10) -> list[dict]:
    threshold = datetime.now(UTC) - timedelta(minutes=minutes)
    runtime_settings = get_runtime_settings(session)
    dedup_enabled = bool(runtime_settings.get("news_dedup_enabled", True))
    rows = session.scalars(
        select(SharedNewsItem)
        .where((SharedNewsItem.published_at >= threshold) | (SharedNewsItem.created_at >= threshold))
        .order_by(SharedNewsItem.published_at.desc(), SharedNewsItem.created_at.desc(), SharedNewsItem.id.desc())
    ).all()
    items: list[dict] = []
    seen_keys: set[str] = set()
    for row in rows:
        if dedup_enabled and is_duplicate_article(row.url, row.title, seen_keys):
            continue
        register_article_keys(row.url, row.title, seen_keys)
        items.append(
            {
                "title": row.title,
                "summary": row.summary,
                "source": row.source,
                "url": row.url,
                "published_at": row.published_at.isoformat() if row.published_at else None,
                "tickers": list(row.tickers_json or []),
            }
        )
        if len(items) >= limit:
            break
    return items


def get_shared_news_status(session: Session) -> dict[str, dict]:
    runtime_settings = get_runtime_settings(session)
    enabled_providers = {**DEFAULT_PROVIDER_FLAGS, **(runtime_settings.get("news_providers", {}) or {})}
    active_weekdays = runtime_settings.get("active_weekdays", [0, 1, 2, 3, 4])
    state = get_shared_news_state(session)
    entry = state.get("markets", {}).get(GLOBAL_NEWS_SCOPE, {})
    shared_payload = {
        "news_in_active_window": bool(runtime_settings.get("news_enabled", False)),
        "news_is_due": any(_is_provider_due(session, provider, cadence_minutes=_provider_cadence_minutes(provider), active_weekdays=active_weekdays) for provider in _enabled_providers(enabled_providers)) if runtime_settings.get("news_enabled", False) else False,
        "news_last_started_at": _deserialize_datetime(entry.get("last_started_at")),
        "news_last_completed_at": _deserialize_datetime(entry.get("last_completed_at")),
        "news_last_status": entry.get("last_status"),
        "news_last_message": entry.get("last_message"),
    }
    payload = {GLOBAL_NEWS_SCOPE: shared_payload}
    for market_code in (runtime_settings.get("markets", {}) or {}).keys():
        payload[str(market_code).upper()] = dict(shared_payload)
    return payload


def _enabled_providers(enabled_providers: dict[str, bool]) -> list[str]:
    providers: list[str] = []
    for provider in PROVIDER_SPECS:
        if enabled_providers.get(provider, True):
            providers.append(provider)
    return providers


def _provider_cadence_minutes(provider: str) -> int:
    return int(PROVIDER_SPECS[provider]["cadence_minutes"])


def _provider_target_count(provider: str) -> int:
    return int(PROVIDER_SPECS[provider]["target_count"])


def _provider_event_code(provider: str) -> str:
    return provider.upper()


def _as_utc_aware(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _is_in_provider_window(provider: str, now_utc: datetime, active_weekdays: list[int] | None = None) -> bool:
    spec = PROVIDER_SPECS.get(provider, {})
    if spec.get("weekdays_only"):
        weekdays = active_weekdays if active_weekdays is not None else [0, 1, 2, 3, 4]
        if now_utc.weekday() not in weekdays:
            return False
    start_t = spec.get("window_start_utc")
    end_t = spec.get("window_end_utc")
    if isinstance(start_t, time) and isinstance(end_t, time):
        current_t = now_utc.timetz().replace(tzinfo=None)
        if start_t <= end_t:
            return start_t <= current_t < end_t
        return current_t >= start_t or current_t < end_t
    return True


def _is_provider_due(
    session: Session,
    provider: str,
    *,
    cadence_minutes: int,
    now_utc: datetime | None = None,
    active_weekdays: list[int] | None = None,
) -> bool:
    current_utc = _as_utc_aware(now_utc) if now_utc is not None else datetime.now(UTC)
    if not _is_in_provider_window(provider, current_utc, active_weekdays=active_weekdays):
        return False

    latest = session.scalar(
        select(ExecutionEvent)
        .where(ExecutionEvent.event_type == "news")
        .where(ExecutionEvent.target_type == "provider")
        .where(ExecutionEvent.market_code == GLOBAL_NEWS_SCOPE)
        .where(ExecutionEvent.code == _provider_event_code(provider))
        .order_by(ExecutionEvent.created_at.desc())
        .limit(1)
    )
    if latest is None or latest.created_at is None:
        return True

    latest_utc = _as_utc_aware(latest.created_at)
    # If provider hit daily API quota today (UTC), back off until next UTC day reset
    if QUOTA_EXCEEDED_MARKER in (latest.message or "") and latest_utc.date() == current_utc.date():
        return False

    return current_utc >= latest_utc + timedelta(minutes=cadence_minutes)


def _collect_provider_news(
    *,
    provider: str,
    published_after: datetime,
    published_before: datetime,
    existing_keys: set[str],
    target_count: int,
) -> tuple[list[object], str]:
    if provider == "marketaux":
        try:
            items = MarketauxNewsClient().fetch_recent_news(
                GLOBAL_NEWS_SCOPE,
                published_after=published_after,
                published_before=published_before,
                target_count=target_count,
                max_pages=1,
                existing_keys=existing_keys,
                collection_policy=LIVE_STRICT,
            )
            return items, f"marketaux:{len(items)}"
        except Exception as exc:
            status_code = getattr(getattr(exc, "response", None), "status_code", None)
            if status_code in (402, 429):
                return [], f"marketaux_error:{QUOTA_EXCEEDED_MARKER}:HTTP{status_code}"
            if status_code is not None:
                return [], f"marketaux_error:{exc.__class__.__name__}:HTTP{status_code}"
            return [], f"marketaux_error:{exc.__class__.__name__}"
    if provider == "naver":
        try:
            items = NaverNewsClient().fetch_recent_news(
                published_after=published_after,
                published_before=published_before,
                target_count=target_count,
                existing_keys=existing_keys,
            )
            return items, f"naver:{len(items)}"
        except Exception as exc:
            return [], f"naver_error:{exc.__class__.__name__}"
    if provider == "saveticker":
        try:
            items = SaveTickerNewsClient().fetch_recent_news(
                published_after=published_after,
                published_before=published_before,
                target_count=target_count,
                existing_keys=existing_keys,
            )
            return items, f"saveticker:{len(items)}"
        except Exception as exc:
            return [], f"saveticker_error:{exc.__class__.__name__}"
    if provider == "finnhub":
        try:
            items = FinnhubNewsClient().fetch_recent_news(
                published_after=published_after,
                published_before=published_before,
                target_count=target_count,
                existing_keys=existing_keys,
            )
            return items, f"finnhub:{len(items)}"
        except Exception as exc:
            status_code = getattr(getattr(exc, "response", None), "status_code", None)
            if status_code == 429:
                return [], f"finnhub_error:HTTP429"
            return [], f"finnhub_error:{exc.__class__.__name__}"
    if provider == "yahoo":
        try:
            items = YahooFinanceNewsClient().fetch_recent_news(
                published_after=published_after,
                published_before=published_before,
                target_count=target_count,
                existing_keys=existing_keys,
            )
            return items, f"yahoo:{len(items)}"
        except Exception as exc:
            return [], f"yahoo_error:{exc.__class__.__name__}"
    if provider == "rss":
        try:
            items = FinancialRSSNewsClient().fetch_recent_news(
                published_after=published_after,
                published_before=published_before,
                target_count=target_count,
                existing_keys=existing_keys,
            )
            return items, f"rss:{len(items)}"
        except Exception as exc:
            return [], f"rss_error:{exc.__class__.__name__}"
    if provider == "alpha_vantage":
        try:
            items = AlphaVantageNewsClient().fetch_recent_news(
                published_after=published_after,
                published_before=published_before,
                target_count=target_count,
                existing_keys=existing_keys,
            )
            return items, f"alpha_vantage:{len(items)}"
        except Exception as exc:
            err_lower = str(exc).lower()
            if "rate limit" in err_lower or "25 requests" in err_lower or "call frequency" in err_lower:
                return [], f"alpha_vantage_error:{QUOTA_EXCEEDED_MARKER}"
            return [], f"alpha_vantage_error:{exc.__class__.__name__}"
    raise ValueError(f"Unsupported news provider: {provider}")


def _recent_news_keys(session: Session, *, now: datetime) -> set[str]:
    threshold = now - timedelta(hours=RECENT_DEDUPE_HOURS)
    rows = session.scalars(
        select(SharedNewsItem)
        .where((SharedNewsItem.published_at >= threshold) | (SharedNewsItem.created_at >= threshold))
    ).all()
    seen_keys: set[str] = set()
    for row in rows:
        register_article_keys(row.url, row.title, seen_keys)
    return seen_keys


def _store_news_batch(
    session: Session,
    provider: str,
    articles: list[object],
    *,
    created_at: datetime,
    window_label: str,
) -> SharedNewsBatch | None:
    recent_keys = _recent_news_keys(session, now=created_at)
    seen_in_batch = set(recent_keys)
    filtered_articles: list[object] = []
    for article in articles:
        url = getattr(article, "url", None)
        title = getattr(article, "title", None)
        if is_duplicate_article(url, title, seen_in_batch):
            continue
        register_article_keys(url, title, seen_in_batch)
        filtered_articles.append(article)

    if not filtered_articles:
        return None

    batch_key = f"{provider}:{GLOBAL_NEWS_SCOPE}:{created_at.strftime('%Y%m%dT%H%M%S')}"
    batch = SharedNewsBatch(
        batch_key=batch_key,
        market_code=GLOBAL_NEWS_SCOPE,
        source=provider,
        summary=f"{len(filtered_articles)} items collected for the {provider} provider using the {window_label} refresh window.",
        is_active=True,
        created_at=created_at,
    )
    session.add(batch)
    for article in filtered_articles:
        session.add(
            SharedNewsItem(
                batch_key=batch_key,
                market_code=GLOBAL_NEWS_SCOPE,
                title=article.title,
                summary=article.summary,
                source=article.source,
                url=article.url,
                published_at=article.published_at,
                tickers_json=article.tickers,
                created_at=created_at,
            )
        )
    session.flush()
    setattr(batch, "_saved_count", len(filtered_articles))
    return batch


def _row_key(row: SharedNewsItem) -> str:
    keys = news_item_keys(row.url, row.title)
    return keys[0] if keys else f"title::{row.title or ''}"


def _serialize_datetime(value: datetime | None) -> str | None:
    if value is None:
        return None
    return value.astimezone(UTC).isoformat()


def _deserialize_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)
