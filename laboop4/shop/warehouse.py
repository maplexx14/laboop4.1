from __future__ import annotations

from collections.abc import Iterator

from .attributes import Price, Quantity
from .log_event import LogEvent
from .loggers import ILogger
from .products import Product


class WarehouseFullError(ValueError):
    """Достигнут лимит товарных позиций."""


class DuplicateProductError(ValueError):
    """ID товара уже занят на складе."""


class InsufficientStockError(ValueError):
    """Недостаточно доступного количества для операции."""


class ActiveReservationError(ValueError):
    """Позиция участвует в активном заказе и не может быть удалена или перенесена."""


class Warehouse:
    def __init__(
        self,
        capacity: int,
        name: str = "основной",
        logger: ILogger | None = None,
    ):
        if type(capacity) is not int:
            raise TypeError("Лимит должен быть целым числом")
        if capacity < 0:
            raise ValueError("Лимит должен быть неотрицательным")
        if not isinstance(name, str) or not name.strip():
            raise ValueError("Название склада должно быть непустой строкой")
        self._capacity = capacity
        self._name = name.strip()
        self._products: dict[str, Product] = {}
        self._reserved: dict[str, int] = {}
        self._logger = logger

    @property
    def capacity(self) -> int:
        return self._capacity

    @property
    def name(self) -> str:
        return self._name

    @property
    def logger(self) -> ILogger | None:
        return self._logger

    def set_logger(self, logger: ILogger | None) -> None:
        self._logger = logger

    def _log(self, message: str) -> None:
        if self._logger is not None:
            self._logger.log(
                LogEvent(level="INFO", source="WAREHOUSE", message=message)
            )

    def __len__(self) -> int:
        return len(self._products)

    def __iter__(self) -> Iterator[Product]:
        return iter(self._products.values())

    def __str__(self) -> str:
        items = ", ".join(
            f"{product.name} ({product.quantity.units} шт.)"
            for product in self._products.values()
        )
        contents = items if items else "пусто"
        return f"Склад {self.name} ({len(self)}/{self.capacity}): {contents}"

    def add(self, product: Product):
        if not isinstance(product, Product):
            raise TypeError("На склад можно добавить только товар")
        product_id = product.product_id
        self._check_add(product_id)
        stored = product.clone()
        self._products[product_id] = stored
        self._reserved[product_id] = 0
        self._log(f"{self}: received {stored}, stock={stored.quantity.units}")

    def add_product(self, product: Product):
        self.add(product)

    def find(self, product_id: str) -> Product | None:
        return self._products.get(product_id)

    def remove(self, product_id: str) -> Product:
        self._require_product(product_id)
        self._require_free(product_id, "удалить")
        self._reserved.pop(product_id, None)
        product = self._products.pop(product_id)
        self._log(f"{self}: removed {product}")
        return product

    def remove_product(self, product_id: str) -> Product:
        return self.remove(product_id)

    def clone(self) -> Warehouse:
        new_warehouse = Warehouse(self.capacity, self._name, logger=self._logger)
        for product in self:
            new_warehouse._products[product.product_id] = product.clone()
            new_warehouse._reserved[product.product_id] = self._reserved.get(
                product.product_id, 0
            )
        return new_warehouse

    def transfer_product(self, product_id: str, destination: Warehouse):
        if not isinstance(destination, Warehouse):
            raise TypeError("Склад назначения должен быть объектом Warehouse")

        self._require_product(product_id)
        self._require_free(product_id, "перенести")
        product = self._products[product_id]
        destination._check_add(product_id)
        destination._products[product_id] = product
        destination._reserved[product_id] = 0
        self._reserved.pop(product_id, None)
        del self._products[product_id]
        self._log(f"{self}: moved {product} to {destination}")

    def move_product(self, product_id: str, destination: Warehouse):
        self.transfer_product(product_id, destination)

    def available_quantity(self, product_id: str) -> Quantity:
        product = self._require_product(product_id)
        return Quantity(product.quantity.units - self._reserved.get(product_id, 0))

    def reserved_quantity(self, product_id: str) -> Quantity:
        self._require_product(product_id)
        return Quantity(self._reserved.get(product_id, 0))

    def reserve(self, product_id: str, quantity: Quantity):
        if not isinstance(quantity, Quantity):
            raise TypeError("Резервировать нужно Quantity")
        if quantity.units <= 0:
            raise ValueError("Резерв должен быть положительным")
        available = self.available_quantity(product_id)
        if quantity.units > available.units:
            raise InsufficientStockError(
                f"Товара {product_id} доступно {available.units}, "
                f"а требуется {quantity.units}"
            )
        self._reserved[product_id] = self._reserved.get(product_id, 0) + quantity.units
        product = self._products[product_id]
        self._log(f"{self}: reserved {quantity.units} of {product}")

    def release(self, product_id: str, quantity: Quantity):
        if not isinstance(quantity, Quantity):
            raise TypeError("Освобождать нужно Quantity")
        if quantity.units <= 0:
            raise ValueError("Освобождаемый резерв должен быть положительным")
        reserved = self._reserved.get(product_id, 0)
        if quantity.units > reserved:
            raise ValueError(
                f"Нельзя освободить {quantity.units} шт. товара {product_id}: "
                f"зарезервировано {reserved}"
            )
        self._reserved[product_id] = reserved - quantity.units
        product = self._products[product_id]
        self._log(f"{self}: released {quantity.units} of {product}")

    def commit_reservation(self, product_id: str, quantity: Quantity):
        """Списывает физический остаток и снимает ровно тот же резерв."""
        product = self._require_product(product_id)
        if not isinstance(quantity, Quantity):
            raise TypeError("Списывать нужно Quantity")
        reserved = self._reserved.get(product_id, 0)
        if quantity.units <= 0 or quantity.units > reserved:
            raise ValueError(
                f"Нельзя списать {quantity.units} шт. товара {product_id}: "
                f"зарезервировано {reserved}"
            )
        if product.quantity.units < quantity.units:
            raise InsufficientStockError(
                f"Физического остатка товара {product_id} недостаточно для списания"
            )
        product.adjust_quantity(-quantity.units)
        self._reserved[product_id] = reserved - quantity.units
        self._log(f"{self}: shipped {quantity.units} of {product}")

    def change_price(self, product_id: str, price: Price):
        product = self._require_product(product_id)
        if not isinstance(price, Price):
            raise TypeError("Цена должна быть объектом Price")
        product.change_price(price)

    def adjust_quantity(self, product_id: str, delta: int):
        product = self._require_product(product_id)
        if type(delta) is not int:
            raise TypeError("Изменение остатка должно быть целым числом")
        new_quantity = product.quantity.units + delta
        reserved = self._reserved.get(product_id, 0)
        if new_quantity < 0:
            raise ValueError("Остаток не может быть отрицательным")
        if new_quantity < reserved:
            raise ActiveReservationError(
                f"Нельзя уменьшить остаток {product_id} до {new_quantity}: "
                f"зарезервировано {reserved}"
            )
        product.adjust_quantity(delta)
        self._log(
            f"{self}: stock of {product} changed to {product.quantity.units}"
        )

    def _require_product(self, product_id: str) -> Product:
        product = self._products.get(product_id)
        if product is None:
            raise KeyError(f"Товар с ID {product_id!r} не найден")
        return product

    def _require_free(self, product_id: str, action: str):
        reserved = self._reserved.get(product_id, 0)
        if reserved:
            raise ActiveReservationError(
                f"Нельзя {action} товар {product_id}: активно зарезервировано {reserved} шт."
            )

    def _check_add(self, product_id: str):
        if product_id in self._products:
            raise DuplicateProductError(f"Товар с ID {product_id!r} уже есть на складе")
        if len(self) >= self._capacity:
            raise WarehouseFullError(f"Склад заполнен (лимит {self._capacity})")
