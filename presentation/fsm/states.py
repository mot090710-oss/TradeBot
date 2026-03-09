"""FSM states for conversational UX."""

from __future__ import annotations

from aiogram.fsm.state import State, StatesGroup


class SignalFlow(StatesGroup):
    """Finite state machine for swing/scalp signal flow."""

    SELECT_MODE = State()
    SELECT_INSTRUMENT = State()
    SELECT_ASSET = State()
    ENTER_TICKER = State()
    CONFIG_SIGNAL = State()
    ENTER_POSITION = State()
    SELECT_TIMEFRAME = State()
    CONFIRM = State()
    SEARCH_ASSET = State()
    RESTART = State()
