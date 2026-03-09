"""Inline keyboards for timeframe and post-signal actions."""

from __future__ import annotations

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from presentation.catalog.instruments import categories_for_mode, get_category


def instrument_categories_keyboard(mode: str) -> InlineKeyboardMarkup:
    """Instrument class selector for swing/scalp."""

    rows: list[list[InlineKeyboardButton]] = []
    categories = categories_for_mode(mode)
    for idx in range(0, len(categories), 2):
        row_categories = categories[idx : idx + 2]
        row = [
            InlineKeyboardButton(
                text=category.title,
                callback_data=f"cat:{mode}:{category.code}",
            )
            for category in row_categories
        ]
        rows.append(row)
    rows.append([InlineKeyboardButton(text="⬅️ Меню", callback_data="act:menu")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def instrument_assets_keyboard(
    mode: str,
    category_code: str,
    page: int = 0,
    page_size: int = 6,
    back_callback: str | None = None,
    back_text: str | None = None,
) -> InlineKeyboardMarkup:
    """Paginated asset selector for a chosen instrument class."""

    resolved_back_callback = back_callback or f"backcat:{mode}"
    resolved_back_text = back_text or "⬅️ К инструментам"
    category = get_category(mode, category_code)
    if category is None:
        return InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    InlineKeyboardButton(
                        text=resolved_back_text,
                        callback_data=resolved_back_callback,
                    )
                ]
            ]
        )

    assets = list(category.assets)
    total_pages = max(1, (len(assets) + page_size - 1) // page_size)
    safe_page = min(max(page, 0), total_pages - 1)
    start = safe_page * page_size
    stop = start + page_size
    visible_assets = assets[start:stop]

    rows: list[list[InlineKeyboardButton]] = []
    for offset, asset in enumerate(visible_assets):
        absolute_index = start + offset
        rows.append(
            [
                InlineKeyboardButton(
                    text=asset.title,
                    callback_data=f"asset:{mode}:{category_code}:{absolute_index}",
                )
            ]
        )

    if total_pages > 1:
        nav_row: list[InlineKeyboardButton] = []
        if safe_page > 0:
            nav_row.append(
                InlineKeyboardButton(
                    text="⬅️ Назад",
                    callback_data=f"assetpg:{mode}:{category_code}:{safe_page - 1}",
                )
            )
        nav_row.append(
            InlineKeyboardButton(
                text=f"{safe_page + 1}/{total_pages}",
                callback_data=f"assetpg:{mode}:{category_code}:{safe_page}",
            )
        )
        if safe_page < total_pages - 1:
            nav_row.append(
                InlineKeyboardButton(
                    text="Вперёд ➡️",
                    callback_data=f"assetpg:{mode}:{category_code}:{safe_page + 1}",
                )
            )
        rows.append(nav_row)

    rows.append(
        [
            InlineKeyboardButton(
                text=resolved_back_text,
                callback_data=resolved_back_callback,
            )
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def timeframe_keyboard(*, market: str = "otc") -> InlineKeyboardMarkup:
    """Scalp expiration selector. OTC includes seconds-based expirations."""

    rows: list[list[InlineKeyboardButton]] = []
    if market == "otc":
        rows.append([
            InlineKeyboardButton(text="⏱ 5s", callback_data="tf:5s"),
            InlineKeyboardButton(text="⏱ 15s", callback_data="tf:15s"),
            InlineKeyboardButton(text="⏱ 30s", callback_data="tf:30s"),
        ])
    rows.extend([
        [
            InlineKeyboardButton(text="⏱ 1m", callback_data="tf:1m"),
            InlineKeyboardButton(text="⏱ 2m", callback_data="tf:2m"),
        ],
        [
            InlineKeyboardButton(text="⏱ 3m", callback_data="tf:3m"),
            InlineKeyboardButton(text="⏱ 4m", callback_data="tf:4m"),
        ],
        [
            InlineKeyboardButton(text="⏱ 5m", callback_data="tf:5m"),
            InlineKeyboardButton(text="⏱ 15m", callback_data="tf:15m"),
        ],
        [
            InlineKeyboardButton(text="⏱ 30m", callback_data="tf:30m"),
        ],
        [
            InlineKeyboardButton(text="⬅️ К активам", callback_data="backasset:SCALP"),
        ],
    ])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def signal_actions_keyboard() -> InlineKeyboardMarkup:
    """Actions available after signal generation."""

    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="🔄 Обновить", callback_data="act:refresh"),
                InlineKeyboardButton(text="📊 Индикаторы", callback_data="act:indicators"),
            ],
            [
                InlineKeyboardButton(text="📈 График", callback_data="act:chart"),
                InlineKeyboardButton(text="🎯 Взять в сделку", callback_data="act:take_trade"),
            ],
            [
                InlineKeyboardButton(text="📌 Сохранить", callback_data="act:save"),
                InlineKeyboardButton(text="⬅️ Меню", callback_data="act:menu"),
            ],
        ]
    )


def scalp_signal_actions_keyboard() -> InlineKeyboardMarkup:
    """Actions available after scalp/binary-options signal."""

    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="🔄 Обновить сигнал", callback_data="act:refresh"),
                InlineKeyboardButton(text="� График", callback_data="act:chart"),
            ],
            [
                InlineKeyboardButton(text="📊 Подробнее", callback_data="act:indicators"),
                InlineKeyboardButton(text="💱 Другая пара", callback_data="backasset:SCALP"),
            ],
            [
                InlineKeyboardButton(text="⬅️ Меню", callback_data="act:menu"),
            ],
        ]
    )


def signal_config_keyboard(rr_target: int = 2, has_position: bool = False) -> InlineKeyboardMarkup:
    """Signal parameter selector before generation."""

    rr_options = (2, 3, 4)
    rr_row: list[InlineKeyboardButton] = []
    for rr in rr_options:
        prefix = "✅ " if rr == rr_target else ""
        rr_row.append(
            InlineKeyboardButton(text=f"{prefix}1:{rr}", callback_data=f"cfg:rr:{rr}")
        )

    position_label = "✍️ Размер позиции" if not has_position else "✅ Размер позиции"
    return InlineKeyboardMarkup(
        inline_keyboard=[
            rr_row,
            [
                InlineKeyboardButton(text=position_label, callback_data="cfg:pos"),
                InlineKeyboardButton(text="🚀 Получить сигнал", callback_data="cfg:run"),
            ],
            [InlineKeyboardButton(text="⬅️ Меню", callback_data="act:menu")],
        ]
    )
