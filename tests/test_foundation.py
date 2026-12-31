from datetime import timezone
from app.clock import ClockProvider
from app.config import Settings

def test_clock_is_utc_and_simulator_is_guarded():
    clock = ClockProvider(Settings())
    assert clock.now().tzinfo == timezone.utc
    try:
        clock.advance(1)
        assert False
    except RuntimeError:
        pass

def test_simulated_clock():
    clock = ClockProvider(Settings(enable_dev_simulator=True, environment="test",
                                   simulated_clock_iso="2026-01-01T00:00:00Z"))
    assert clock.advance(2).day == 3
    assert not Settings(enable_dev_simulator=True, environment="production").simulator_enabled()

