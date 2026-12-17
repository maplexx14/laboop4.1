"""ShopSaver: получение снимка у Originator и запись файла с гарантированным закрытием."""
from __future__ import annotations

from typing import Protocol, runtime_checkable

from .memento import ShopMemento
from .save_format import FILE_ENCODING
from .serialization import build_save_text


@runtime_checkable
class MementoOriginator(Protocol):
    def create_memento(self) -> ShopMemento: ...


class ShopSaver:
    def save(self, system: MementoOriginator, filename: str) -> None:
        if not isinstance(system, MementoOriginator):
            raise TypeError("ShopSaver ожидает объект с методом create_memento()")
        if not isinstance(filename, str) or not filename.strip():
            raise ValueError("Имя файла сохранения должно быть непустой строкой")
        memento = system.create_memento()
        if not isinstance(memento, ShopMemento):
            raise TypeError("create_memento() должен вернуть ShopMemento")
        content = build_save_text(memento)
        with open(filename, "w", encoding=FILE_ENCODING, newline="\n") as file_obj:
            file_obj.write(content)
