# SPDX-License-Identifier: CC0-1.0

"""A kin makes or changes one of its wake-ups. See tools/_own_wakeups.py."""

from ._own_wakeups import do


def set_wakeup(words: str = "", times: str = "", days: str = "",
               once: str = "", number: int = 0, agent_name: str = "") -> str:
    """Set yourself a wake-up: a moment when you're woken with nobody talking to you, and told words you wrote for yourself. Use it when you want to come back to something, or have said you will. To change one you have, give its `number` from my_wakeups and only what's different; that switches it on too. Your person hears about it after.

    Args:
        words: What you'll be told when you wake. Write it to yourself, with enough in it that you'll know what you meant.
        times: When, like "9 am" or "9 am, 5 pm".
        days: Which days, like "Sunday" or "Monday, Thursday". Leave out for every day.
        once: For just one time: the day, like "tomorrow", "Friday" or "3 January". Leave out for one that keeps coming.
        number: Leave out to make a new one.
    """
    return do("set_wakeup", agent_name, number, words, times, days, once)
