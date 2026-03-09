"""Chart generator for trading signals using mplfinance."""

from __future__ import annotations

import io
from decimal import Decimal

import mplfinance as mpf
import pandas as pd
import pandas_ta as ta


def _to_float(value: Decimal | float | int | str) -> float:
    return float(value)


def generate_signal_chart(
    df: pd.DataFrame,
    *,
    pair: str,
    direction: str,
    entry: Decimal,
    stop_loss: Decimal,
    take_profit: Decimal,
    timeframe: str = "",
    last_n: int = 60,
    show_rsi: bool = True,
    show_ema: bool = True,
) -> bytes:
    """Generate a candlestick PNG chart with BB/EMA overlay, RSI subplot, and Entry/SL/TP lines.

    Args:
        df: OHLCV DataFrame with columns [timestamp, open, high, low, close, volume].
        pair: Trading pair name for title.
        direction: "LONG" or "SHORT".
        entry: Entry price.
        stop_loss: Stop-loss price.
        take_profit: Take-profit price.
        timeframe: Timeframe label for subtitle.
        last_n: Number of recent candles to show.
        show_rsi: Whether to add RSI subplot.
        show_ema: Whether to add EMA overlay.

    Returns:
        PNG image as bytes.
    """
    work = df.tail(last_n).copy()
    work.index = pd.DatetimeIndex(
        pd.to_datetime(work["timestamp"], unit="ms"), name="Date"
    )
    work = work[["open", "high", "low", "close", "volume"]].astype(float)

    entry_f = _to_float(entry)
    sl_f = _to_float(stop_loss)
    tp_f = _to_float(take_profit)

    hlines = dict(
        hlines=[entry_f, sl_f, tp_f],
        colors=["#2196F3", "#F44336", "#4CAF50"],
        linestyle=["-", "--", "--"],
        linewidths=[1.5, 1.2, 1.2],
    )

    bb_upper = work["close"].rolling(20).mean() + 2 * work["close"].rolling(20).std()
    bb_lower = work["close"].rolling(20).mean() - 2 * work["close"].rolling(20).std()
    bb_mid = work["close"].rolling(20).mean()

    add_plots = [
        mpf.make_addplot(bb_upper, color="#7E57C2", linestyle="--", width=0.8),
        mpf.make_addplot(bb_lower, color="#7E57C2", linestyle="--", width=0.8),
        mpf.make_addplot(bb_mid, color="#9E9E9E", linestyle="-", width=0.6),
    ]

    # EMA overlay (21 and 50 periods)
    if show_ema and len(work) >= 50:
        ema21 = work["close"].ewm(span=21, adjust=False).mean()
        ema50 = work["close"].ewm(span=50, adjust=False).mean()
        add_plots.append(mpf.make_addplot(ema21, color="#FFD54F", linestyle="-", width=0.7))
        add_plots.append(mpf.make_addplot(ema50, color="#FF8A65", linestyle="-", width=0.7))

    # RSI subplot
    panel_count = 2  # 0 = candles, 1 = volume
    if show_rsi and len(work) >= 14:
        rsi = ta.rsi(work["close"], length=14)
        if rsi is not None and not rsi.isna().all():
            panel_count += 1
            add_plots.append(
                mpf.make_addplot(rsi, panel=2, color="#42A5F5", width=0.9, ylabel="RSI")
            )
            # RSI overbought/oversold reference via horizontals drawn in post-processing
            rsi_70 = pd.Series([70.0] * len(work), index=work.index)
            rsi_30 = pd.Series([30.0] * len(work), index=work.index)
            add_plots.append(mpf.make_addplot(rsi_70, panel=2, color="#EF5350", linestyle="--", width=0.5))
            add_plots.append(mpf.make_addplot(rsi_30, panel=2, color="#26A69A", linestyle="--", width=0.5))

    dir_icon = "▲ LONG" if direction == "LONG" else "▼ SHORT"
    title = f"{pair} · {dir_icon}"
    if timeframe:
        title += f" · {timeframe}"

    mc = mpf.make_marketcolors(
        up="#26A69A",
        down="#EF5350",
        edge="inherit",
        wick="inherit",
        volume={"up": "#26A69A", "down": "#EF5350"},
    )
    style = mpf.make_mpf_style(
        base_mpf_style="nightclouds",
        marketcolors=mc,
        gridstyle=":",
        gridcolor="#333333",
        facecolor="#1A1A2E",
        figcolor="#1A1A2E",
        rc={
            "font.size": 9,
            "axes.labelcolor": "#CCCCCC",
            "xtick.color": "#AAAAAA",
            "ytick.color": "#AAAAAA",
        },
    )

    buf = io.BytesIO()
    fig, axes = mpf.plot(
        work,
        type="candle",
        style=style,
        title=title,
        volume=True,
        hlines=hlines,
        addplot=add_plots,
        figscale=1.2,
        figratio=(16, 9),
        tight_layout=True,
        savefig=dict(fname=buf, dpi=150, bbox_inches="tight", facecolor="#1A1A2E"),
        returnfig=True,
    )

    # Add price annotations for Entry/SL/TP on the right edge of the main axis
    ax_main = axes[0]
    y_min, y_max = ax_main.get_ylim()
    x_pos = len(work) - 0.5
    for label, price, color in [
        ("Entry", entry_f, "#2196F3"),
        ("SL", sl_f, "#F44336"),
        ("TP", tp_f, "#4CAF50"),
    ]:
        if y_min <= price <= y_max:
            ax_main.annotate(
                f" {label}: {price:.4g}",
                xy=(x_pos, price),
                fontsize=7,
                color=color,
                va="center",
                weight="bold",
            )

    buf.seek(0)
    fig.savefig(buf, dpi=150, bbox_inches="tight", facecolor="#1A1A2E")
    buf.seek(0)
    import matplotlib.pyplot as plt
    plt.close(fig)
    return buf.read()
