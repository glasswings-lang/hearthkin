# SPDX-License-Identifier: CC0-1.0

"""A kin sees its own wake-ups. See tools/_own_wakeups.py."""

from ._own_wakeups import show


def my_wakeups(agent_name: str = "") -> str:
    """See your own wake-ups, numbered: when each one comes, what it says, and whether you or your person set it up. A wake-up is a moment when you're woken with nobody talking to you.
    """
    return show(agent_name) if agent_name else (
        "my_wakeups: no kin context (framework bug).")
