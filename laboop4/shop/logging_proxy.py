"""LoggingProxy, записи журнала и безопасные JSON/CSV-форматтеры."""
from __future__ import annotations

import json
from collections.abc import Callable
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any


_inside_logged_call: ContextVar[bool] = ContextVar(
    "inside_logged_call", default=False
)


@dataclass(frozen=True)
class LogRecord:
    source: str
    operation: str
    outcome: str
    message: str = ""

    @property
    def detail(self) -> str:
        return self.message

    def __str__(self) -> str:
        text = f"[{self.source}] {self.operation}: {self.outcome}"
        return f"{text} ({self.message})" if self.message else text


class JsonFormatter:
    """Сериализует запись журнала в JSON с экранированием спецсимволов."""

    def format(self, record: LogRecord) -> str:
        if not isinstance(record, LogRecord):
            raise TypeError("JsonFormatter форматирует только LogRecord")
        return json.dumps(
            {
                "source": record.source,
                "operation": record.operation,
                "outcome": record.outcome,
                "message": record.message,
            },
            ensure_ascii=False,
        )

    def __call__(self, record: LogRecord) -> str:
        return self.format(record)


class CsvFormatter:
    """Форматирует запись в четыре CSV-поля, заменяя ';' и переводы строк."""

    def format(self, record: LogRecord) -> str:
        if not isinstance(record, LogRecord):
            raise TypeError("CsvFormatter форматирует только LogRecord")
        fields = (
            record.source,
            record.operation,
            record.outcome,
            record.message,
        )
        return ";".join(self._sanitize(field) for field in fields)

    @staticmethod
    def _sanitize(value: str) -> str:
        value = str(value)
        return (
            value.replace("\r\n", " ")
            .replace("\r", " ")
            .replace("\n", " ")
            .replace(";", " ")
        )

    def __call__(self, record: LogRecord) -> str:
        return self.format(record)


class LoggingProxy:
    """Прокси над объектом: делегирует методы и сохраняет журнал вызовов."""

    def __init__(self, target: object, source: str,
                 sink: Callable[[LogRecord], None] | None = None):
        if not isinstance(source, str) or not source.strip():
            raise ValueError("Источник журнала должен быть непустой строкой")
        if sink is not None and not callable(sink):
            raise TypeError("Приёмник журнала должен быть вызываемым")
        self._target = target
        self._source = source
        self._sink = sink
        self._records: list[LogRecord] = []

    @property
    def records(self) -> tuple[LogRecord, ...]:
        return tuple(self._records)

    def _detail(self, args: tuple[Any, ...], kwargs: dict[str, Any]) -> str:
        parts = [str(arg) for arg in args if self._is_loggable(arg)]
        parts.extend(
            f"{key}={value}"
            for key, value in kwargs.items()
            if self._is_loggable(value)
        )
        return ", ".join(parts)

    @staticmethod
    def _is_loggable(value: Any) -> bool:
        if isinstance(value, (str, int)):
            return True
        return type(value).__str__ is not object.__str__

    def _write(self, record: LogRecord) -> None:
        self._records.append(record)
        if self._sink is not None:
            try:
                self._sink(record)
            except Exception:
                pass

    def __getattr__(self, name: str) -> Any:
        attribute = getattr(self._target, name)
        if not callable(attribute):
            return attribute

        def logged_call(*args: Any, **kwargs: Any) -> Any:
            outermost = not _inside_logged_call.get()
            detail = self._detail(args, kwargs)
            token = _inside_logged_call.set(True)
            try:
                try:
                    result = attribute(*args, **kwargs)
                except Exception as error:
                    if outermost:
                        self._write(LogRecord(self._source, name, "error", str(error)))
                    raise
                if outermost:
                    self._write(LogRecord(self._source, name, "ok", detail))
                return result
            finally:
                _inside_logged_call.reset(token)

        return logged_call
