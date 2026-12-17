"""Обработчик ошибок, записывающий их в журнал с источником ERROR."""
from __future__ import annotations

from .log_event import LogEvent
from .loggers import ILogger


class ErrorHandler:
    def __init__(self, logger: ILogger | None = None) -> None:
        self._logger = logger

    @property
    def logger(self) -> ILogger | None:
        return self._logger

    def set_logger(self, logger: ILogger | None) -> None:
        self._logger = logger

    def report_error(self, error: Exception | str, context: str = "") -> str:
        message = str(error)
        context = context.strip() if isinstance(context, str) else ""
        if context:
            message = f"{context}: {message}"
        if self._logger is not None:
            try:
                self._logger.log(
                    LogEvent(level="ERROR", source="ERROR", message=message)
                )
            except Exception:
                pass
        return message
