"""Преобразование живой модели магазина в ShopMemento и обратно."""
from __future__ import annotations

from collections import Counter
from dataclasses import replace

from .attributes import Price, Quantity, Weight
from .delivery import (
    CourierDelivery, Delivery, DeliveryProxy, FixedDelivery, PickupDelivery,
    PostalDelivery, default_delivery_strategies,
)
from .discounts import Calculation, DiscountStrategy
from .manager import OrderManager
from .mediator import ShopMediator
from .memento import (
    CalculationData, DeliveryData, DiscountData, OrderData, OrderItemData,
    ProductData, ShopMemento, ShopSettingsData, WarehouseStockData,
)
from .orders import Order, OrderLine, OrderStatus
from .products import (
    Bread, Jacket, Laptop, Milk, ProductSpec, Smartphone, TShirt,
    reserve_existing_product_id,
)
from .save_format import FORMAT_VERSION, compute_checksum
from .serialization import (
    discount_from_strategy, discount_to_strategy, serialize_memento,
)
from .warehouse import Warehouse


PRODUCT_CLASSES = {
    "smartphone": Smartphone,
    "laptop": Laptop,
    "tshirt": TShirt,
    "jacket": Jacket,
    "milk": Milk,
    "bread": Bread,
}


def _delivery_to_data(key: str, delivery: Delivery) -> DeliveryData:
    if isinstance(delivery, DeliveryProxy):
        delivery = delivery.wrapped
    if not isinstance(delivery, FixedDelivery):
        raise ValueError(
            f"Доставка {key!r} ({type(delivery).__name__}) не поддерживает сохранение"
        )
    if isinstance(delivery, CourierDelivery):
        delivery_type = "courier"
    elif isinstance(delivery, PickupDelivery):
        delivery_type = "pickup"
    elif isinstance(delivery, PostalDelivery):
        delivery_type = "postal"
    else:
        delivery_type = "fixed"
    return DeliveryData(
        key=key,
        type=delivery_type,
        name=delivery.name,
        cost=delivery.cost.kopecks,
        estimated_time=delivery.estimated_time,
        max_grams=delivery.max_grams,
        regions=tuple(sorted(delivery.regions)),
        tariff_version=delivery.tariff_version,
    )


def _same_fixed_delivery(delivery: FixedDelivery, data: DeliveryData) -> bool:
    return (
        delivery.name == data.name
        and delivery.cost.kopecks == data.cost
        and delivery.estimated_time == data.estimated_time
        and delivery.max_grams == data.max_grams
        and delivery.regions == frozenset(data.regions)
        and delivery.tariff_version == data.tariff_version
    )


def _delivery_from_data(data: DeliveryData) -> Delivery:
    built_in = {
        "courier": CourierDelivery,
        "pickup": PickupDelivery,
        "postal": PostalDelivery,
    }.get(data.type)
    if built_in is not None:
        delivery = built_in()
        if not _same_fixed_delivery(delivery, data):
            raise ValueError(f"Параметры встроенной доставки {data.key!r} повреждены")
        return delivery
    if data.type == "fixed":
        return FixedDelivery(
            data.name, Price(data.cost), data.estimated_time, data.max_grams,
            frozenset(data.regions), data.tariff_version,
        )
    raise ValueError(f"Неизвестный тип доставки: {data.type!r}")


def _delivery_key(mediator: ShopMediator, delivery: Delivery | None) -> str:
    if delivery is None:
        return ""
    raw = delivery.wrapped if isinstance(delivery, DeliveryProxy) else delivery
    for key, candidate in mediator.delivery_strategies.items():
        if candidate is raw or candidate == raw:
            return key
    raise ValueError("Заказ использует доставку, отсутствующую в магазине")


def _product_data(product) -> ProductData:
    return ProductData(
        id=product.product_id,
        name=product.name,
        category=product.category.name,
        price=product.price.kopecks,
        weight=product.weight.grams,
        manufacturer=product.manufacturer,
        base_characteristics=tuple(product.base_characteristics),
        kind=type(product).__name__.lower(),
    )


def _order_data(mediator: ShopMediator, order: Order) -> OrderData:
    items = tuple(
        OrderItemData(
            product_id=line.product_id,
            quantity=line.quantity.units,
            price_at_order=line.unit_price.kopecks,
            name=line.name,
            unit_weight=line.unit_weight.grams,
        )
        for line in order.lines
    )
    discounts = tuple(discount_from_strategy(item) for item in order.discounts)
    payment = None
    if order.payment is not None:
        payment = CalculationData(
            goods=order.payment.goods.kopecks,
            delivery=order.payment.delivery.kopecks,
            cashback=order.payment.cashback.kopecks,
            gifts=tuple(order.payment.gifts),
        )
    return OrderData(
        id=order.order_id,
        customer=order.client_id,
        items=items,
        status=order.status.value,
        delivery_type=_delivery_key(mediator, order.delivery),
        applied_discounts=discounts,
        created_at=order.created_at,
        region=order.region,
        reservation_active=order.reservation_active,
        payment=payment,
    )


def capture_memento(mediator: ShopMediator) -> ShopMemento:
    """Создаёт независимый неизменяемый снимок текущего состояния."""
    if not isinstance(mediator, ShopMediator):
        raise TypeError("Ожидается ShopMediator")

    products: list[ProductData] = []
    stock: list[WarehouseStockData] = []
    for warehouse_id, warehouse in mediator.warehouses.items():
        for product in warehouse:
            products.append(_product_data(product))
            stock.append(WarehouseStockData(
                warehouse_id=warehouse_id,
                product_id=product.product_id,
                quantity=product.quantity.units,
                reserved_quantity=warehouse.reserved_quantity(product.product_id).units,
            ))

    orders = tuple(_order_data(mediator, order) for order in mediator.manager.all_orders)
    active_names = set(mediator.active_discount_names)
    discounts = tuple(
        discount_from_strategy(strategy, key=key, is_active=key in active_names)
        for key, strategy in mediator.discount_strategies.items()
    )
    deliveries = tuple(
        _delivery_to_data(key, delivery)
        for key, delivery in mediator.delivery_strategies.items()
    )
    warehouses = mediator.warehouses
    settings = ShopSettingsData(
        max_active_orders=mediator.manager.max_active_per_client,
        warehouse_load_limit=max((warehouse.capacity for warehouse in warehouses.values()), default=0),
        default_delivery_type=mediator.default_delivery_type,
        region=mediator.region,
        vat_rate=mediator.vat_rate,
        warehouse_capacities=tuple(
            (name, warehouse.capacity) for name, warehouse in warehouses.items()
        ),
        deliveries=deliveries,
    )
    memento = ShopMemento(
        products_data=tuple(products),
        warehouse_stock=tuple(stock),
        orders_data=orders,
        active_discounts=discounts,
        shop_settings=settings,
        version=FORMAT_VERSION,
    )
    checksum = compute_checksum(serialize_memento(memento))
    return replace(memento, checksum=checksum)


def _restore_deliveries(settings: ShopSettingsData) -> dict[str, Delivery]:
    deliveries: dict[str, Delivery] = {}
    for data in settings.deliveries:
        if data.key in deliveries:
            raise ValueError(f"Дублирующийся ключ доставки {data.key!r}")
        deliveries[data.key] = _delivery_from_data(data)
    if not deliveries:
        deliveries = default_delivery_strategies()
    if settings.default_delivery_type not in deliveries:
        raise ValueError("Доставка по умолчанию отсутствует в списке способов доставки")
    return deliveries


def _restore_discounts(memento: ShopMemento) -> tuple[dict[str, DiscountStrategy], tuple[str, ...]]:
    discounts: dict[str, DiscountStrategy] = {}
    active: list[str] = []
    for data in memento.active_discounts:
        if not data.key or data.key in discounts:
            raise ValueError(f"Некорректный или дублирующийся ключ акции {data.key!r}")
        discounts[data.key] = discount_to_strategy(data)
        if data.is_active:
            active.append(data.key)
    return discounts, tuple(active)


def _restore_warehouses(memento: ShopMemento) -> tuple[dict[str, Warehouse], dict[str, ProductData]]:
    settings = memento.shop_settings
    capacities: dict[str, int] = {}
    for name, capacity in settings.warehouse_capacities:
        if name in capacities:
            raise ValueError(f"Дублирующееся имя склада {name!r}")
        capacities[name] = capacity
    stock_warehouses = list(dict.fromkeys(item.warehouse_id for item in memento.warehouse_stock))
    if not capacities:
        names = stock_warehouses or ["main"]
        capacities = {name: settings.warehouse_load_limit for name in names}
    missing_warehouses = set(stock_warehouses) - set(capacities)
    if missing_warehouses:
        raise ValueError(f"Неизвестные склады в остатках: {sorted(missing_warehouses)}")

    warehouses = {
        name: Warehouse(capacity, name)
        for name, capacity in capacities.items()
    }
    products_by_id: dict[str, ProductData] = {}
    for data in memento.products_data:
        if data.id in products_by_id:
            raise ValueError(f"Дублирующийся ID товара {data.id!r}")
        if data.kind not in PRODUCT_CLASSES:
            raise ValueError(f"Неизвестный вид товара {data.kind!r}")
        products_by_id[data.id] = data

    placed: set[str] = set()
    for item in memento.warehouse_stock:
        if item.product_id in placed:
            raise ValueError(f"Товар {item.product_id!r} указан на нескольких складах")
        data = products_by_id.get(item.product_id)
        if data is None:
            raise ValueError(f"Остаток ссылается на отсутствующий товар {item.product_id!r}")
        product_class = PRODUCT_CLASSES[data.kind]
        spec = ProductSpec(
            name=data.name,
            price=Price(data.price),
            quantity=Quantity(item.quantity),
            weight=Weight(data.weight),
            manufacturer=data.manufacturer,
            base_characteristics=tuple(data.base_characteristics),
        )
        product = product_class(spec, product_id=data.id)
        if product.category.name != data.category:
            raise ValueError(f"Категория товара {data.id!r} не совпадает с его видом")
        reserve_existing_product_id(data.id)
        warehouses[item.warehouse_id].restore_product(product, item.reserved_quantity)
        placed.add(item.product_id)
    unplaced = set(products_by_id) - placed
    if unplaced:
        raise ValueError(f"Товары отсутствуют на складах: {sorted(unplaced)}")
    return warehouses, products_by_id


def _restore_orders(memento: ShopMemento, mediator: ShopMediator,
                    products_by_id: dict[str, ProductData]) -> None:
    orders: list[Order] = []
    payments: dict[str, tuple[str, int, int]] = {}
    refunds: set[str] = set()
    seen_ids: set[str] = set()
    for data in memento.orders_data:
        if data.id in seen_ids:
            raise ValueError(f"Дублирующийся ID заказа {data.id!r}")
        seen_ids.add(data.id)
        if data.status in {"paid", "shipped", "delivered"} and data.payment is None:
            raise ValueError(f"У оплаченного заказа {data.id!r} отсутствует расчёт оплаты")
        lines: list[OrderLine] = []
        for item in data.items:
            product = products_by_id.get(item.product_id)
            name = item.name or (product.name if product else item.product_id)
            unit_weight = item.unit_weight or (product.weight if product else 0)
            lines.append(OrderLine(
                item.product_id, name, Quantity(item.quantity),
                Price(item.price_at_order), Weight(unit_weight),
            ))
        applied = tuple(discount_to_strategy(item) for item in data.applied_discounts)
        delivery = mediator.make_delivery_proxy(data.delivery_type) if data.delivery_type else None
        payment = None
        if data.payment is not None:
            payment = Calculation(
                Price(data.payment.goods),
                Price(data.payment.delivery),
                Price(data.payment.cashback),
                tuple(data.payment.gifts),
            )
        status = OrderStatus(data.status)
        order = Order.from_state(
            order_id=data.id,
            client_id=data.customer,
            region=data.region,
            status=status,
            lines=tuple(lines),
            discounts=applied,
            delivery=delivery,
            payment=payment,
            reservation_active=data.reservation_active,
            created_at=data.created_at,
        )
        orders.append(order)
        if data.payment is not None:
            total = data.payment.goods + data.payment.delivery
            payments[data.id] = (data.customer, total, data.payment.cashback)
            if status == OrderStatus.CANCELLED:
                refunds.add(data.id)
    expected_reserved: Counter[str] = Counter()
    for order in orders:
        if order.reservation_active:
            for line in order.lines:
                expected_reserved[line.product_id] += line.quantity.units
    actual_reserved: Counter[str] = Counter()
    for warehouse in mediator.warehouses.values():
        for product in warehouse:
            reserved = warehouse.reserved_quantity(product.product_id).units
            if reserved:
                actual_reserved[product.product_id] += reserved
    if actual_reserved != expected_reserved:
        raise ValueError("Резервы склада не соответствуют активным заказам")
    mediator.manager.restore_state(
        tuple(orders), payments, refunds, memento.shop_settings.max_active_orders
    )


def build_mediator(memento: ShopMemento, *,
                   delivery_event_sink=None) -> ShopMediator:
    """Полностью проверяет снимок и только затем возвращает новый ShopMediator."""
    if not isinstance(memento, ShopMemento):
        raise TypeError("Ожидается ShopMemento")
    if memento.version != FORMAT_VERSION:
        raise ValueError(f"Неподдерживаемая версия снимка: {memento.version}")
    actual_checksum = compute_checksum(serialize_memento(memento))
    if memento.checksum and memento.checksum.lower() != actual_checksum:
        raise ValueError("Контрольная сумма снимка не соответствует данным")

    settings = memento.shop_settings
    deliveries = _restore_deliveries(settings)
    discounts, active = _restore_discounts(memento)
    warehouses, products_by_id = _restore_warehouses(memento)
    manager = OrderManager(settings.max_active_orders)
    mediator = ShopMediator(
        warehouses,
        manager,
        deliveries,
        discounts,
        delivery_event_sink,
        active_discounts=active,
        default_delivery_type=settings.default_delivery_type,
        region=settings.region,
        vat_rate=settings.vat_rate,
    )
    _restore_orders(memento, mediator, products_by_id)
    return mediator
