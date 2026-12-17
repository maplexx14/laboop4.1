"""Mediator: координация склада, заказов, акций и доставки."""
from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterable

from .attributes import Quantity
from .delivery import Delivery, DeliveryEvent, DeliveryProxy, DeliveryUnavailableError
from .discounts import DiscountStrategy
from .manager import OrderManager
from .log_event import LogEvent
from .loggers import ILogger
from .orders import Order, OrderStatus
from .warehouse import InsufficientStockError, Warehouse


class ShopMediator:
    """Единое место координации нескольких подсистем магазина."""

    def __init__(
        self,
        warehouses: dict[str, Warehouse],
        manager: OrderManager,
        deliveries: dict[str, Delivery],
        discounts: dict[str, DiscountStrategy],
        delivery_event_sink: Callable[[DeliveryEvent], None] | None = None,
        *,
        active_discounts: Iterable[str] | None = None,
        default_delivery_type: str | None = None,
        region: str = "Санкт-Петербург",
        vat_rate: int = 20,
        logger: ILogger | None = None,
    ):
        if not warehouses:
            raise ValueError("Нужен хотя бы один склад")
        if not isinstance(manager, OrderManager):
            raise TypeError("Нужен OrderManager")
        if not all(isinstance(warehouse, Warehouse) for warehouse in warehouses.values()):
            raise TypeError("Все склады должны быть Warehouse")
        if not all(isinstance(delivery, Delivery) for delivery in deliveries.values()):
            raise TypeError("Все доставки должны реализовывать Delivery")
        if not all(isinstance(discount, DiscountStrategy) for discount in discounts.values()):
            raise TypeError("Все акции должны реализовывать DiscountStrategy")
        if not isinstance(deliveries, dict) or not deliveries:
            raise ValueError("Нужен хотя бы один способ доставки")
        if default_delivery_type is None:
            default_delivery_type = next(iter(deliveries))
        if default_delivery_type not in deliveries:
            raise KeyError(f"Неизвестная доставка по умолчанию {default_delivery_type!r}")
        if not isinstance(region, str) or not region.strip():
            raise ValueError("Регион магазина не может быть пустым")
        if type(vat_rate) is not int or not 0 <= vat_rate <= 100:
            raise ValueError("Ставка НДС должна быть целым числом от 0 до 100")
        active_keys = set(discounts) if active_discounts is None else set(active_discounts)
        unknown_active = active_keys - set(discounts)
        if unknown_active:
            raise KeyError(f"Неизвестные активные акции: {sorted(unknown_active)}")
        self._warehouses = dict(warehouses)
        self._manager = manager
        self._deliveries = dict(deliveries)
        self._discounts = dict(discounts)
        self._active_discounts = active_keys
        self._default_delivery_type = default_delivery_type
        self._region = region.strip()
        self._vat_rate = vat_rate
        self._delivery_events: list[DeliveryEvent] = []
        self._delivery_event_sink = delivery_event_sink
        self._logger: ILogger | None = None
        if logger is not None:
            self.set_logger(logger)

    @property
    def warehouses(self) -> dict[str, Warehouse]:
        return dict(self._warehouses)

    @property
    def manager(self) -> OrderManager:
        return self._manager

    @property
    def delivery_names(self) -> tuple[str, ...]:
        return tuple(self._deliveries)

    @property
    def discount_names(self) -> tuple[str, ...]:
        return tuple(self._discounts)

    @property
    def active_discount_names(self) -> tuple[str, ...]:
        return tuple(key for key in self._discounts if key in self._active_discounts)

    @property
    def discount_strategies(self) -> dict[str, DiscountStrategy]:
        return dict(self._discounts)

    @property
    def delivery_strategies(self) -> dict[str, Delivery]:
        return dict(self._deliveries)

    @property
    def default_delivery_type(self) -> str:
        return self._default_delivery_type

    @property
    def region(self) -> str:
        return self._region

    @property
    def vat_rate(self) -> int:
        return self._vat_rate

    @property
    def delivery_event_sink(self) -> Callable[[DeliveryEvent], None] | None:
        return self._delivery_event_sink

    @property
    def delivery_events(self) -> tuple[DeliveryEvent, ...]:
        return tuple(self._delivery_events)

    @property
    def logger(self) -> ILogger | None:
        return self._logger

    def set_logger(self, logger: ILogger | None) -> None:
        self._logger = logger
        self._manager.set_logger(logger)
        for warehouse in self._warehouses.values():
            warehouse.set_logger(logger)

    def find_product_location(self, product_id: str) -> tuple[str, Warehouse] | None:
        for name, warehouse in self._warehouses.items():
            if warehouse.find(product_id) is not None:
                return name, warehouse
        return None

    def create_order(
        self,
        client_id: str,
        items: Iterable[tuple[str, Quantity]],
        delivery_name: str,
        region: str = "Санкт-Петербург",
        discount_names: Iterable[str] = (),
    ) -> Order:
        item_list = list(items)
        if not item_list:
            raise ValueError("В заказе нужна хотя бы одна позиция")
        if delivery_name not in self._deliveries:
            raise KeyError(f"Неизвестная доставка {delivery_name!r}")
        discount_keys = list(discount_names)
        for key in discount_keys:
            if key not in self._discounts:
                raise KeyError(f"Неизвестная акция {key!r}")
            if key not in self._active_discounts:
                raise ValueError(f"Акция {key!r} не активна")

        locations: dict[str, tuple[Warehouse, Quantity]] = {}
        totals: Counter[str] = Counter()
        for product_id, quantity in item_list:
            if not isinstance(quantity, Quantity):
                raise TypeError("Количество в заказе должно быть Quantity")
            if quantity.units <= 0:
                raise ValueError("Количество в строке заказа должно быть положительным")
            location = self.find_product_location(product_id)
            if location is None:
                raise KeyError(f"Товар с ID {product_id!r} не найден")
            _, warehouse = location
            product = warehouse.find(product_id)
            assert product is not None
            totals[product_id] += quantity.units
            locations[product_id] = (warehouse, product.quantity)

        for product_id, units in totals.items():
            warehouse, _ = locations[product_id]
            available = warehouse.available_quantity(product_id)
            if units > available.units:
                raise InsufficientStockError(
                    f"Товара {product_id} доступно {available.units}, а требуется {units}"
                )

        order = self._manager.create_draft(client_id, region)
        for product_id, quantity in item_list:
            warehouse, _ = locations[product_id]
            product = warehouse.find(product_id)
            assert product is not None
            order.add_item(product, quantity)

        delivery = self.make_delivery_proxy(delivery_name)
        order.set_delivery(delivery)
        for key in discount_keys:
            order.apply_discount(self._discounts[key])

        reserved: list[tuple[Warehouse, str, Quantity]] = []
        try:
            for product_id, units in totals.items():
                warehouse, _ = locations[product_id]
                quantity = Quantity(units)
                warehouse.reserve(product_id, quantity)
                reserved.append((warehouse, product_id, quantity))
            order.mark_reserved()
            self._manager.register(order)
        except Exception:
            for warehouse, product_id, quantity in reserved:
                warehouse.release(product_id, quantity)
            raise
        return order

    def make_delivery_proxy(self, delivery_name: str) -> DeliveryProxy:
        if delivery_name not in self._deliveries:
            raise KeyError(f"Неизвестная доставка {delivery_name!r}")
        return DeliveryProxy(self._deliveries[delivery_name], self._record_delivery)

    def activate_discount(
        self, key: str, strategy: DiscountStrategy, *, active: bool = True
    ) -> None:
        if not isinstance(key, str) or not key.strip():
            raise ValueError("Ключ акции должен быть непустой строкой")
        if not isinstance(strategy, DiscountStrategy):
            raise TypeError("Нужна стратегия DiscountStrategy")
        self._discounts[key] = strategy
        if active:
            self._active_discounts.add(key)

    def set_discount_active(self, key: str, active: bool) -> None:
        if key not in self._discounts:
            raise KeyError(f"Неизвестная акция {key!r}")
        if type(active) is not bool:
            raise TypeError("Признак активности должен быть bool")
        if active:
            self._active_discounts.add(key)
        else:
            self._active_discounts.discard(key)

    def pay_order(self, order_id: str) -> Order:
        order = self._require_order(order_id)
        if order.status in (OrderStatus.PAID, OrderStatus.SHIPPED, OrderStatus.DELIVERED):
            return order
        if order.status == OrderStatus.CANCELLED:
            raise ValueError("Нельзя оплатить отменённый заказ")
        delivery = order.delivery
        if delivery is None:
            raise ValueError("У заказа не выбрана доставка")
        if not delivery.is_available(order):
            raise DeliveryUnavailableError("Доставка недоступна: оплата отменена")
        order.pay()
        return order

    def cancel_order(self, order_id: str) -> Order:
        order = self._require_order(order_id)
        if order.status == OrderStatus.CANCELLED:
            return order
        if order.status in (OrderStatus.SHIPPED, OrderStatus.DELIVERED):
            raise ValueError("Нельзя отменить отправленный или доставленный заказ")
        self._release_reservation(order)
        order.cancel()
        return order

    def ship_order(self, order_id: str) -> Order:
        order = self._require_order(order_id)
        if order.status in (OrderStatus.SHIPPED, OrderStatus.DELIVERED):
            return order
        if order.status != OrderStatus.PAID:
            raise ValueError("Отправить можно только оплаченный заказ")
        delivery = order.delivery
        if delivery is None:
            raise ValueError("У заказа не выбрана доставка")
        if not delivery.is_available(order):
            raise DeliveryUnavailableError("Доставка недоступна: заказ не отправлен")
        delivery.get_cost(order)

        items = self._reservation_items(order)
        for warehouse, product_id, quantity in items:
            product = warehouse.find(product_id)
            assert product is not None
            if product.quantity.units < quantity.units:
                raise InsufficientStockError(
                    f"Физического остатка товара {product_id} недостаточно для отправки"
                )
        for warehouse, product_id, quantity in items:
            warehouse.commit_reservation(product_id, quantity)
        order.close_reservation()
        order.set_status(OrderStatus.SHIPPED)
        return order

    def deliver_order(self, order_id: str) -> Order:
        order = self._require_order(order_id)
        if order.status == OrderStatus.DELIVERED:
            return order
        order.set_status(OrderStatus.DELIVERED)
        return order

    def statistics(self):
        return self._manager.statistics

    def _require_order(self, order_id: str) -> Order:
        order = self._manager.find(order_id)
        if order is None:
            raise KeyError(f"Заказ с ID {order_id!r} не найден")
        return order

    def _reservation_items(self, order: Order) -> list[tuple[Warehouse, str, Quantity]]:
        totals: Counter[str] = Counter()
        for line in order.lines:
            totals[line.product_id] += line.quantity.units
        items: list[tuple[Warehouse, str, Quantity]] = []
        for product_id, units in totals.items():
            location = self.find_product_location(product_id)
            if location is None:
                raise KeyError(f"Товар с ID {product_id!r} из заказа не найден на складах")
            _, warehouse = location
            items.append((warehouse, product_id, Quantity(units)))
        return items

    def _release_reservation(self, order: Order) -> None:
        if not order.reservation_active:
            return
        for warehouse, product_id, quantity in self._reservation_items(order):
            warehouse.release(product_id, quantity)
        order.close_reservation()

    def _record_delivery(self, event: DeliveryEvent) -> None:
        self._delivery_events.append(event)
        if self._delivery_event_sink is not None:
            self._delivery_event_sink(event)
        if self._logger is not None and event.outcome == "refusal":
            self._logger.log(
                LogEvent(
                    level="ERROR",
                    source="ERROR",
                    message=str(event),
                )
            )
