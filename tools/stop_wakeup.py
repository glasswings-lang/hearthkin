# SPDX-License-Identifier: CC0-1.0

"""A kin stops one of its wake-ups. See tools/_own_wakeups.py."""

from ._own_wakeups import do


def stop_wakeup(number: int, agent_name: str = "") -> str:
    """Stop one of your wake-ups, by its number from my_wakeups. One you made is taken out; one your person set up is switched off, and they can see that. Your person hears about it after.
    """
    return do("stop_wakeup", agent_name, number)
