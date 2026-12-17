"""Прокси-логгер: переключает приёмник и форматтер во время работы."""
from __future__ import annotations

import os

from .formatters import (
    CsvFormatter,
    FormatterFactory,
    ILogFormatter,
    JsonFormatter,
    TextFormatter,
    create_formatter,
)
from .log_event import LogEvent
from .loggers import ConsoleLogger, FileLogger, ILogger, NullLogger


class LoggingProxy(ILogger):
    def __init__(
        self,
        current_logger: ILogger | None = None,
        formatter: ILogFormatter | None = None,
    ) -> None:
        if current_logger is None:
            current_logger = NullLogger()
        if not isinstance(current_logger, ILogger):
            raise TypeError("Текущий логгер должен реализовывать ILogger")
        if formatter is None:
            formatter = getattr(current_logger, "formatter", None) or TextFormatter()
        if not isinstance(formatter, ILogFormatter):
            raise TypeError("Форматтер должен реализовывать ILogFormatter")
        self._current_logger = current_logger
        self._formatter = formatter
        self._current_logger.set_formatter(formatter)

    @property
    def current_logger(self) -> ILogger:
        return self._current_logger

    @property
    def formatter(self) -> ILogFormatter:
        return self._formatter

    @property
    def currentLogger_(self) -> ILogger:
        return self._current_logger

    @property
    def formatter_(self) -> ILogFormatter:
        return self._formatter

    def log(self, event: LogEvent | str) -> None:
        if isinstance(event, LogEvent):
            payload = self._formatter.format(event)
        elif isinstance(event, str):
            payload = event
        else:
            raise TypeError("LoggingProxy.log ожидает LogEvent или готовую строку")
        self._current_logger.log(payload)

    def set_logger(self, logger: ILogger) -> None:
        if not isinstance(logger, ILogger):
            raise TypeError("Новый логгер должен реализовывать ILogger")
        if logger is self:
            raise ValueError("Нельзя установить прокси в качестве собственного приёмника")
        old_logger = self._current_logger
        if old_logger is not logger:
            old_logger.close()
        self._current_logger = logger
        logger.set_formatter(self._formatter)

    def set_formatter(self, formatter: ILogFormatter) -> None:
        if not isinstance(formatter, ILogFormatter):
            raise TypeError("Новый форматтер должен реализовывать ILogFormatter")
        self._formatter = formatter
        self._current_logger.set_formatter(formatter)

    def set_logger_from_string(
        self,
        logger_type: str,
        filename: str | os.PathLike[str] | None = None,
    ) -> None:
        if not isinstance(logger_type, str) or not logger_type.strip():
            raise ValueError("Тип логгера должен быть непустой строкой")
        specification = logger_type.strip()
        if filename is None and specification.lower().startswith("file "):
            parts = specification.split(None, 1)
            specification = parts[0]
            filename = parts[1].strip()
        key = specification.lower()
        if key == "console":
            new_logger: ILogger = ConsoleLogger(self._formatter)
        elif key == "null":
            new_logger = NullLogger(self._formatter)
        elif key == "file":
            if filename is None:
                raise ValueError("Для файлового логгера нужно указать имя файла")
            new_logger = FileLogger(filename, self._formatter)
        else:
            raise ValueError(
                f"Неизвестный логгер {logger_type!r}: допустимы console, file, null"
            )
        self.set_logger(new_logger)

    def set_formatter_from_string(self, formatter_type: str) -> None:
        self.set_formatter(create_formatter(formatter_type))

    @staticmethod
    def create_formatter(formatter_type: str) -> ILogFormatter:
        return create_formatter(formatter_type)

    def info(self, source: str, message: str) -> None:
        self.log(LogEvent(level="INFO", source=source, message=message))

    def warning(self, source: str, message: str) -> None:
        self.log(LogEvent(level="WARNING", source=source, message=message))

    def error(self, source: str, message: str) -> None:
        self.log(LogEvent(level="ERROR", source=source, message=message))

    def alert(self, source: str, message: str) -> None:
        self.log(LogEvent(level="ALERT", source=source, message=message))

    def close(self) -> None:
        self._current_logger.close()

    def __enter__(self) -> LoggingProxy:
        return self

    def __exit__(self, exc_type, exc, traceback) -> bool:
        self.close()
        return False


__all__ = [
    "ConsoleLogger",
    "CsvFormatter",
    "FileLogger",
    "FormatterFactory",
    "ILogFormatter",
    "ILogger",
    "JsonFormatter",
    "LogEvent",
    "LoggingProxy",
    "NullLogger",
    "TextFormatter",
    "create_formatter",
]
