import json
import pytest
from app.workers.events import parse_event, InvalidEvent, nonnegative
from app.engine.spike_detector import is_spike

def test_envelope_and_headers():
    event = parse_event(json.dumps({"event_id":"e1","event_type":"order.created",
      "schema_version":1,"occurred_at":"2026-01-01T01:00:00Z","payload":{"order_id":"o"}}).encode())
    assert event.payload["order_id"] == "o"
    assert event.occurred_at.hour == 1

def test_invalid_events():
    with pytest.raises(InvalidEvent):
        parse_event(b'{"event_id":"x","event_type":"t","schema_version":2}')
    with pytest.raises(InvalidEvent):
        nonnegative(-1, "qty")

def test_spike():
    assert is_spike(30, [4, 5, 6, 7])
    assert not is_spike(30, [5])
    assert not is_spike(10, [4, 5, 6, 1000])

