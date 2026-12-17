"""Неизменяемый снимок полного состояния магазина и DTO его категорий."""
from __future__ import annotations

from dataclasses import dataclass

from .save_format import FORMAT_VERSION


@dataclass(frozen=True)
class ProductData:
    id: str
    name: str
    category: str
    price: int
    weight: int
    manufacturer: str = "Не указан"
    base_characteristics: tuple[tuple[str, str], ...] = ()
    kind: str = ""


@dataclass(frozen=True)
class WarehouseStockData:
    warehouse_id: str
    product_id: str
    quantity: int
    reserved_quantity: int = 0


@dataclass(frozen=True)
class OrderItemData:
    product_id: str
    quantity: int
    price_at_order: int
    name: str = ""
    unit_weight: int = 0


@dataclass(frozen=True)
class CalculationData:
    goods: int
    delivery: int
    cashback: int = 0
    gifts: tuple[str, ...] = ()


@dataclass(frozen=True)
class DiscountData:
    type: str
    percent: int | None = None
    cashback_rate: int | None = None
    is_active: bool = True
    valid_until: str | None = None
    key: str = ""
    gift_name: str | None = None


@dataclass(frozen=True)
class OrderData:
    id: str
    customer: str
    items: tuple[OrderItemData, ...]
    status: str
    delivery_type: str
    applied_discounts: tuple[DiscountData, ...] = ()
    created_at: str = ""
    region: str = "Санкт-Петербург"
    reservation_active: bool = False
    payment: CalculationData | None = None


@dataclass(frozen=True)
class DeliveryData:
    key: str
    type: str
    name: str
    cost: int
    estimated_time: str
    max_grams: int | None
    regions: tuple[str, ...]
    tariff_version: int = 1


@dataclass(frozen=True)
class ShopSettingsData:
    max_active_orders: int
    warehouse_load_limit: int
    default_delivery_type: str
    region: str
    vat_rate: int
    warehouse_capacities: tuple[tuple[str, int], ...] = ()
    deliveries: tuple[DeliveryData, ...] = ()


@dataclass(frozen=True)
class ShopMemento:
    """Снимок состояния: после создания не зависит от изменений магазина."""

    products_data: tuple[ProductData, ...]
    warehouse_stock: tuple[WarehouseStockData, ...]
    orders_data: tuple[OrderData, ...]
    active_discounts: tuple[DiscountData, ...]
    shop_settings: ShopSettingsData
    version: int = FORMAT_VERSION
    checksum: str = ""

    def __post_init__(self) -> None:
        collections = {
            "products_data": (self.products_data, ProductData),
            "warehouse_stock": (self.warehouse_stock, WarehouseStockData),
            "orders_data": (self.orders_data, OrderData),
            "active_discounts": (self.active_discounts, DiscountData),
        }
        for field_name, (value, expected_type) in collections.items():
            if not isinstance(value, tuple) or not all(
                isinstance(item, expected_type) for item in value
            ):
                raise TypeError(f"{field_name} должен быть tuple объектов {expected_type.__name__}")
        if not isinstance(self.shop_settings, ShopSettingsData):
            raise TypeError("shop_settings должен быть ShopSettingsData")
        if type(self.version) is not int or self.version <= 0:
            raise ValueError("Версия снимка должна быть положительным целым")
        if not isinstance(self.checksum, str):
            raise TypeError("Контрольная сумма должна быть строкой")

    def get_products_data(self) -> tuple[ProductData, ...]:
        return self.products_data

    def get_warehouse_stock(self) -> tuple[WarehouseStockData, ...]:
        return self.warehouse_stock

    def get_orders_data(self) -> tuple[OrderData, ...]:
        return self.orders_data

    def get_active_discounts(self) -> tuple[DiscountData, ...]:
        return self.active_discounts

    def get_shop_settings(self) -> ShopSettingsData:
        return self.shop_settings

    def get_version(self) -> int:
        return self.version

    def get_checksum(self) -> str:
        return self.checksum
