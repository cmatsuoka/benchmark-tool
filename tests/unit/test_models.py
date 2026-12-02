from datetime import datetime

from benchmark.models import Clock, Confidence, Interval


def test_interval_duration_is_rounded_to_milliseconds() -> None:
    interval = Interval(
        id="test",
        name="test",
        category="test",
        clock=Clock.OUTER,
        start=datetime(2026, 12, 2, 10, 0, 0),
        end=datetime(2026, 12, 2, 10, 0, 1, 234600),
        start_confidence=Confidence.EXPLICIT,
        end_confidence=Confidence.EXPLICIT,
        lines=(1,),
    )

    assert interval.duration_seconds == 1.235


def test_open_interval_has_no_duration() -> None:
    interval = Interval(
        id="test",
        name="test",
        category="test",
        clock=Clock.OUTER,
        start=datetime(2026, 12, 2, 10, 0, 0),
        end=None,
        start_confidence=Confidence.EXPLICIT,
        end_confidence=Confidence.UNKNOWN,
        lines=(1,),
    )

    assert interval.duration_seconds is None
