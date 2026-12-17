"""Chain of Responsibility для разбора пользовательского ввода."""
from __future__ import annotations

import shlex
from abc import ABC, abstractmethod
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from .attributes import Price, Quantity, Weight
from .commands import (
    ActivateDiscountCommand,
    AdjustQuantityCommand,
    AddProductCommand,
    CancelOrderCommand,
    ChangePriceCommand,
    Command,
    CreateOrderCommand,
    DeliverOrderCommand,
    HelpCommand,
    PayOrderCommand,
    RemoveProductCommand,
    SetFormatCommand,
    SetLoggerCommand,
    ShipOrderCommand,
    ShowOrdersCommand,
    ShowProductsCommand,
    ShowSettingsCommand,
    ShowStatisticsCommand,
    ShowWarehouseCommand,
    StatusCommand,
    TransferProductCommand,
)
from .facade import ShopFacade


class CommandSyntaxError(ValueError):
    """Базовая ошибка разбора ввода."""


class UnknownCommandError(CommandSyntaxError):
    """Первое слово не принадлежит ни одной группе команд."""


class InvalidCommandArguments(CommandSyntaxError):
    """Команда известна, но её аргументы некорректны."""


DELIVERY_KEYS = frozenset({"courier", "pickup", "postal"})
DISCOUNT_KEYS = frozenset({"sale10", "cashback5", "free_delivery", "gift"})
LOGGER_KEYS = frozenset({"console", "file", "null"})
FORMAT_KEYS = frozenset({"text", "json", "csv"})
PRODUCT_KINDS = frozenset(
    {"smartphone", "laptop", "tshirt", "jacket", "milk", "bread"}
)


def parse_price(text: str) -> Price:
    try:
        value = Decimal(text.replace(",", "."))
    except InvalidOperation as error:
        raise InvalidCommandArguments(f"Некорректная цена: {text!r}") from error
    if not value.is_finite() or value < 0:
        raise InvalidCommandArguments(f"Цена должна быть неотрицательным числом: {text!r}")
    try:
        kopecks = (value * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    except InvalidOperation as error:
        raise InvalidCommandArguments(f"Слишком большая цена: {text!r}") from error
    return Price(int(kopecks))


def parse_int(text: str, name: str) -> int:
    try:
        return int(text)
    except ValueError as error:
        raise InvalidCommandArguments(f"{name} должно быть целым числом: {text!r}") from error


def parse_positive_int(text: str, name: str) -> int:
    value = parse_int(text, name)
    if value <= 0:
        raise InvalidCommandArguments(f"{name} должно быть положительным")
    return value


def parse_nonnegative_int(text: str, name: str) -> int:
    value = parse_int(text, name)
    if value < 0:
        raise InvalidCommandArguments(f"{name} должно быть неотрицательным")
    return value


def infer_product_kind(name: str) -> str:
    lowered = name.casefold()
    aliases = (
        ("laptop", "laptop"),
        ("ноутбук", "laptop"),
        ("smartphone", "smartphone"),
        ("смартфон", "smartphone"),
        ("телефон", "smartphone"),
        ("tshirt", "tshirt"),
        ("t-shirt", "tshirt"),
        ("футбол", "tshirt"),
        ("jacket", "jacket"),
        ("курт", "jacket"),
        ("milk", "milk"),
        ("молок", "milk"),
        ("bread", "bread"),
        ("хлеб", "bread"),
    )
    for token, kind in aliases:
        if token in lowered:
            return kind
    return "smartphone"


class InputHandler(ABC):
    def __init__(self, next_handler: InputHandler | None = None):
        self._next = next_handler

    def set_next(self, next_handler: InputHandler) -> InputHandler:
        if not isinstance(next_handler, InputHandler):
            raise TypeError("Следующий обработчик должен быть InputHandler")
        self._next = next_handler
        return next_handler

    def handle(self, words: list[str], facade: ShopFacade) -> Command | None:
        if self._owns(words):
            return self._parse(words, facade)
        if self._next is not None:
            return self._next.handle(words, facade)
        return None

    @abstractmethod
    def _owns(self, words: list[str]) -> bool:
        ...

    @abstractmethod
    def _parse(self, words: list[str], facade: ShopFacade) -> Command:
        ...


class ProductInputHandler(InputHandler):
    _COMMANDS = frozenset({"add", "change", "price", "stock", "transfer", "remove"})

    def _owns(self, words: list[str]) -> bool:
        return bool(words) and words[0] in self._COMMANDS

    def _parse_add(self, words: list[str], facade: ShopFacade) -> Command:
        if len(words) < 4 or words[1] != "product":
            raise InvalidCommandArguments(
                "Формат: add product <вид> \"<название>\" <цена> <количество> <масса> [склад]"
            )
        rest = words[2:]
        if len(rest) in (5, 6):
            kind = rest[0].lower()
            if kind not in PRODUCT_KINDS:
                raise InvalidCommandArguments(f"Неизвестный вид товара: {rest[0]!r}")
            name = rest[1]
            price = parse_price(rest[2])
            quantity = Quantity(parse_nonnegative_int(rest[3], "Количество"))
            weight = Weight(parse_nonnegative_int(rest[4], "Масса"))
            warehouse = rest[5] if len(rest) == 6 else "main"
        elif len(rest) == 4:
            name = rest[0]
            kind = infer_product_kind(name)
            price = parse_price(rest[1])
            quantity = Quantity(parse_nonnegative_int(rest[2], "Количество"))
            weight = Weight(parse_nonnegative_int(rest[3], "Масса"))
            warehouse = "main"
        elif len(rest) == 3:
            name = rest[0]
            kind = infer_product_kind(name)
            price = parse_price(rest[1])
            quantity = Quantity(parse_nonnegative_int(rest[2], "Количество"))
            weight = Weight(0)
            warehouse = "main"
        else:
            raise InvalidCommandArguments(
                "Формат: add product <название> <цена> <количество> [масса]"
            )
        return AddProductCommand(
            facade, kind, name, price, quantity, weight, warehouse
        )

    def _parse(self, words: list[str], facade: ShopFacade) -> Command:
        command = words[0]
        if command == "add":
            return self._parse_add(words, facade)
        if command == "change":
            if len(words) != 4 or words[1] != "price":
                raise InvalidCommandArguments(
                    "Формат: change price <productId|название> <цена_руб>"
                )
            return ChangePriceCommand(facade, words[2], parse_price(words[3]))
        if command == "price":
            if len(words) != 3:
                raise InvalidCommandArguments("Формат: price <productId> <цена_руб>")
            return ChangePriceCommand(facade, words[1], parse_price(words[2]))
        if command == "stock":
            if len(words) != 3:
                raise InvalidCommandArguments("Формат: stock <productId> <целая_дельта>")
            return AdjustQuantityCommand(
                facade, words[1], parse_int(words[2], "Изменение остатка")
            )
        if command == "transfer":
            if len(words) != 3:
                raise InvalidCommandArguments("Формат: transfer <productId> <main|reserve>")
            return TransferProductCommand(facade, words[1], words[2])
        if len(words) != 3 or words[1] != "product":
            raise InvalidCommandArguments("Формат: remove product <productId>")
        return RemoveProductCommand(facade, words[2])


class OrderInputHandler(InputHandler):
    _COMMANDS = frozenset({"create", "pay", "cancel", "ship", "deliver"})

    def _owns(self, words: list[str]) -> bool:
        return bool(words) and words[0] in self._COMMANDS

    def _parse(self, words: list[str], facade: ShopFacade) -> Command:
        command = words[0]
        if command == "create":
            return self._parse_create(words, facade)
        if len(words) != 3 or words[1] != "order":
            raise InvalidCommandArguments(f"Формат: {command} order <orderId>")
        classes = {
            "pay": PayOrderCommand,
            "cancel": CancelOrderCommand,
            "ship": ShipOrderCommand,
            "deliver": DeliverOrderCommand,
        }
        return classes[command](facade, words[2])

    def _parse_create(self, words: list[str], facade: ShopFacade) -> Command:
        if len(words) < 3 or words[1] != "order":
            raise InvalidCommandArguments(
                "Формат: create order \"<клиент>\" <id>:<кол-во> ... <courier|pickup|postal>"
            )
        region = "Санкт-Петербург"
        discount_keys: list[str] = []
        positional: list[str] = []
        index = 2
        while index < len(words):
            token = words[index]
            if token == "--region":
                if index + 1 >= len(words):
                    raise InvalidCommandArguments("После --region нужен регион")
                region = words[index + 1]
                index += 2
            elif token.startswith("--region="):
                region = token.split("=", 1)[1]
                index += 1
            elif token == "--discount":
                if index + 1 >= len(words):
                    raise InvalidCommandArguments("После --discount нужен ключ акции")
                discount_keys.append(words[index + 1])
                index += 2
            elif token.startswith("--discount="):
                discount_keys.append(token.split("=", 1)[1])
                index += 1
            else:
                positional.append(token)
                index += 1

        for key in discount_keys:
            if key not in DISCOUNT_KEYS:
                raise InvalidCommandArguments(
                    f"Неизвестная акция {key!r}: допустимы {', '.join(sorted(DISCOUNT_KEYS))}"
                )

        if len(positional) == 1 or (
            len(positional) == 2 and positional[1].lower() not in DELIVERY_KEYS
        ):
            product_ref = positional[0]
            if ":" in product_ref:
                if product_ref.count(":") != 1:
                    raise InvalidCommandArguments(f"Строка заказа должна быть id:кол-во: {product_ref!r}")
                product_ref, quantity_text = product_ref.split(":", 1)
                quantity_value = parse_positive_int(quantity_text, "Количество")
            else:
                quantity_value = (
                    parse_positive_int(positional[1], "Количество")
                    if len(positional) == 2
                    else 1
                )
            product_id = facade.resolve_product_id(product_ref)
            return CreateOrderCommand(
                facade,
                "user",
                ((product_id, Quantity(quantity_value)),),
                "pickup",
                region,
                tuple(discount_keys),
            )

        if len(positional) < 3:
            raise InvalidCommandArguments(
                "Нужны клиент, хотя бы одна строка заказа и способ доставки"
            )
        client = positional[0]
        if not client.strip():
            raise InvalidCommandArguments("Клиент не может быть пустым")
        if not region.strip():
            raise InvalidCommandArguments("Регион не может быть пустым")
        delivery_name = positional[-1].lower()
        if delivery_name not in DELIVERY_KEYS:
            raise InvalidCommandArguments(
                f"Неизвестная доставка {delivery_name!r}; ожидается courier, pickup или postal"
            )

        items: list[tuple[str, Quantity]] = []
        for text in positional[1:-1]:
            if text.count(":") != 1:
                raise InvalidCommandArguments(f"Строка заказа должна быть id:кол-во: {text!r}")
            product_ref, quantity_text = text.split(":", 1)
            if not product_ref:
                raise InvalidCommandArguments("В строке заказа пустой ID товара")
            items.append(
                (
                    facade.resolve_product_id(product_ref),
                    Quantity(parse_positive_int(quantity_text, "Количество")),
                )
            )
        return CreateOrderCommand(
            facade, client, tuple(items), delivery_name, region, tuple(discount_keys)
        )


class InfoInputHandler(InputHandler):
    _COMMANDS = frozenset({"show", "help", "status"})

    def _owns(self, words: list[str]) -> bool:
        return bool(words) and words[0] in self._COMMANDS

    def _parse(self, words: list[str], facade: ShopFacade) -> Command:
        if words[0] == "help":
            if len(words) != 1:
                raise InvalidCommandArguments("help не принимает аргументов")
            return HelpCommand(facade)
        if words[0] == "status":
            if len(words) != 1:
                raise InvalidCommandArguments("status не принимает аргументов")
            return StatusCommand(facade)
        if len(words) != 2:
            raise InvalidCommandArguments(
                "Формат: show products|warehouse|orders|statistics|settings"
            )
        commands = {
            "products": ShowProductsCommand,
            "warehouse": ShowWarehouseCommand,
            "warehouses": ShowWarehouseCommand,
            "orders": ShowOrdersCommand,
            "statistics": ShowStatisticsCommand,
            "stats": ShowStatisticsCommand,
            "settings": ShowSettingsCommand,
        }
        command_class = commands.get(words[1])
        if command_class is None:
            raise InvalidCommandArguments(f"Неизвестный раздел показа: {words[1]!r}")
        return command_class(facade)


class LoggingInputHandler(InputHandler):
    _COMMANDS = frozenset({"set_logger", "set_format"})

    def _owns(self, words: list[str]) -> bool:
        return bool(words) and words[0] in self._COMMANDS

    def _parse(self, words: list[str], facade: ShopFacade) -> Command:
        if words[0] == "set_logger":
            if len(words) == 2:
                logger_type = words[1].lower()
                if logger_type not in LOGGER_KEYS:
                    raise InvalidCommandArguments(
                        "Формат: set_logger console|file <filename>|null"
                    )
                if logger_type == "file":
                    raise InvalidCommandArguments("Формат: set_logger file <filename>")
                return SetLoggerCommand(facade, logger_type)
            if len(words) == 3 and words[1].lower() == "file":
                if not words[2].strip():
                    raise InvalidCommandArguments("Имя файла не может быть пустым")
                return SetLoggerCommand(facade, "file", words[2])
            raise InvalidCommandArguments("Формат: set_logger console|file <filename>|null")
        if len(words) != 2:
            raise InvalidCommandArguments("Формат: set_format text|json|csv")
        formatter_type = words[1].lower()
        if formatter_type not in FORMAT_KEYS:
            raise InvalidCommandArguments(
                f"Неизвестный формат {formatter_type!r}: допустимы text, json, csv"
            )
        return SetFormatCommand(facade, formatter_type)


class DiscountInputHandler(InputHandler):
    def _owns(self, words: list[str]) -> bool:
        return bool(words) and words[0] == "activate"

    def _parse(self, words: list[str], facade: ShopFacade) -> Command:
        if len(words) != 4 or words[1] != "discount" or words[2] != "percent":
            raise InvalidCommandArguments("Формат: activate discount percent <0..100>")
        percent = parse_nonnegative_int(words[3], "Процент")
        if percent > 100:
            raise InvalidCommandArguments("Процент должен быть от 0 до 100")
        return ActivateDiscountCommand(facade, percent)


class CommandChain:
    def __init__(self):
        product = ProductInputHandler()
        order = product.set_next(OrderInputHandler())
        info = order.set_next(InfoInputHandler())
        logging = info.set_next(LoggingInputHandler())
        logging.set_next(DiscountInputHandler())
        self._head = product

    def parse_with_facade(self, raw: str, facade: ShopFacade) -> Command:
        try:
            words = shlex.split(raw, posix=False)
        except ValueError as error:
            raise InvalidCommandArguments(f"Не удалось разобрать ввод: {error}") from error
        words = [
            token[1:-1]
            if len(token) >= 2 and token[0] == token[-1] and token[0] in ("'", '"')
            else token
            for token in words
        ]
        if not words:
            raise InvalidCommandArguments("Пустая команда")
        command = self._head.handle(words, facade)
        if command is None:
            raise UnknownCommandError(f"Неизвестная команда: {words[0]!r}")
        return command

    def execute(self, raw: str, facade: ShopFacade) -> str:
        try:
            command = self.parse_with_facade(raw, facade)
        except Exception as error:
            facade.report_error(error, raw.strip())
            raise
        try:
            if command.is_user_action:
                facade.log_user_action(raw)
            return facade.execute(command)
        except Exception as error:
            facade.report_error(error, raw.strip())
            raise
