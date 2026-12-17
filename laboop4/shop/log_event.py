"""Событие журнала: неизменяемые данные одной записи логирования."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True, init=False)
class LogEvent:
    timestamp: str
    level: str
    source: str
    message: str

    def __init__(
        self,
        *args: str,
        timestamp: str | None = None,
        level: str | None = None,
        source: str | None = None,
        message: str | None = None,
    ) -> None:
        if len(args) == 4:
            if any(value is not None for value in (timestamp, level, source, message)):
                raise TypeError("Нельзя смешивать позиционные и именованные аргументы LogEvent")
            timestamp, level, source, message = args
        elif len(args) == 3:
            if any(value is not None for value in (level, source, message)):
                raise TypeError("Нельзя смешивать позиционные и именованные аргументы LogEvent")
            level, source, message = args
        elif args:
            raise TypeError("LogEvent принимает 3 или 4 позиционных аргумента")

        if timestamp is None:
            timestamp = self.get_current_timestamp()
        values = {
            "timestamp": timestamp,
            "level": level,
            "source": source,
            "message": message,
        }
        for name, value in values.items():
            if not isinstance(value, str):
                raise TypeError(f"{name} должен быть строкой")
        if not timestamp.strip():
            raise ValueError("timestamp не может быть пустым")
        if not level.strip():
            raise ValueError("level не может быть пустым")
        if not source.strip():
            raise ValueError("source не может быть пустым")

        object.__setattr__(self, "timestamp", timestamp)
        object.__setattr__(self, "level", level.upper())
        object.__setattr__(self, "source", source)
        object.__setattr__(self, "message", message)

    @staticmethod
    def get_current_timestamp() -> str:
        return datetime.now().replace(microsecond=0).isoformat()
