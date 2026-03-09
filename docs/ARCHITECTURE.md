# Architecture

## Layers

- `presentation`:
  - Telegram handlers (`aiogram` routers).
  - FSM states and user interaction flow.
  - Formatters and keyboards.
- `application`:
  - Use-case orchestration (`generate_swing_signal`, `generate_scalp_signal`).
  - Cross-use-case helpers (`signal_generation_common`).
  - Event listener registration (`application.services.event_listeners`).
- `domain`:
  - `Signal` model and contracts (`Protocol` interfaces).
  - Strategy implementations and scoring logic.
- `infrastructure`:
  - Bybit market provider.
  - SQLite repositories and FSM storage.
  - Clock adapter.
  - HTTP observability adapter.
- `core`:
  - Technical primitives: cache, concurrency gate, event bus, metrics, rate limiter.

## Signal Lifecycle

1. Handler получает пользовательский запрос (asset/timeframe).
2. Use-case:
   - Нормализует тикер.
   - Проверяет `rate limit` и `cooldown`.
   - Проверяет наличие символа на бирже.
   - Вызывает стратегию и scoring.
   - Прогоняет risk-валидацию.
3. Use-case публикует `SignalGeneratedEvent`.
4. Event listeners:
   - Пишут сигнал в репозиторий.
   - Публикуют `SignalStoredEvent`.
   - Инкрементируют метрики.
5. Handler форматирует сигнал и отправляет пользователю.

## Observability

- In-memory counters в `MetricsCollector`.
- Telegram команда `/metrics` для runtime-снимка.
- Опциональный HTTP exporter:
  - `/healthz`
  - `/metrics`

## Runtime Composition

`main.py` отвечает за:

- инициализацию зависимостей;
- wiring use-cases/routers/listeners;
- запуск polling loop;
- корректный shutdown ресурсов и логирование финального snapshot.

