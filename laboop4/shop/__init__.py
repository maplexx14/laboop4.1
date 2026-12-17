"""Магазин и склад: лабораторная работа №4 (полиморфизм и логирование)."""

from .attributes import Price, Quantity, Weight
from .commands import Command
from .error_handler import ErrorHandler
from .facade import ShopFacade
from .formatters import (
    CsvFormatter,
    FormatterFactory,
    ILogFormatter,
    JsonFormatter,
    TextFormatter,
    create_formatter,
)
from .handlers import CommandChain, InvalidCommandArguments, UnknownCommandError
from .log_event import LogEvent
from .loggers import ConsoleLogger, FileLogger, ILogger, NullLogger
from .logging_proxy import LoggingProxy
from .manager import OrderManager
from .mediator import ShopMediator
from .orders import Order, OrderLine, OrderStatus
from .pricing import PriceManager
from .warehouse import (
    ActiveReservationError,
    DuplicateProductError,
    InsufficientStockError,
    Warehouse,
    WarehouseFullError,
)

__all__ = [
    "ActiveReservationError",
    "Command",
    "CommandChain",
    "ConsoleLogger",
    "CsvFormatter",
    "DuplicateProductError",
    "ErrorHandler",
    "FileLogger",
    "FormatterFactory",
    "ILogFormatter",
    "ILogger",
    "InsufficientStockError",
    "InvalidCommandArguments",
    "JsonFormatter",
    "LogEvent",
    "LoggingProxy",
    "NullLogger",
    "Order",
    "OrderLine",
    "OrderManager",
    "OrderStatus",
    "Price",
    "PriceManager",
    "Quantity",
    "ShopFacade",
    "ShopMediator",
    "TextFormatter",
    "UnknownCommandError",
    "Warehouse",
    "WarehouseFullError",
    "Weight",
    "create_formatter",
]
