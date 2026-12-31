from datetime import datetime, timezone, timedelta
from app.config import Settings

class ClockProvider:
    def __init__(self, settings: Settings):
        self.settings = settings
        self._offset = timedelta()
    def now(self) -> datetime:
        if self.settings.simulator_enabled() and self.settings.simulated_clock_iso:
            value = datetime.fromisoformat(self.settings.simulated_clock_iso.replace("Z", "+00:00"))
            if value.tzinfo is None:
                raise ValueError("Simulated clock must have a timezone")
            return value.astimezone(timezone.utc) + self._offset
        return datetime.now(timezone.utc)
    def advance(self, days: int) -> datetime:
        if not self.settings.simulator_enabled():
            raise RuntimeError("Simulator disabled")
        if not self.settings.simulated_clock_iso:
            self.settings.simulated_clock_iso = self.now().isoformat()
        self._offset += timedelta(days=days)
        return self.now()

