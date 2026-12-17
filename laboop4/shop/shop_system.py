"""ShopSystem: Originator паттерна Memento, развивающий ShopFacade."""
from __future__ import annotations

from .facade import ShopFacade
from .memento import ShopMemento


class ShopSystem(ShopFacade):
    """Ядро магазина с методами create_memento(), restore() и notify_observers()."""

    def create_memento(self) -> ShopMemento:
        return super().create_memento()

    def restore(self, memento: ShopMemento) -> None:
        super().restore(memento)

    def notify_observers(self) -> None:
        super().notify_observers()
