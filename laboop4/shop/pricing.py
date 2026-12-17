"""Управление ценами с логированием старой и новой цены."""
from __future__ import annotations

from .attributes import Price
from .log_event import LogEvent
from .loggers import ILogger
from .products import Product
from .warehouse import Warehouse


class PriceManager:
    def __init__(self, logger: ILogger | None = None) -> None:
        self._logger = logger

    @property
    def logger(self) -> ILogger | None:
        return self._logger

    def set_logger(self, logger: ILogger | None) -> None:
        self._logger = logger

    def change_price(self, warehouse: Warehouse, product_id: str, price: Price) -> Product:
        product = warehouse.find(product_id)
        if product is None:
            raise KeyError(f"Товар с ID {product_id!r} не найден")
        old_price = product.price
        warehouse.change_price(product_id, price)
        if self._logger is not None:
            self._logger.log(
                LogEvent(
                    level="INFO",
                    source="PRICE",
                    message=f"{product.name}: {old_price} -> {price}",
                )
            )
        return product
