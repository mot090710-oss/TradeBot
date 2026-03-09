"""HTTP exporter for runtime health and metrics snapshots."""

from __future__ import annotations

import logging
from typing import Any

from aiohttp import web

from core.metrics import MetricsCollector


class MetricsHttpServer:
    """Expose bot metrics and health status over HTTP."""

    def __init__(
        self,
        metrics: MetricsCollector,
        *,
        host: str,
        port: int,
        logger: logging.Logger,
    ) -> None:
        self._metrics = metrics
        self._host = host
        self._port = port
        self._logger = logger
        self._runner: web.AppRunner | None = None
        self._site: web.TCPSite | None = None

    async def start(self) -> None:
        if self._runner is not None:
            return

        app = web.Application()
        app.router.add_get("/healthz", self._healthz)
        app.router.add_get("/metrics", self._metrics_snapshot)

        self._runner = web.AppRunner(app)
        await self._runner.setup()
        self._site = web.TCPSite(self._runner, host=self._host, port=self._port)
        await self._site.start()
        self._logger.info(
            "Metrics HTTP server started host=%s port=%s",
            self._host,
            self._port,
        )

    async def close(self) -> None:
        if self._runner is None:
            return
        await self._runner.cleanup()
        self._runner = None
        self._site = None
        self._logger.info("Metrics HTTP server stopped")

    async def _healthz(self, request: web.Request) -> web.Response:
        del request
        return web.json_response({"status": "ok"})

    async def _metrics_snapshot(self, request: web.Request) -> web.Response:
        del request
        snapshot = await self._metrics.snapshot()
        payload: dict[str, Any] = {
            "total_requests": snapshot.total_requests,
            "signal_generations": snapshot.signal_generations,
            "exchange_requests": snapshot.exchange_requests,
            "errors": snapshot.errors,
            "avg_signal_latency_ms": snapshot.avg_signal_latency_ms,
            "error_rate": snapshot.error_rate,
        }
        return web.json_response(payload)

