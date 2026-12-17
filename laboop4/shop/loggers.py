"""Приёмники журнала: консоль, файл и отключённый NullLogger."""
from __future__ import annotations

import os
import sys
from abc import ABC, abstractmethod
from typing import TextIO

from .formatters import ILogFormatter, TextFormatter
from .log_event import LogEvent


class ILogger(ABC):
    @abstractmethod
    def log(self, event: LogEvent | str) -> None:
        """Записывает событие журнала или уже отформатированную строку."""

    @abstractmethod
    def set_formatter(self, formatter: ILogFormatter) -> None:
        """Устанавливает форматтер для прямого использования логгера."""

    def close(self) -> None:
        """Освобождает ресурсы логгера, если они есть."""


def _format_payload(formatter: ILogFormatter, event: LogEvent | str) -> str:
    if isinstance(event, str):
        return event
    if isinstance(event, LogEvent):
        return formatter.format(event)
    raise TypeError("Логгер принимает LogEvent или готовую строку")


def _require_formatter(formatter: ILogFormatter) -> ILogFormatter:
    if not isinstance(formatter, ILogFormatter):
        raise TypeError("Нужен объект ILogFormatter")
    return formatter


class NullLogger(ILogger):
    def __init__(self, formatter: ILogFormatter | None = None) -> None:
        self._formatter = _require_formatter(formatter or TextFormatter())

    @property
    def formatter(self) -> ILogFormatter:
        return self._formatter

    @property
    def formatter_(self) -> ILogFormatter:
        return self._formatter

    def log(self, event: LogEvent | str) -> None:
        return None

    def set_formatter(self, formatter: ILogFormatter) -> None:
        self._formatter = _require_formatter(formatter)


class ConsoleLogger(ILogger):
    def __init__(
        self,
        formatter: ILogFormatter | None = None,
        stream: TextIO | None = None,
    ) -> None:
        self._formatter = _require_formatter(formatter or TextFormatter())
        self._stream = stream

    @property
    def formatter(self) -> ILogFormatter:
        return self._formatter

    @property
    def formatter_(self) -> ILogFormatter:
        return self._formatter

    def set_formatter(self, formatter: ILogFormatter) -> None:
        self._formatter = _require_formatter(formatter)

    def log(self, event: LogEvent | str) -> None:
        text = _format_payload(self._formatter, event)
        print(text, file=self._stream if self._stream is not None else sys.stdout)


class FileLogger(ILogger):
    def __init__(
        self,
        filename: str | os.PathLike[str],
        formatter: ILogFormatter | None = None,
    ) -> None:
        path = os.fspath(filename)
        if not isinstance(path, str) or not path.strip():
            raise ValueError("Имя файла журнала должно быть непустой строкой")
        self._filename = path
        self._formatter = _require_formatter(formatter or TextFormatter())
        self._closed = False

    @property
    def filename(self) -> str:
        return self._filename

    @property
    def formatter(self) -> ILogFormatter:
        return self._formatter

    @property
    def formatter_(self) -> ILogFormatter:
        return self._formatter

    @property
    def closed(self) -> bool:
        return self._closed

    def set_formatter(self, formatter: ILogFormatter) -> None:
        self._formatter = _require_formatter(formatter)

    def log(self, event: LogEvent | str) -> None:
        if self._closed:
            raise RuntimeError("FileLogger уже закрыт")
        text = _format_payload(self._formatter, event)
        with open(self._filename, "a", encoding="utf-8", newline="\n") as file_obj:
            file_obj.write(text + "\n")

    def close(self) -> None:
        self._closed = True

    def __enter__(self) -> FileLogger:
        return self

    def __exit__(self, exc_type, exc, traceback) -> bool:
        self.close()
        return False
