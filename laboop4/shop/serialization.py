"""Явная JSON-сериализация DTO снимка и проверкой типов при чтении."""
from __future__ import annotations

import json
from typing import Any

from .discounts import Cashback, DiscountStrategy, FreeDelivery, Gift, PercentageDiscount
from .memento import (
    CalculationData,
    DeliveryData,
    DiscountData,
    OrderData,
    OrderItemData,
    ProductData,
    ShopMemento,
    ShopSettingsData,
    WarehouseStockData,
)
from .save_format import (
    ALGORITHM_PREFIX,
    BODY_SEPARATOR,
    CHECKSUM_ALGORITHM,
    CHECKSUM_PREFIX,
    FORMAT_SIGNATURE,
    FORMAT_VERSION,
    VERSION_PREFIX,
    compute_checksum,
)


DISCOUNT_TYPES = frozenset({"percentage", "cashback", "free_delivery", "gift"})
DELIVERY_TYPES = frozenset({"courier", "pickup", "postal", "fixed"})
ORDER_STATUSES = frozenset({"pending", "paid", "shipped", "delivered", "cancelled"})


def _check_keys(raw: Any, required: set[str], path: str, optional: set[str] | None = None) -> dict:
    if not isinstance(raw, dict):
        raise ValueError(f"{path}: ожидается JSON-объект")
    allowed = required | (optional or set())
    missing = required - set(raw)
    extra = set(raw) - allowed
    if missing:
        raise ValueError(f"{path}: отсутствуют поля {sorted(missing)}")
    if extra:
        raise ValueError(f"{path}: неизвестные поля {sorted(extra)}")
    return raw


def _int(value: Any, path: str, minimum: int | None = None, maximum: int | None = None) -> int:
    if type(value) is not int:
        raise ValueError(f"{path}: ожидается целое число")
    if minimum is not None and value < minimum:
        raise ValueError(f"{path}: значение меньше {minimum}")
    if maximum is not None and value > maximum:
        raise ValueError(f"{path}: значение больше {maximum}")
    return value


def _optional_int(value: Any, path: str, minimum: int | None = None,
                  maximum: int | None = None) -> int | None:
    if value is None:
        return None
    return _int(value, path, minimum, maximum)


def _str(value: Any, path: str, *, nonempty: bool = False) -> str:
    if not isinstance(value, str) or (nonempty and not value.strip()):
        raise ValueError(f"{path}: ожидается непустая строка" if nonempty else f"{path}: ожидается строка")
    return value


def _bool(value: Any, path: str) -> bool:
    if type(value) is not bool:
        raise ValueError(f"{path}: ожидается логическое значение")
    return value


def _list(value: Any, path: str) -> list:
    if not isinstance(value, list):
        raise ValueError(f"{path}: ожидается массив")
    return value


def product_to_dict(data: ProductData) -> dict:
    return {
        "id": data.id,
        "name": data.name,
        "category": data.category,
        "price": data.price,
        "weight": data.weight,
        "manufacturer": data.manufacturer,
        "base_characteristics": [[key, value] for key, value in data.base_characteristics],
        "kind": data.kind,
    }


def product_from_dict(raw: Any, path: str = "product") -> ProductData:
    raw = _check_keys(raw, {"id", "name", "category", "price", "weight",
                            "manufacturer", "base_characteristics", "kind"}, path)
    characteristics = []
    for index, pair in enumerate(_list(raw["base_characteristics"], f"{path}.base_characteristics")):
        pair = _list(pair, f"{path}.base_characteristics[{index}]")
        if len(pair) != 2:
            raise ValueError(f"{path}.base_characteristics[{index}]: нужна пара строк")
        characteristics.append((_str(pair[0], f"{path}.characteristic.key", nonempty=True),
                                _str(pair[1], f"{path}.characteristic.value")))
    return ProductData(
        id=_str(raw["id"], f"{path}.id", nonempty=True),
        name=_str(raw["name"], f"{path}.name", nonempty=True),
        category=_str(raw["category"], f"{path}.category", nonempty=True),
        price=_int(raw["price"], f"{path}.price", minimum=0),
        weight=_int(raw["weight"], f"{path}.weight", minimum=0),
        manufacturer=_str(raw["manufacturer"], f"{path}.manufacturer", nonempty=True),
        base_characteristics=tuple(characteristics),
        kind=_str(raw["kind"], f"{path}.kind", nonempty=True),
    )


def warehouse_stock_to_dict(data: WarehouseStockData) -> dict:
    return {
        "warehouse_id": data.warehouse_id,
        "product_id": data.product_id,
        "quantity": data.quantity,
        "reserved_quantity": data.reserved_quantity,
    }


def warehouse_stock_from_dict(raw: Any, path: str = "stock") -> WarehouseStockData:
    raw = _check_keys(raw, {"warehouse_id", "product_id", "quantity", "reserved_quantity"}, path)
    quantity = _int(raw["quantity"], f"{path}.quantity", minimum=0)
    reserved = _int(raw["reserved_quantity"], f"{path}.reserved_quantity", minimum=0)
    if reserved > quantity:
        raise ValueError(f"{path}: резерв больше остатка")
    return WarehouseStockData(
        warehouse_id=_str(raw["warehouse_id"], f"{path}.warehouse_id", nonempty=True),
        product_id=_str(raw["product_id"], f"{path}.product_id", nonempty=True),
        quantity=quantity,
        reserved_quantity=reserved,
    )


def order_item_to_dict(data: OrderItemData) -> dict:
    return {
        "product_id": data.product_id,
        "quantity": data.quantity,
        "price_at_order": data.price_at_order,
        "name": data.name,
        "unit_weight": data.unit_weight,
    }


def order_item_from_dict(raw: Any, path: str = "item") -> OrderItemData:
    raw = _check_keys(raw, {"product_id", "quantity", "price_at_order", "name", "unit_weight"}, path)
    return OrderItemData(
        product_id=_str(raw["product_id"], f"{path}.product_id", nonempty=True),
        quantity=_int(raw["quantity"], f"{path}.quantity", minimum=1),
        price_at_order=_int(raw["price_at_order"], f"{path}.price_at_order", minimum=0),
        name=_str(raw["name"], f"{path}.name"),
        unit_weight=_int(raw["unit_weight"], f"{path}.unit_weight", minimum=0),
    )


def calculation_to_dict(data: CalculationData) -> dict:
    return {
        "goods": data.goods,
        "delivery": data.delivery,
        "cashback": data.cashback,
        "gifts": list(data.gifts),
    }


def calculation_from_dict(raw: Any, path: str = "payment") -> CalculationData:
    raw = _check_keys(raw, {"goods", "delivery", "cashback", "gifts"}, path)
    gifts = tuple(_str(item, f"{path}.gifts[{index}]", nonempty=True)
                  for index, item in enumerate(_list(raw["gifts"], f"{path}.gifts")))
    return CalculationData(
        goods=_int(raw["goods"], f"{path}.goods", minimum=0),
        delivery=_int(raw["delivery"], f"{path}.delivery", minimum=0),
        cashback=_int(raw["cashback"], f"{path}.cashback", minimum=0),
        gifts=gifts,
    )


def discount_to_dict(data: DiscountData) -> dict:
    return {
        "key": data.key,
        "type": data.type,
        "percent": data.percent,
        "cashback_rate": data.cashback_rate,
        "is_active": data.is_active,
        "valid_until": data.valid_until,
        "gift_name": data.gift_name,
    }


def discount_from_dict(raw: Any, path: str = "discount") -> DiscountData:
    raw = _check_keys(raw, {"key", "type", "percent", "cashback_rate", "is_active",
                            "valid_until", "gift_name"}, path)
    discount_type = _str(raw["type"], f"{path}.type", nonempty=True)
    if discount_type not in DISCOUNT_TYPES:
        raise ValueError(f"{path}.type: неизвестный тип акции {discount_type!r}")
    percent = _optional_int(raw["percent"], f"{path}.percent", 0, 100)
    cashback_rate = _optional_int(raw["cashback_rate"], f"{path}.cashback_rate", 0, 100)
    if discount_type == "percentage" and percent is None:
        raise ValueError(f"{path}: для percentage нужен percent")
    if discount_type == "cashback" and cashback_rate is None:
        raise ValueError(f"{path}: для cashback нужен cashback_rate")
    gift_name = raw["gift_name"]
    if gift_name is not None:
        gift_name = _str(gift_name, f"{path}.gift_name", nonempty=True)
    if discount_type == "gift" and gift_name is None:
        raise ValueError(f"{path}: для gift нужен gift_name")
    valid_until = raw["valid_until"]
    if valid_until is not None:
        valid_until = _str(valid_until, f"{path}.valid_until")
    return DiscountData(
        type=discount_type,
        percent=percent,
        cashback_rate=cashback_rate,
        is_active=_bool(raw["is_active"], f"{path}.is_active"),
        valid_until=valid_until,
        key=_str(raw["key"], f"{path}.key"),
        gift_name=gift_name,
    )


def order_to_dict(data: OrderData) -> dict:
    return {
        "id": data.id,
        "customer": data.customer,
        "items": [order_item_to_dict(item) for item in data.items],
        "status": data.status,
        "delivery_type": data.delivery_type,
        "applied_discounts": [discount_to_dict(discount) for discount in data.applied_discounts],
        "created_at": data.created_at,
        "region": data.region,
        "reservation_active": data.reservation_active,
        "payment": calculation_to_dict(data.payment) if data.payment is not None else None,
    }


def order_from_dict(raw: Any, path: str = "order") -> OrderData:
    raw = _check_keys(raw, {"id", "customer", "items", "status", "delivery_type",
                            "applied_discounts", "created_at", "region",
                            "reservation_active", "payment"}, path)
    items = tuple(order_item_from_dict(item, f"{path}.items[{index}]")
                  for index, item in enumerate(_list(raw["items"], f"{path}.items")))
    discounts = tuple(discount_from_dict(item, f"{path}.applied_discounts[{index}]")
                      for index, item in enumerate(_list(raw["applied_discounts"],
                                                         f"{path}.applied_discounts")))
    status = _str(raw["status"], f"{path}.status", nonempty=True)
    if status not in ORDER_STATUSES:
        raise ValueError(f"{path}.status: неизвестный статус {status!r}")
    payment_raw = raw["payment"]
    payment = None if payment_raw is None else calculation_from_dict(payment_raw, f"{path}.payment")
    return OrderData(
        id=_str(raw["id"], f"{path}.id", nonempty=True),
        customer=_str(raw["customer"], f"{path}.customer", nonempty=True),
        items=items,
        status=status,
        delivery_type=_str(raw["delivery_type"], f"{path}.delivery_type"),
        applied_discounts=discounts,
        created_at=_str(raw["created_at"], f"{path}.created_at", nonempty=True),
        region=_str(raw["region"], f"{path}.region", nonempty=True),
        reservation_active=_bool(raw["reservation_active"], f"{path}.reservation_active"),
        payment=payment,
    )


def delivery_to_dict(data: DeliveryData) -> dict:
    return {
        "key": data.key,
        "type": data.type,
        "name": data.name,
        "cost": data.cost,
        "estimated_time": data.estimated_time,
        "max_grams": data.max_grams,
        "regions": list(data.regions),
        "tariff_version": data.tariff_version,
    }


def delivery_from_dict(raw: Any, path: str = "delivery") -> DeliveryData:
    raw = _check_keys(raw, {"key", "type", "name", "cost", "estimated_time",
                            "max_grams", "regions", "tariff_version"}, path)
    delivery_type = _str(raw["type"], f"{path}.type", nonempty=True)
    if delivery_type not in DELIVERY_TYPES:
        raise ValueError(f"{path}.type: неизвестный тип доставки {delivery_type!r}")
    regions = tuple(_str(item, f"{path}.regions[{index}]", nonempty=True)
                    for index, item in enumerate(_list(raw["regions"], f"{path}.regions")))
    if not regions:
        raise ValueError(f"{path}.regions: нужен хотя бы один регион")
    return DeliveryData(
        key=_str(raw["key"], f"{path}.key", nonempty=True),
        type=delivery_type,
        name=_str(raw["name"], f"{path}.name", nonempty=True),
        cost=_int(raw["cost"], f"{path}.cost", minimum=0),
        estimated_time=_str(raw["estimated_time"], f"{path}.estimated_time", nonempty=True),
        max_grams=_optional_int(raw["max_grams"], f"{path}.max_grams", 0),
        regions=regions,
        tariff_version=_int(raw["tariff_version"], f"{path}.tariff_version", minimum=1),
    )


def settings_to_dict(data: ShopSettingsData) -> dict:
    return {
        "max_active_orders": data.max_active_orders,
        "warehouse_load_limit": data.warehouse_load_limit,
        "default_delivery_type": data.default_delivery_type,
        "region": data.region,
        "vat_rate": data.vat_rate,
        "warehouse_capacities": [
            {"warehouse_id": name, "capacity": capacity}
            for name, capacity in data.warehouse_capacities
        ],
        "deliveries": [delivery_to_dict(delivery) for delivery in data.deliveries],
    }


def settings_from_dict(raw: Any, path: str = "shop_settings") -> ShopSettingsData:
    raw = _check_keys(raw, {"max_active_orders", "warehouse_load_limit",
                            "default_delivery_type", "region", "vat_rate",
                            "warehouse_capacities", "deliveries"}, path)
    capacities = []
    for index, entry in enumerate(_list(raw["warehouse_capacities"],
                                        f"{path}.warehouse_capacities")):
        entry_path = f"{path}.warehouse_capacities[{index}]"
        entry = _check_keys(entry, {"warehouse_id", "capacity"}, entry_path)
        capacities.append((_str(entry["warehouse_id"], f"{entry_path}.warehouse_id", nonempty=True),
                           _int(entry["capacity"], f"{entry_path}.capacity", minimum=0)))
    deliveries = tuple(delivery_from_dict(item, f"{path}.deliveries[{index}]")
                       for index, item in enumerate(_list(raw["deliveries"], f"{path}.deliveries")))
    return ShopSettingsData(
        max_active_orders=_int(raw["max_active_orders"], f"{path}.max_active_orders", minimum=1),
        warehouse_load_limit=_int(raw["warehouse_load_limit"], f"{path}.warehouse_load_limit", minimum=0),
        default_delivery_type=_str(raw["default_delivery_type"],
                                   f"{path}.default_delivery_type", nonempty=True),
        region=_str(raw["region"], f"{path}.region", nonempty=True),
        vat_rate=_int(raw["vat_rate"], f"{path}.vat_rate", 0, 100),
        warehouse_capacities=tuple(capacities),
        deliveries=deliveries,
    )


def memento_to_dict(memento: ShopMemento) -> dict:
    if not isinstance(memento, ShopMemento):
        raise TypeError("Ожидается ShopMemento")
    return {
        "version": memento.version,
        "products_data": [product_to_dict(item) for item in memento.products_data],
        "warehouse_stock": [warehouse_stock_to_dict(item) for item in memento.warehouse_stock],
        "orders_data": [order_to_dict(item) for item in memento.orders_data],
        "active_discounts": [discount_to_dict(item) for item in memento.active_discounts],
        "shop_settings": settings_to_dict(memento.shop_settings),
    }


def serialize_memento(memento: ShopMemento) -> str:
    """Канонический JSON: стабильный порядок ключей и отсутствие пробелов."""
    return json.dumps(memento_to_dict(memento), ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False)


def _reject_constant(value: str) -> None:
    raise ValueError(f"Недопустимое число в JSON: {value}")


def _unique_object(pairs: list[tuple[str, Any]]) -> dict:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Дублирующийся ключ JSON: {key!r}")
        result[key] = value
    return result


def _parse_json(body: str) -> dict:
    if not isinstance(body, str) or not body.strip():
        raise ValueError("Тело сохранения пустое")
    try:
        parsed = json.loads(body, parse_constant=_reject_constant,
                            object_pairs_hook=_unique_object)
    except json.JSONDecodeError as error:
        raise ValueError(f"Тело сохранения не является корректным JSON: {error}") from error
    return _check_keys(parsed, {"version", "products_data", "warehouse_stock",
                                "orders_data", "active_discounts", "shop_settings"}, "root")


def memento_from_dict(raw: Any, *, checksum: str = "") -> ShopMemento:
    raw = _check_keys(raw, {"version", "products_data", "warehouse_stock",
                            "orders_data", "active_discounts", "shop_settings"}, "root")
    version = _int(raw["version"], "version", minimum=1)
    if version != FORMAT_VERSION:
        raise ValueError(f"Неподдерживаемая версия формата: {version}")
    products = tuple(product_from_dict(item, f"products_data[{index}]")
                     for index, item in enumerate(_list(raw["products_data"], "products_data")))
    if len({item.id for item in products}) != len(products):
        raise ValueError("В каталоге повторяется ID товара")
    stock = tuple(warehouse_stock_from_dict(item, f"warehouse_stock[{index}]")
                  for index, item in enumerate(_list(raw["warehouse_stock"], "warehouse_stock")))
    orders = tuple(order_from_dict(item, f"orders_data[{index}]")
                   for index, item in enumerate(_list(raw["orders_data"], "orders_data")))
    if len({item.id for item in orders}) != len(orders):
        raise ValueError("В истории повторяется ID заказа")
    discounts = tuple(discount_from_dict(item, f"active_discounts[{index}]")
                      for index, item in enumerate(_list(raw["active_discounts"],
                                                         "active_discounts")))
    if any(not item.key for item in discounts):
        raise ValueError("У акции магазина должен быть ключ")
    if len({item.key for item in discounts}) != len(discounts):
        raise ValueError("Ключи акций магазина повторяются")
    settings = settings_from_dict(raw["shop_settings"])
    return ShopMemento(
        products_data=products,
        warehouse_stock=stock,
        orders_data=orders,
        active_discounts=discounts,
        shop_settings=settings,
        version=version,
        checksum=checksum,
    )


def deserialize_memento(body: str, *, checksum: str = "",
                        header_version: int | None = None) -> ShopMemento:
    memento = memento_from_dict(_parse_json(body), checksum=checksum)
    if header_version is not None and memento.version != header_version:
        raise ValueError("Версия в заголовке не совпадает с версией тела")
    return memento


def build_save_text(memento: ShopMemento) -> str:
    if memento.version != FORMAT_VERSION:
        raise ValueError(f"Поддерживается только версия {FORMAT_VERSION}")
    body = serialize_memento(memento)
    checksum = compute_checksum(body)
    return "\n".join((
        FORMAT_SIGNATURE,
        f"{VERSION_PREFIX}{FORMAT_VERSION}",
        f"{ALGORITHM_PREFIX}{CHECKSUM_ALGORITHM}",
        f"{CHECKSUM_PREFIX}{checksum}",
        BODY_SEPARATOR,
        body,
    ))


def discount_from_strategy(strategy: DiscountStrategy, *, key: str = "",
                           is_active: bool = True,
                           valid_until: str | None = None) -> DiscountData:
    if isinstance(strategy, Cashback):
        return DiscountData(type="cashback", cashback_rate=strategy.percent,
                            is_active=is_active, valid_until=valid_until, key=key)
    if isinstance(strategy, PercentageDiscount):
        return DiscountData(type="percentage", percent=strategy.percent,
                            is_active=is_active, valid_until=valid_until, key=key)
    if isinstance(strategy, FreeDelivery):
        return DiscountData(type="free_delivery", is_active=is_active,
                            valid_until=valid_until, key=key)
    if isinstance(strategy, Gift):
        return DiscountData(type="gift", is_active=is_active, valid_until=valid_until,
                            key=key, gift_name=strategy.name)
    raise ValueError(f"Неподдерживаемый тип акции: {type(strategy).__name__}")


def discount_to_strategy(data: DiscountData) -> DiscountStrategy:
    if not isinstance(data, DiscountData):
        raise TypeError("Ожидается DiscountData")
    if data.type == "percentage":
        if data.percent is None:
            raise ValueError("У процентной акции отсутствует percent")
        return PercentageDiscount(data.percent)
    if data.type == "cashback":
        rate = data.cashback_rate if data.cashback_rate is not None else data.percent
        if rate is None:
            raise ValueError("У cashback отсутствует cashback_rate")
        return Cashback(rate)
    if data.type == "free_delivery":
        return FreeDelivery()
    if data.type == "gift":
        if data.gift_name is None:
            raise ValueError("У подарка отсутствует gift_name")
        return Gift(data.gift_name)
    raise ValueError(f"Неизвестный тип акции: {data.type!r}")
