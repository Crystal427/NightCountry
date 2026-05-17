from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta


@dataclass
class SimClock:
    current: datetime
    tick_minutes: int = 15

    @classmethod
    def from_iso(cls, value: str, tick_minutes: int = 15) -> "SimClock":
        return cls(datetime.fromisoformat(value), tick_minutes=tick_minutes)

    def advance(self, minutes: int | None = None) -> datetime:
        self.current += timedelta(minutes=minutes or self.tick_minutes)
        return self.current

    def iso(self) -> str:
        return self.current.isoformat()

    @property
    def hour(self) -> int:
        return self.current.hour

    @property
    def day_key(self) -> str:
        return self.current.date().isoformat()
