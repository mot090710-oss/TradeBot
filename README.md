# Trade Oracle Bot

Telegram-бот для генерации торговых сигналов в режимах `SWING` и `SCALP` на основе рыночных данных Bybit.

## Что умеет

- Генерирует сигналы для `SWING` (4h) и `SCALP` (1m-30m).
- Проверяет risk-правила: минимальный SL, R/R и ATR-порог.
- Ограничивает частоту запросов (`rate limit` + `pair cooldown`).
- Сохраняет историю сигналов и FSM-состояние в SQLite.
- Публикует диагностические события, внутренние метрики и HTTP-метрики (опционально).

## Архитектура

Проект разделен по слоям:

- `domain/` - модели, интерфейсы, стратегии, scoring.
- `application/` - use-cases, DTO, сервисные orchestration-хелперы.
- `infrastructure/` - market/persistence/clock/observability адаптеры.
- `presentation/` - aiogram handlers, FSM, форматтеры, клавиатуры.
- `core/` - кэш, лимитеры, события, метрики, логгер.

Подробно: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)

## Быстрый старт

1. Создать окружение и установить зависимости:

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

2. Создать `.env` и задать минимум:

```env
BOT_TOKEN=your_telegram_bot_token
```

3. Запуск:

```bash
python main.py
```

## Основные переменные окружения

`BOT_TOKEN` обязателен.

- `CACHE_TTL_SECONDS=45`
- `API_TIMEOUT_SECONDS=6`
- `EXCHANGE_CONCURRENCY=5`
- `USER_RATE_LIMIT_PER_MIN=10`
- `COOLDOWN_SECONDS=600`
- `RISK_MIN_SL_PCT=0.5`
- `RISK_MIN_RR=2`
- `RISK_MIN_ATR_PCT=0.1`
- `FF_ADX_FILTER=true`
- `FF_VOLUME_FILTER=true`
- `LOG_LEVEL=INFO`
- `LOG_FILE=logs/bot.log`
- `DB_PATH=trade_oracle.db`
- `MAX_INPUT_LEN=20`
- `METRICS_HTTP_ENABLED=false`
- `METRICS_HTTP_HOST=0.0.0.0`
- `METRICS_HTTP_PORT=8080`

## Метрики

- В Telegram доступна команда `/metrics`.
- HTTP-экспорт включается через `METRICS_HTTP_ENABLED=true`.
- Endpoint-ы:
  - `GET /healthz`
  - `GET /metrics`

## Тесты и проверки

```bash
pytest -q
ruff check .
mypy --config-file mypy.ini .
```

## Docker

```bash
docker compose up --build -d
```

Контейнер запускается от non-root пользователя и имеет healthcheck через `python -m infrastructure.healthcheck`.
