"""Application configuration loaded from environment variables via Pydantic."""

from __future__ import annotations

from decimal import Decimal, getcontext

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


# Keep decimal precision high enough for price/risk calculations.
getcontext().prec = 28


class Settings(BaseSettings):
    """Runtime settings for the bot, auto-loaded from .env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    bot_token: str
    cache_ttl_seconds: int = 45
    api_timeout_seconds: float = 6.0
    exchange_concurrency: int = Field(default=5, alias="EXCHANGE_CONCURRENCY")
    user_rate_limit_per_min: int = 10
    cooldown_seconds: int = 600
    risk_min_sl_pct: Decimal = Decimal("0.5")
    risk_min_rr: Decimal = Decimal("2")
    risk_min_atr_pct: Decimal = Decimal("0.1")
    ff_adx_filter: bool = True
    ff_volume_filter: bool = True
    ff_neural_confirmation: bool = True
    neural_confidence_threshold: float = 0.62
    neural_max_score_bonus: int = 12
    log_level: str = "INFO"
    log_file: str = "logs/bot.log"
    db_path: str = "trade_oracle.db"
    max_input_len: int = 20
    metrics_http_enabled: bool = False
    metrics_http_host: str = "0.0.0.0"
    metrics_http_port: int = 8080
    # Scalp strategy parameters
    scalp_rsi_overbought: int = 70
    scalp_rsi_oversold: int = 30
    scalp_bb_length: int = 20
    scalp_bb_std: float = 2.0
    scalp_macd_fast: int = 12
    scalp_macd_slow: int = 26
    scalp_macd_signal: int = 9
    # Scalp direction scoring weights
    scalp_weight_signal_base: int = 1
    scalp_weight_divergence: int = 2
    scalp_weight_sr: int = 1
    scalp_atr_sl_mult: float = 1.0
    scalp_atr_tp_mult: float = 2.0
    # Swing strategy parameters
    swing_atr_sl_mult: float = 1.5
    swing_atr_tp_mult: float = 3.0
    swing_adx_flat_threshold: int = 20
    # Futures (position) strategy parameters
    futures_atr_sl_mult: float = 2.0
    futures_atr_tp_mult: float = 4.0
    futures_adx_flat_threshold: int = 20
    # Scoring weights (total = 100)
    scoring_bollinger_w: int = 15
    scoring_rsi_w: int = 15
    scoring_macd_w: int = 15
    scoring_volume_w: int = 8
    scoring_trend_w: int = 12
    scoring_divergence_w: int = 15
    scoring_sr_w: int = 8
    scoring_chop_w: int = 5
    scoring_btc_w: int = 7
    scoring_regime_penalty: int = 15
    # Monitoring channel (Telegram channel ID for error logs, 0 = disabled)
    monitoring_channel_id: int = 0
    # Sentiment analysis
    sentiment_enabled: bool = True
    sentiment_http_timeout: float = 5.0
    # MetaTrader 5 (Forex / OTC data provider)
    mt5_enabled: bool = True
    mt5_path: str = ""
    mt5_login: int = 0
    mt5_password: str = ""
    mt5_server: str = ""

    @field_validator("log_level")
    @classmethod
    def _uppercase_log_level(cls, v: str) -> str:
        return v.upper()


def load_settings() -> Settings:
    """Load and validate application settings."""
    return Settings()  # type: ignore[call-arg]
