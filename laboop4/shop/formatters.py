"""Адаптеры форматов журнала: текст, JSON и CSV."""
from __future__ import annotations

import json
from abc import ABC, abstractmethod

from .log_event import LogEvent


class ILogFormatter(ABC):
    @abstractmethod
    def format(self, event: LogEvent) -> str:
        """Преобразует событие журнала в строку выбранного формата."""


def _require_event(event: LogEvent) -> LogEvent:
    if not isinstance(event, LogEvent):
        raise TypeError("Форматтер ожидает LogEvent")
    return event


class TextFormatter(ILogFormatter):
    def format(self, event: LogEvent) -> str:
        event = _require_event(event)
        timestamp = event.timestamp.replace("T", " ", 1)
        return f"[{timestamp}] [{event.level}] [{event.source}] {event.message}"


class JsonFormatter(ILogFormatter):
    def format(self, event: LogEvent) -> str:
        event = _require_event(event)
        return json.dumps(
            {
                "timestamp": event.timestamp,
                "level": event.level,
                "source": event.source,
                "message": event.message,
            },
            ensure_ascii=False,
        )


class CsvFormatter(ILogFormatter):
    def format(self, event: LogEvent) -> str:
        event = _require_event(event)
        fields = (
            self._sanitize(event.timestamp.replace("T", " ", 1)),
            self._sanitize(event.level),
            self._sanitize(event.source),
            self._sanitize(event.message),
        )
        return ";".join(fields)

    @staticmethod
    def _sanitize(value: str) -> str:
        return (
            value.replace("\r\n", " ")
            .replace("\r", " ")
            .replace("\n", " ")
            .replace(";", " ")
        )


_FORMATTERS: dict[str, type[ILogFormatter]] = {
    "text": TextFormatter,
    "plain": TextFormatter,
    "json": JsonFormatter,
    "csv": CsvFormatter,
}


def create_formatter(formatter_type: str) -> ILogFormatter:
    if not isinstance(formatter_type, str) or not formatter_type.strip():
        raise ValueError("Тип форматтера должен быть непустой строкой")
    key = formatter_type.strip().lower()
    formatter_class = _FORMATTERS.get(key)
    if formatter_class is None:
        raise ValueError(
            f"Неизвестный формат {formatter_type!r}: допустимы text, json, csv"
        )
    return formatter_class()


class FormatterFactory:
    @staticmethod
    def create_formatter(formatter_type: str) -> ILogFormatter:
        return create_formatter(formatter_type)
