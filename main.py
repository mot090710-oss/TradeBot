"""Application bootstrap with dependency injection and graceful shutdown."""

from __future__ import annotations

import asyncio
import functools
import signal
import socket
import sys

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.aiohttp import AiohttpSession, TCPConnector
from aiogram.enums import ParseMode

from aiohttp.resolver import ThreadedResolver
from application.services.event_listeners import register_signal_event_listeners
from application.services.trade_monitor import TradeMonitor
from application.use_cases.generate_scalp_signal import GenerateScalpSignalUseCase
from application.use_cases.generate_futures_signal import GenerateFuturesSignalUseCase
from application.use_cases.generate_swing_signal import GenerateSwingSignalUseCase
from application.use_cases.search_asset import SearchAssetUseCase
from config import Settings, load_settings
from core.logger import setup_logger
from infrastructure.container import Container, build as build_container
from infrastructure.observability.metrics_http_server import MetricsHttpServer
from infrastructure.observability.telegram_channel_handler import TelegramChannelHandler
from infrastructure.persistence.sqlite_fsm_storage import SQLiteFSMStorage
from presentation.handlers.scalp import router as scalp_router
from presentation.handlers.search import router as search_router
from presentation.handlers.start import router as start_router
from presentation.handlers.swing import router as swing_router
from presentation.middleware.error_handler import ErrorHandlerMiddleware


def _install_signal_handlers(stop_event: asyncio.Event) -> None:
    """Register OS signal handlers for graceful shutdown."""
    loop = asyncio.get_running_loop()
    if sys.platform != "win32":
        for sig in (signal.SIGINT, signal.SIGTERM):
            loop.add_signal_handler(sig, stop_event.set)
    # On Windows SIGINT is handled via KeyboardInterrupt by asyncio.run().


async def run_bot(settings: Settings) -> None:
    """Build all dependencies and run polling loop."""

    logger = setup_logger("trade_oracle_bot", log_file=settings.log_file, level=settings.log_level)
    logger.info("Starting Trade-Oracle Bot")

    stop_event = asyncio.Event()
    _install_signal_handlers(stop_event)

    # --- Build dependency container ---
    c: Container = await build_container(settings, logger)

    # --- Bot session and instance ---
    bot_session = AiohttpSession()
    bot_session._connector_type = functools.partial(
        TCPConnector,
        resolver=ThreadedResolver(),
        family=socket.AF_INET,
    )  # type: ignore
    bot = Bot(
        token=settings.bot_token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
        session=bot_session,
    )

    # --- Use cases (depend on many container objects) ---
    swing_use_case = GenerateSwingSignalUseCase(
        market_provider=c.market_provider,
        repository=c.repository,
        strategy=c.swing_strategy,
        scorer=c.scorer,
        clock=c.clock,
        neural_advisor=c.neural_advisor,
        rate_limiter=c.rate_limiter,
        cooldown_manager=c.cooldown_manager,
        settings=settings,
        event_dispatcher=c.event_dispatcher,
        metrics=c.metrics,
        logger=logger,
    )
    scalp_use_case = GenerateScalpSignalUseCase(
        market_provider=c.market_provider,
        repository=c.repository,
        strategy=c.scalp_strategy,
        scorer=c.scorer,
        clock=c.clock,
        neural_advisor=c.neural_advisor,
        rate_limiter=c.rate_limiter,
        cooldown_manager=c.cooldown_manager,
        settings=settings,
        event_dispatcher=c.event_dispatcher,
        metrics=c.metrics,
        logger=logger,
    )

    search_use_case = SearchAssetUseCase(
        market_provider=c.market_provider,
        news_provider=c.news_provider,
        sentiment_analyzer=c.sentiment_analyzer,
        logger=logger,
    )

    futures_use_case = GenerateFuturesSignalUseCase(
        market_provider=c.market_provider,
        repository=c.repository,
        strategy=c.position_strategy,
        scorer=c.scorer,
        clock=c.clock,
        neural_advisor=c.neural_advisor,
        rate_limiter=c.rate_limiter,
        cooldown_manager=c.cooldown_manager,
        settings=settings,
        event_dispatcher=c.event_dispatcher,
        metrics=c.metrics,
        logger=logger,
    )

    await register_signal_event_listeners(c.event_dispatcher, logger, c.metrics, c.repository)

    metrics_server: MetricsHttpServer | None = None
    if settings.metrics_http_enabled:
        metrics_server = MetricsHttpServer(
            metrics=c.metrics,
            host=settings.metrics_http_host,
            port=settings.metrics_http_port,
            logger=logger,
        )
        await metrics_server.start()

    # --- Telegram channel handler for critical log forwarding ---
    channel_handler: TelegramChannelHandler | None = None
    if settings.monitoring_channel_id:
        channel_handler = TelegramChannelHandler(
            bot=bot,
            channel_id=settings.monitoring_channel_id,
        )
        logger.addHandler(channel_handler)
        await channel_handler.start()

    trade_monitor = TradeMonitor(
        repository=c.repository,
        market_provider=c.market_provider,
        bot=bot,
        logger=logger,
        interval_seconds=15,
    )
    await trade_monitor.start()

    storage = SQLiteFSMStorage(db_path=settings.db_path)
    dp = Dispatcher(storage=storage)

    # --- Centralized error handling middleware ---
    dp.update.outer_middleware(ErrorHandlerMiddleware(logger=logger, metrics=c.metrics))

    dp.include_router(start_router)
    dp.include_router(search_router)
    dp.include_router(swing_router)
    dp.include_router(scalp_router)

    await bot.delete_webhook(drop_pending_updates=True)
    try:
        await dp.start_polling(
            bot,
            swing_use_case=swing_use_case,
            scalp_use_case=scalp_use_case,
            futures_use_case=futures_use_case,
            search_use_case=search_use_case,
            repository=c.repository,
            subscription_repo=c.subscription_repo,
            metrics=c.metrics,
            market_provider=c.market_provider,
            sentiment_analyzer=c.sentiment_analyzer,
        )
    finally:
        logger.info("Shutdown initiated")
        if channel_handler is not None:
            await channel_handler.stop()
            logger.removeHandler(channel_handler)
        await trade_monitor.stop()
        await c.close()  # repository, subscription_repo, market_provider
        await storage.close()
        await bot.session.close()
        if metrics_server is not None:
            await metrics_server.close()

        # Cancel non-finished tasks created during runtime.
        current = asyncio.current_task()
        pending = [task for task in asyncio.all_tasks() if task is not current and not task.done()]
        for task in pending:
            task.cancel()
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)

        metrics_snapshot = await c.metrics.snapshot()
        logger.info(
            "Metrics total_requests=%s generated=%s exchange_requests=%s errors=%s avg_latency_ms=%.2f error_rate=%.3f",
            metrics_snapshot.total_requests,
            metrics_snapshot.signal_generations,
            metrics_snapshot.exchange_requests,
            metrics_snapshot.errors,
            metrics_snapshot.avg_signal_latency_ms,
            metrics_snapshot.error_rate,
        )
        logger.info("Shutdown completed")


def main() -> None:
    settings = load_settings()
    asyncio.run(run_bot(settings))


if __name__ == "__main__":
    main()
