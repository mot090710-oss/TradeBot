"""Dependency injection container — builds all runtime collaborators."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

from config import Settings
from core.cache import TTLCache
from core.concurrency import AsyncRequestGate
from core.events import EventDispatcher
from core.metrics import MetricsCollector
from core.rate_limiter import PairCooldownManager, UserRateLimiter
from domain.scoring.scorer import SignalScorer
from domain.strategies.scalp_strategy import ScalpStrategy
from domain.strategies.swing_strategy import SwingStrategy
from domain.strategies.position_strategy import PositionStrategy
from infrastructure.ai.heuristic_neural_advisor import HeuristicNeuralAdvisor
from infrastructure.ai.heuristic_sentiment import HeuristicSentimentAnalyzer
from infrastructure.clock.system_clock import SystemClock
from infrastructure.market.bybit_ccxt_provider import BybitCcxtMarketProvider
from infrastructure.market.multi_provider import MultiMarketProvider
from infrastructure.news.rss_news_provider import RssNewsProvider
from infrastructure.persistence.sqlite_repo import SQLiteSignalRepository
from infrastructure.persistence.sqlite_subscription_repo import SQLiteSubscriptionRepository


@dataclass
class Container:
    """Holds all runtime dependencies, created by ``build()``.

    Keeps a list of async closeable resources for graceful shutdown.
    """

    logger: logging.Logger
    metrics: MetricsCollector
    cache: TTLCache[str, Any]
    request_gate: AsyncRequestGate
    clock: SystemClock
    event_dispatcher: EventDispatcher
    rate_limiter: UserRateLimiter
    cooldown_manager: PairCooldownManager
    repository: SQLiteSignalRepository
    subscription_repo: SQLiteSubscriptionRepository
    market_provider: MultiMarketProvider
    scorer: SignalScorer
    neural_advisor: HeuristicNeuralAdvisor | None
    sentiment_analyzer: HeuristicSentimentAnalyzer | None
    news_provider: RssNewsProvider | None
    swing_strategy: SwingStrategy
    scalp_strategy: ScalpStrategy
    position_strategy: PositionStrategy
    # Use cases are created lazily by the caller because they depend on
    # many of the objects above.
    _closeables: list[Any] = field(default_factory=list, repr=False)

    async def close(self) -> None:
        """Gracefully close all resources in reverse order."""
        for obj in reversed(self._closeables):
            try:
                await obj.close()
            except Exception:
                pass


async def build(settings: Settings, logger: logging.Logger) -> Container:
    """Wire up the full dependency graph and return a ``Container``."""

    metrics = MetricsCollector()
    cache: TTLCache[str, Any] = TTLCache(ttl_seconds=settings.cache_ttl_seconds)
    request_gate = AsyncRequestGate(limit=settings.exchange_concurrency)
    clock = SystemClock()
    event_dispatcher = EventDispatcher(logger=logger)
    rate_limiter = UserRateLimiter(max_requests=settings.user_rate_limit_per_min, window_seconds=60)
    cooldown_manager = PairCooldownManager(cooldown_seconds=settings.cooldown_seconds)

    repository = SQLiteSignalRepository(db_path=settings.db_path, logger=logger)
    await repository.init()

    subscription_repo = SQLiteSubscriptionRepository(db_path=settings.db_path)
    await subscription_repo.init()

    crypto_provider = BybitCcxtMarketProvider(
        cache=cache,
        gate=request_gate,
        metrics=metrics,
        timeout_seconds=settings.api_timeout_seconds,
        logger=logger,
        retries=1,
    )

    mt5_provider = None
    if settings.mt5_enabled:
        try:
            from infrastructure.market.mt5_provider import MT5MarketProvider

            mt5_provider = MT5MarketProvider(
                cache=cache,
                gate=request_gate,
                metrics=metrics,
                logger=logger,
                mt5_path=settings.mt5_path or None,
                login=settings.mt5_login or None,
                password=settings.mt5_password or None,
                server=settings.mt5_server or None,
            )
            try:
                await mt5_provider._ensure_init()
                from presentation.catalog.instruments import (
                    set_available_otc,
                    SCALP_CATEGORIES,
                )
                all_otc_symbols = [
                    a.symbol
                    for cat in SCALP_CATEGORIES if cat.market == "otc"
                    for a in cat.assets
                ]
                available = await mt5_provider.discover_available_otc(all_otc_symbols)
                set_available_otc(available)
                logger.info(
                    "OTC availability: %d/%d symbols have data",
                    len(available), len(all_otc_symbols),
                )
            except Exception as init_exc:
                logger.warning("MT5 eager init failed (will retry lazily): %s", init_exc)
            logger.info("MT5 provider configured (Forex / OTC enabled)")
        except Exception as exc:
            logger.warning("MT5 provider unavailable: %s", exc)

    market_provider = MultiMarketProvider(
        crypto_provider=crypto_provider,
        mt5_provider=mt5_provider,
        logger=logger,
    )

    scorer = SignalScorer(settings=settings)
    neural_advisor = (
        HeuristicNeuralAdvisor(
            confidence_threshold=settings.neural_confidence_threshold,
            max_score_bonus=settings.neural_max_score_bonus,
        )
        if settings.ff_neural_confirmation
        else None
    )
    sentiment_analyzer = (
        HeuristicSentimentAnalyzer(
            logger=logger,
            http_timeout=settings.sentiment_http_timeout,
        )
        if settings.sentiment_enabled
        else None
    )

    swing_strategy = SwingStrategy(settings=settings)
    scalp_strategy = ScalpStrategy(settings=settings)
    position_strategy = PositionStrategy(settings=settings)

    news_provider = RssNewsProvider(logger=logger)

    closeables = [subscription_repo, repository, market_provider]

    return Container(
        logger=logger,
        metrics=metrics,
        cache=cache,
        request_gate=request_gate,
        clock=clock,
        event_dispatcher=event_dispatcher,
        rate_limiter=rate_limiter,
        cooldown_manager=cooldown_manager,
        repository=repository,
        subscription_repo=subscription_repo,
        market_provider=market_provider,
        scorer=scorer,
        neural_advisor=neural_advisor,
        sentiment_analyzer=sentiment_analyzer,
        news_provider=news_provider,
        swing_strategy=swing_strategy,
        scalp_strategy=scalp_strategy,
        position_strategy=position_strategy,
        _closeables=closeables,
    )
