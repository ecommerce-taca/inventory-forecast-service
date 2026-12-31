import json
from dataclasses import dataclass
from datetime import datetime, timezone

class InvalidEvent(ValueError):
    pass

@dataclass(frozen=True)
class Event:
    id: str
    type: str
    occurred_at: datetime
    payload: dict

def parse_event(value: bytes, headers: list | None = None, key: bytes | None = None) -> Event:
    try:
        body = json.loads(value)
        if not isinstance(body, dict):
            raise ValueError("object required")
        h = {k: v.decode() for k, v in (headers or []) if v is not None}
        event_id = body.get("event_id") or h.get("event_id") or h.get("id")
        event_type = body.get("event_type") or h.get("event_type")
        version = body.get("schema_version", h.get("schema_version", 1))
        if not event_id or not event_type or int(version) != 1:
            raise ValueError("missing identity or unsupported schema version")
        stamp = body.get("occurred_at") or body.get("as_of")
        payload = body.get("payload", body)
        stamp = stamp or payload.get("as_of")
        if not stamp:
            raise ValueError("missing occurred_at")
        dt = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
        if dt.tzinfo is None or not isinstance(payload, dict):
            raise ValueError("invalid timestamp or payload")
        return Event(str(event_id), str(event_type), dt.astimezone(timezone.utc).replace(tzinfo=None), payload)
    except (ValueError, TypeError, KeyError, AttributeError, UnicodeError) as exc:
        raise InvalidEvent(str(exc)) from exc

def nonnegative(value, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise InvalidEvent(f"invalid {field}")
    return value

def required(value, field: str) -> str:
    if not isinstance(value, str) or not value or len(value) > 64:
        raise InvalidEvent(f"invalid {field}")
    return value

