"""Time since the last keyboard or mouse input. Input content is never read."""

import win32api


def idle_seconds_from_ticks(now_tick: int, last_input_tick: int) -> float:
    """Seconds between two 32-bit millisecond ticks.

    The counter wraps to zero about every 49.7 days. The mask keeps the difference
    correct across one wrap.
    """
    return ((now_tick - last_input_tick) & 0xFFFFFFFF) / 1000


def get_idle_seconds() -> float:
    # Read the last input first. In the other order, input arriving between the two calls
    # would make the difference negative and the mask would turn it into 49.7 days.
    last_input_tick = win32api.GetLastInputInfo()
    return idle_seconds_from_ticks(win32api.GetTickCount(), last_input_tick)
