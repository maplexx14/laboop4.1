"""Facade: единый прикладной вход для сценариев магазина."""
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
from .factories import (
    BreadFactory,
    JacketFactory,
    LaptopFactory,
    MilkFactory,
    ProductFactory,
    SmartphoneFactory,
    TShirtFactory,
)
from .manager import OrderManager
from .mediator import ShopMediator
from .memento import ShopMemento
from .logging_proxy import LogRecord, LoggingProxy
from .orders import Order
from .products import Product, ProductSpec
from .shop_loader import ShopLoader
from .shop_saver import ShopSaver
from .snapshot import build_mediator, capture_memento
from .warehouse import Warehouse


class ShopFacade:
    def __init__(
        self,
        mediator: ShopMediator,
        *,
        log_sink: Callable[[LogRecord], None] | None = None,
    ):
        if not isinstance(mediator, ShopMediator):
            raise TypeError("Нужен ShopMediator")
        self._mediator = mediator
        self._state_observers: list[Callable[[], None]] = []
        self._operation_log: list[LogRecord] = []
        self._external_log_sink = log_sink
        self._saver = LoggingProxy(ShopSaver(), "SAVE", self._write_log)
        self._loader = LoggingProxy(ShopLoader(), "LOAD", self._write_log)
        self._factories: dict[str, ProductFactory] = {
            "smartphone": SmartphoneFactory(),
            "laptop": LaptopFactory(),
            "tshirt": TShirtFactory(),
            "jacket": JacketFactory(),
            "milk": MilkFactory(),
            "bread": BreadFactory(),
        }

    @classmethod
    def default(
        cls,
        event_sink: Callable[[DeliveryEvent], None] | None = None,
        log_sink: Callable[[LogRecord], None] | None = None,
    ) -> ShopFacade:
        warehouses = {
            "main": Warehouse(20, "main"),
            "reserve": Warehouse(20, "reserve"),
        }
        deliveries = default_delivery_strategies()
        discounts: dict[str, DiscountStrategy] = {
            "sale10": PercentageDiscount(10),
            "cashback5": Cashback(5),
            "free_delivery": FreeDelivery(),
            "gift": Gift(),
        }
        mediator = ShopMediator(warehouses, OrderManager(), deliveries, discounts, event_sink)
        return cls(mediator, log_sink=log_sink)

    @property
    def mediator(self) -> ShopMediator:
        return self._mediator

    @property
    def warehouses(self) -> dict[str, Warehouse]:
        return self._mediator.warehouses

    @property
    def manager(self) -> OrderManager:
        return self._mediator.manager

    def execute(self, command: Command) -> str:
        if not isinstance(command, Command):
            raise TypeError("Фасад выполняет только объекты Command")
        return command.execute()

    def create_memento(self) -> ShopMemento:
        """Originator: собирает полное независимое состояние магазина."""
        return capture_memento(self._mediator)

    def restore(self, memento: ShopMemento) -> None:
        """Сначала полностью строит новое состояние, затем заменяет рабочее."""
        if not isinstance(memento, ShopMemento):
            raise TypeError("Восстанавливать можно только ShopMemento")
        new_mediator = build_mediator(
            memento,
            delivery_event_sink=self._mediator.delivery_event_sink,
        )
        self._mediator = new_mediator
        self.notify_observers()

    def notify_observers(self) -> None:
        """Уведомляет подписчиков о восстановлении состояния один раз."""
        for observer in tuple(self._state_observers):
            try:
                observer()
            except Exception:
                continue

    def subscribe_state_observer(self, observer: Callable[[], None]) -> None:
        if not callable(observer):
            raise TypeError("Подписчик должен быть вызываемым")
        if observer not in self._state_observers:
            self._state_observers.append(observer)

    def unsubscribe_state_observer(self, observer: Callable[[], None]) -> None:
        if observer in self._state_observers:
            self._state_observers.remove(observer)

    def save_shop(self, filename: str) -> None:
        self._saver.save(self, filename)

    def load_shop(self, filename: str) -> ShopMemento:
        memento = self._loader.load(filename)
        self.restore(memento)
        return memento

    @property
    def operation_log(self) -> tuple[LogRecord, ...]:
        return tuple(self._operation_log)

    def _write_log(self, record: LogRecord) -> None:
        self._operation_log.append(record)
        if self._external_log_sink is not None:
            self._external_log_sink(record)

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

    def change_price(self, product_id: str, price: Price):
        warehouse, _ = self._find_product(product_id)
        warehouse.change_price(product_id, price)

    def adjust_quantity(self, product_id: str, delta: int) -> Product:
        warehouse, _ = self._find_product(product_id)
        warehouse.adjust_quantity(product_id, delta)
        product = warehouse.find(product_id)
        assert product is not None
        return product

    def transfer_product(self, product_id: str, destination: str):
        source, _ = self._find_product(product_id)
        target = self._get_warehouse(destination)
        if source is target:
            raise ValueError("Товар уже находится на выбранном складе")
        source.transfer_product(product_id, target)

    def remove_product(self, product_id: str) -> Product:
        warehouse, _ = self._find_product(product_id)
        return warehouse.remove(product_id)

    def available_quantity(self, product_id: str) -> Quantity:
        warehouse, _ = self._find_product(product_id)
        return warehouse.available_quantity(product_id)

    def create_order(
        self,
        client_id: str,
        items: Iterable[tuple[str, Quantity]],
        delivery_name: str,
        region: str = "Санкт-Петербург",
        discounts: Iterable[str] = (),
    ) -> Order:
        return self._mediator.create_order(
            client_id, items, delivery_name, region=region, discount_names=discounts
        )

    def pay_order(self, order_id: str) -> Order:
        return self._mediator.pay_order(order_id)

    def cancel_order(self, order_id: str) -> Order:
        return self._mediator.cancel_order(order_id)

    def ship_order(self, order_id: str) -> Order:
        return self._mediator.ship_order(order_id)

    def deliver_order(self, order_id: str) -> Order:
        return self._mediator.deliver_order(order_id)

    def format_products(self) -> str:
        blocks: list[str] = []
        for name, warehouse in self.warehouses.items():
            lines = [f"Склад {name} ({len(warehouse)}/{warehouse.capacity}):"]
            if not warehouse:
                lines.append("  пусто")
            for product in warehouse:
                lines.append(
                    f"  {product.product_id} | {product.name} | {product.kind} | "
                    f"{product.price} | остаток {product.quantity.units} шт. | "
                    f"доступно {warehouse.available_quantity(product.product_id).units} шт. | "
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
        lines = [
            f"Заказ {order.order_id}: клиент {order.client_id}, статус {order.status.value}, "
            f"регион {order.region}, резерв {'активен' if order.reservation_active else 'снят'}."
        ]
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

    def _find_product(self, product_id: str) -> tuple[Warehouse, Product]:
        location = self._mediator.find_product_location(product_id)
        if location is None:
            raise KeyError(f"Товар с ID {product_id!r} не найден")
        _, warehouse = location
        product = warehouse.find(product_id)
        assert product is not None
        return warehouse, product


HELP_TEXT = """Команды магазина (деньги — рубли с копейками, масса — граммы):
  add product <smartphone|laptop|tshirt|jacket|milk|bread> "<название>" <цена_руб> <количество> <масса_г> [склад]
  price <productId> <цена_руб>
  stock <productId> <целая_дельта>
  transfer <productId> <main|reserve>
  remove product <productId>
  create order "<клиент>" <productId>:<количество> [<productId>:<количество> ...] <courier|pickup|postal>
      [--region "<регион>"] [--discount <sale10|cashback5|free_delivery|gift>]
  pay order <orderId>
  cancel order <orderId>
  ship order <orderId>
  deliver order <orderId>
  show products
  show orders
  show statistics
  show settings
  save <filename>
  load <filename>
  activate discount percent <0..100>
  help
  exit
Неизвестная команда и неверные аргументы сообщаются разными ошибками."""
