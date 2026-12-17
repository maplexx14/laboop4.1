"""Facade: единый прикладной вход и интеграция логирования магазина."""
from __future__ import annotations

from collections.abc import Callable, Iterable

from .attributes import Price, Quantity, Weight
from .commands import Command
from .delivery import (
    DeliveryEvent,
    DeliveryUnavailableError,
    default_delivery_strategies,
)
from .discounts import Cashback, DiscountStrategy, FreeDelivery, Gift, PercentageDiscount
from .error_handler import ErrorHandler
from .factories import (
    BreadFactory,
    JacketFactory,
    LaptopFactory,
    MilkFactory,
    ProductFactory,
    SmartphoneFactory,
    TShirtFactory,
)
from .formatters import TextFormatter
from .log_event import LogEvent
from .loggers import ILogger, NullLogger
from .logging_proxy import LoggingProxy
from .manager import OrderManager
from .mediator import ShopMediator
from .orders import Order
from .pricing import PriceManager
from .products import Product, ProductSpec
from .warehouse import Warehouse


class ShopFacade:
    def __init__(
        self,
        mediator: ShopMediator,
        logger: ILogger | None = None,
    ):
        if not isinstance(mediator, ShopMediator):
            raise TypeError("Нужен ShopMediator")
        self._mediator = mediator
        if logger is None and mediator.logger is not None:
            logger = mediator.logger
        self._logger = self._prepare_logger(logger)
        self._mediator.set_logger(self._logger)
        self._price_manager = PriceManager(self._logger)
        self._error_handler = ErrorHandler(self._logger)
        self._factories: dict[str, ProductFactory] = {
            "smartphone": SmartphoneFactory(),
            "laptop": LaptopFactory(),
            "tshirt": TShirtFactory(),
            "jacket": JacketFactory(),
            "milk": MilkFactory(),
            "bread": BreadFactory(),
        }

    @staticmethod
    def _prepare_logger(logger: ILogger | None) -> LoggingProxy:
        if logger is None:
            return LoggingProxy(NullLogger(), TextFormatter())
        if isinstance(logger, LoggingProxy):
            return logger
        if isinstance(logger, ILogger):
            formatter = getattr(logger, "formatter", None) or TextFormatter()
            return LoggingProxy(logger, formatter)
        raise TypeError("Логгер должен реализовывать ILogger")

    @classmethod
    def default(
        cls,
        event_sink: Callable[[DeliveryEvent], None] | None = None,
        logger: ILogger | None = None,
    ) -> ShopFacade:
        prepared_logger = cls._prepare_logger(logger)
        warehouses = {
            "main": Warehouse(20, "main", logger=prepared_logger),
            "reserve": Warehouse(20, "reserve", logger=prepared_logger),
        }
        deliveries = default_delivery_strategies()
        discounts: dict[str, DiscountStrategy] = {
            "sale10": PercentageDiscount(10),
            "cashback5": Cashback(5),
            "free_delivery": FreeDelivery(),
            "gift": Gift(),
        }
        manager = OrderManager(logger=prepared_logger)
        mediator = ShopMediator(
            warehouses,
            manager,
            deliveries,
            discounts,
            event_sink,
            logger=prepared_logger,
        )
        return cls(mediator, logger=prepared_logger)

    @property
    def mediator(self) -> ShopMediator:
        return self._mediator

    @property
    def warehouses(self) -> dict[str, Warehouse]:
        return self._mediator.warehouses

    @property
    def manager(self) -> OrderManager:
        return self._mediator.manager

    @property
    def logger(self) -> ILogger:
        return self._logger

    @property
    def logger_(self) -> ILogger:
        return self._logger

    @property
    def price_manager(self) -> PriceManager:
        return self._price_manager

    def execute(self, command: Command) -> str:
        if not isinstance(command, Command):
            raise TypeError("Фасад выполняет только объекты Command")
        return command.execute()

    def process_input(self, raw: str, chain=None) -> str:
        """Точка входа пользовательского ввода с логированием действий USER."""
        if chain is None:
            from .handlers import CommandChain

            chain = CommandChain()
        return chain.execute(raw, self)

    def log_user_action(self, raw: str) -> None:
        self._logger.log(
            LogEvent(level="INFO", source="USER", message=raw.strip())
        )

    def report_error(self, error: Exception | str, context: str = "") -> str:
        return self._error_handler.report_error(error, context)

    def set_logger(
        self,
        logger_type: str,
        filename: str | None = None,
    ) -> None:
        if not isinstance(self._logger, LoggingProxy):
            raise TypeError("Переключение логгера требует LoggingProxy")
        self._logger.set_logger_from_string(logger_type, filename)

    def set_format(self, formatter_type: str) -> None:
        if not isinstance(self._logger, LoggingProxy):
            raise TypeError("Переключение формата требует LoggingProxy")
        self._logger.set_formatter_from_string(formatter_type)

    def activate_percentage_discount(self, percent: int) -> str:
        if type(percent) is not int:
            raise TypeError("Процент должен быть целым")
        if not 0 <= percent <= 100:
            raise ValueError("Процент должен быть от 0 до 100")
        for key, strategy in self._mediator.discount_strategies.items():
            if (isinstance(strategy, PercentageDiscount)
                    and not isinstance(strategy, Cashback)
                    and strategy.percent == percent):
                self._mediator.set_discount_active(key, True)
                return key
        base_key = f"percent{percent}"
        key = base_key
        index = 2
        while key in self._mediator.discount_strategies:
            key = f"{base_key}_{index}"
            index += 1
        self._mediator.activate_discount(key, PercentageDiscount(percent), active=True)
        return key

    def add_product(
        self,
        kind: str,
        name: str,
        price: Price,
        quantity: Quantity,
        weight: Weight,
        warehouse_name: str = "main",
        manufacturer: str = "Не указан",
        base_characteristics: tuple[tuple[str, str], ...] = (),
    ) -> Product:
        if not isinstance(kind, str):
            raise TypeError("Вид товара должен быть строкой")
        key = kind.strip().lower()
        factory = self._factories.get(key)
        if factory is None:
            raise KeyError(f"Неизвестный вид товара {kind!r}")
        warehouse = self._get_warehouse(warehouse_name)
        spec = ProductSpec(
            name, price, quantity, weight,
            manufacturer=manufacturer,
            base_characteristics=base_characteristics,
        )
        product = factory.create(spec)
        warehouse.add(product)
        return product

    def change_price(self, product_ref: str, price: Price):
        warehouse, product = self._find_product(product_ref)
        self._price_manager.change_price(warehouse, product.product_id, price)

    def adjust_quantity(self, product_ref: str, delta: int) -> Product:
        warehouse, product = self._find_product(product_ref)
        warehouse.adjust_quantity(product.product_id, delta)
        updated = warehouse.find(product.product_id)
        assert updated is not None
        return updated

    def transfer_product(self, product_ref: str, destination: str):
        source, product = self._find_product(product_ref)
        target = self._get_warehouse(destination)
        if source is target:
            raise ValueError("Товар уже находится на выбранном складе")
        source.transfer_product(product.product_id, target)

    def remove_product(self, product_ref: str) -> Product:
        warehouse, product = self._find_product(product_ref)
        return warehouse.remove(product.product_id)

    def available_quantity(self, product_ref: str) -> Quantity:
        warehouse, product = self._find_product(product_ref)
        return warehouse.available_quantity(product.product_id)

    def resolve_product_id(self, product_ref: str) -> str:
        _, product = self._find_product(product_ref)
        return product.product_id

    def create_order(
        self,
        client_id: str,
        items: Iterable[tuple[str, Quantity]],
        delivery_name: str,
        region: str = "Санкт-Петербург",
        discounts: Iterable[str] = (),
    ) -> Order:
        normalized = tuple(
            (self.resolve_product_id(product_id), quantity)
            for product_id, quantity in items
        )
        return self._mediator.create_order(
            client_id, normalized, delivery_name, region=region, discount_names=discounts
        )

    def pay_order(self, order_id: str) -> Order:
        return self._mediator.pay_order(order_id)

    def cancel_order(self, order_id: str) -> Order:
        return self._mediator.cancel_order(order_id)

    def ship_order(self, order_id: str) -> Order:
        return self._mediator.ship_order(order_id)

    def deliver_order(self, order_id: str) -> Order:
        return self._mediator.deliver_order(order_id)

    def show_warehouse(self) -> str:
        warehouses = tuple(self.warehouses.values())
        for warehouse in warehouses:
            self._logger.log(
                LogEvent(level="INFO", source="WAREHOUSE", message=str(warehouse))
            )
        return "\n".join(str(warehouse) for warehouse in warehouses)

    def format_products(self) -> str:
        blocks: list[str] = []
        for name, warehouse in self.warehouses.items():
            lines = [f"Склад {name} ({len(warehouse)}/{warehouse.capacity}):"]
            if not warehouse:
                lines.append("  пусто")
            for product in warehouse:
                lines.append(
                    f"  {product} | доступно "
                    f"{warehouse.available_quantity(product.product_id).units} шт. | "
                    f"резерв {warehouse.reserved_quantity(product.product_id).units} шт."
                )
            blocks.append("\n".join(lines))
        return "\n".join(blocks)

    def format_orders(self) -> str:
        orders = self.manager.all_orders
        if not orders:
            return "Заказов пока нет."
        return "\n".join(self.format_order(order) for order in orders)

    def format_order(self, order: Order) -> str:
        lines = [str(order)]
        for line in order.lines:
            lines.append(
                f"  {line.product_id} {line.name}: {line.quantity.units} шт. × "
                f"{line.unit_price} = {line.total_price}"
            )
        try:
            calculation = order.calculate()
        except (DeliveryUnavailableError, ValueError) as error:
            lines.append(f"  Расчёт недоступен: {error}")
        else:
            lines.append(
                f"  Товары {calculation.goods}, доставка {calculation.delivery}, "
                f"итого {calculation.total}, cashback {calculation.cashback}"
            )
            if calculation.gifts:
                lines.append(f"  Подарки: {', '.join(calculation.gifts)}")
        return "\n".join(lines)

    def format_statistics(self) -> str:
        stats = self._mediator.statistics()
        return (
            f"Статистика: клиентов {stats.unique_clients}, активных заказов {stats.active_orders}, "
            f"оборот {stats.gross}, возвраты {stats.refunds}, итог {stats.turnover}"
        )

    def format_settings(self) -> str:
        warehouses = ", ".join(
            f"{name} ({len(warehouse)}/{warehouse.capacity})"
            for name, warehouse in self.warehouses.items()
        )
        active_discounts = ", ".join(self._mediator.active_discount_names) or "нет"
        return (
            f"Настройки: склады {warehouses}; лимит активных заказов клиента "
            f"{self.manager.max_active_per_client}; доставка по умолчанию "
            f"{self._mediator.default_delivery_type}; регион {self._mediator.region}; "
            f"НДС {self._mediator.vat_rate}%; доставки {', '.join(self._mediator.delivery_names)}; "
            f"акции {', '.join(self._mediator.discount_names)}; активные: {active_discounts}."
        )

    @property
    def help_text(self) -> str:
        return HELP_TEXT

    def _get_warehouse(self, name: str) -> Warehouse:
        warehouse = self.warehouses.get(name)
        if warehouse is None:
            raise KeyError(f"Неизвестный склад {name!r}")
        return warehouse

    def _find_product(self, product_ref: str) -> tuple[Warehouse, Product]:
        if not isinstance(product_ref, str) or not product_ref.strip():
            raise KeyError("Ссылка на товар должна быть непустой строкой")
        key = product_ref.strip()
        location = self._mediator.find_product_location(key)
        if location is not None:
            _, warehouse = location
            product = warehouse.find(key)
            assert product is not None
            return warehouse, product
        for warehouse in self._mediator.warehouses.values():
            for product in warehouse:
                if product.name.casefold() == key.casefold():
                    return warehouse, product
        if key.isdigit():
            products = [
                (warehouse, product)
                for warehouse in self._mediator.warehouses.values()
                for product in warehouse
            ]
            index = int(key) - 1
            if 0 <= index < len(products):
                return products[index]
        raise KeyError(f"Товар {product_ref!r} не найден ни по ID, ни по названию")


HELP_TEXT = """Команды магазина (деньги — рубли с копейками, масса — граммы):
  set_logger console | null | file <filename>
  set_format text | json | csv
  add product <smartphone|laptop|tshirt|jacket|milk|bread> "<название>" <цена_руб> <количество> <масса_г> [склад]
  add product <название> <цена_руб> <количество> [масса_г]
  change price <productId|название> <цена_руб>
  price <productId> <цена_руб>
  stock <productId> <целая_дельта>
  transfer <productId> <main|reserve>
  remove product <productId>
  create order "<клиент>" <productId>:<количество> [<productId>:<количество> ...] <courier|pickup|postal>
      [--region "<регион>"] [--discount <sale10|cashback5|free_delivery|gift>]
  create order <productId|номер> [количество]
  pay order <orderId>
  cancel order <orderId>
  ship order <orderId>
  deliver order <orderId>
  status
  show warehouse
  show products
  show orders
  show statistics
  show settings
  activate discount percent <0..100>
  help
  exit
Неизвестная команда и неверные аргументы сообщаются разными ошибками."""
