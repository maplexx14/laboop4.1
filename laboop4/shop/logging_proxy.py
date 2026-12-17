"""LoggingProxy: прозрачно записывает вызовы операций с источником SAVE/LOAD."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class LogRecord:
    source: str
    operation: str
    outcome: str
    detail: str = ""

    def __str__(self) -> str:
        text = f"[{self.source}] {self.operation}: {self.outcome}"
        return f"{text} ({self.detail})" if self.detail else text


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
        parts = [str(arg) for arg in args if isinstance(arg, (str, int))]
        parts.extend(f"{key}={value}" for key, value in kwargs.items()
                     if isinstance(value, (str, int)))
        return ", ".join(parts)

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
            detail = self._detail(args, kwargs)
            try:
                result = attribute(*args, **kwargs)
            except Exception as error:
                self._write(LogRecord(self._source, name, "error", str(error)))
                raise
            self._write(LogRecord(self._source, name, "ok", detail))
            return result

        return logged_call
