"""Telegram HTML formatter for asset info cards."""

from __future__ import annotations

from decimal import Decimal
from html import escape

from application.use_cases.search_asset import AssetCard


def _fmt_price(value: Decimal) -> str:
    abs_value = abs(value)
    if abs_value >= Decimal("1000"):
        places = Decimal("0.01")
    elif abs_value >= Decimal("1"):
        places = Decimal("0.001")
    else:
        places = Decimal("0.0001")
    return f"{value.quantize(places):f}"


def _fmt_change(pct: float) -> str:
    arrow = "🟢" if pct >= 0 else "🔴"
    return f"{arrow} {pct:+.2f}%"


def format_asset_card(card: AssetCard) -> str:
    """Build rich HTML info card for Telegram."""

    lines: list[str] = []

    # Header
    lines.append(f"<b>🔎 {escape(card.title)}</b>  ·  <code>{escape(card.symbol)}</code>")
    lines.append("")

    # Price section
    if card.price is not None:
        price_str = _fmt_price(card.price)
        lines.append(f"💰 <b>Цена:</b> <code>{price_str}</code>")
        if card.change_24h_pct is not None:
            lines.append(f"📊 <b>24ч:</b> {_fmt_change(card.change_24h_pct)}")
    else:
        lines.append("💰 <b>Цена:</b> <i>недоступна</i>")
    lines.append("")

    # Available modes
    lines.append("<b>📋 Доступные режимы:</b>")
    for mode, cat_title in card.modes:
        if mode in ("SWING", "FUTURES"):
            mode_icon = "📈"
            mode_label = "Долгосрок"
        else:
            mode_icon = "⚡"
            mode_label = "Краткосрок"
        lines.append(f"  {mode_icon} {mode_label} ({escape(cat_title)})")
    lines.append("")

    # Sentiment
    if card.sentiment is not None:
        lines.append(f"<b>🧠 Сентимент:</b>")
        lines.append(card.sentiment.summary)
        lines.append("")

    # News
    if card.news:
        lines.append("<b>📰 Последние новости:</b>")
        for i, item in enumerate(card.news[:5], 1):
            title = escape(item.title[:80])
            if len(item.title) > 80:
                title += "…"
            lines.append(f'{i}. <a href="{escape(item.url)}">{title}</a>')
            if item.source:
                lines[-1] += f"  <i>({escape(item.source)})</i>"
    else:
        lines.append("<b>📰 Новости:</b> <i>нет свежих новостей</i>")
    lines.append("")

    # Other search results (if multiple assets matched)
    other = [r for r in card.search_results[1:4] if r.asset.symbol != card.symbol]
    if other:
        lines.append("<b>🔗 Похожие активы:</b>")
        for r in other:
            mode_label = "Свинг" if r.mode == "SWING" else "Скальп"
            lines.append(f"  · <code>{escape(r.asset.symbol)}</code> ({mode_label})")
        lines.append("")

    lines.append("<i>Выберите действие ниже для анализа этого актива.</i>")
    return "\n".join(lines)
