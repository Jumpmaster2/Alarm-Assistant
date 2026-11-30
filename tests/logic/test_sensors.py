"""Vacuum outage filtering without Home Assistant."""

import pytest
from logic.sensors import effective_vacuum, motion_suppressed


@pytest.mark.parametrize(
    ("state", "age", "outage", "last", "last_age", "hold", "expected", "suppressed"),
    [
        ("unavailable", 6, 6, "cleaning", 100, 60, ("cleaning", 100), True),
        ("unknown", 2, 6, "returning", 100, 60, ("returning", 100), True),
        (None, None, 6, "cleaning", 100, 60, ("cleaning", 100), True),
        ("unavailable", 60, 60, "cleaning", 160, 60, ("unavailable", 60), False),
        ("unavailable", 61, 61, "cleaning", 161, 60, ("unavailable", 61), False),
        ("unavailable", 6, 6, "docked", 126, 60, ("docked", 126), False),
        ("docked", 0, None, "docked", 126, 60, ("docked", 126), False),
        ("docked", 0, None, "docked", 200, 60, ("docked", 200), False),
        ("docked", 0, None, "cleaning", 126, 60, ("docked", 0), True),
        ("unavailable", 6, 6, "cleaning", 100, 0, ("unavailable", 6), False),
        ("docked", 0, None, "docked", 126, 0, ("docked", 0), True),
        ("unavailable", 6, 6, None, None, 60, ("unavailable", 6), False),
        (None, None, 6, None, None, 60, (None, None), False),
    ],
)
def test_effective_vacuum(state, age, outage, last, last_age, hold, expected, suppressed):
    effective, effective_age = effective_vacuum(state, age, outage, last, last_age, hold)
    assert (effective, effective_age) == expected
    assert motion_suppressed(effective, effective_age, "off", 120) is suppressed
