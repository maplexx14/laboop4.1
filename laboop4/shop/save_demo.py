"""Пять демонстрационных сценариев сериализации и восстановления магазина."""
from __future__ import annotations

import os
import tempfile

from .attributes import Price
from .handlers import CommandChain
from .logging_proxy import LogRecord
from .shop_system import ShopSystem


def _title(text: str) -> None:
    print("\n" + "=" * 72)
    print(text)
    print("=" * 72)


def _run(chain: CommandChain, system: ShopSystem, command: str) -> str:
    print(f"\n> {command}")
    result = chain.execute(command, system)
    print(result)
    return result


def _find_product_id(system: ShopSystem, name: str) -> str:
    for warehouse in system.warehouses.values():
        for product in warehouse:
            if product.name == name:
                return product.product_id
    raise AssertionError(f"Товар {name!r} не найден")


def _log(record: LogRecord) -> None:
    print(f"  LoggingProxy {record}")


def _scenario_1(system: ShopSystem, chain: CommandChain) -> str:
    _title("Сценарий 1. Сохранение текущего состояния")
    _run(chain, system, 'add product smartphone "iPhone 15" 100000 5 200')
    product_id = _find_product_id(system, "iPhone 15")
    _run(chain, system, f'create order "Иван" {product_id}:1 courier')
    _run(chain, system, "save shop1.sav")
    assert os.path.exists("shop1.sav")
    return product_id


def _scenario_2(chain: CommandChain) -> ShopSystem:
    _title("Сценарий 2. Загрузка сохранённого состояния в новый магазин")
    loaded = ShopSystem.default(log_sink=_log)
    _run(chain, loaded, "load shop1.sav")
    products = _run(chain, loaded, "show products")
    orders = _run(chain, loaded, "show orders")
    assert "iPhone 15" in products and "Иван" in orders
    print("\nПроверка: каталог, склад и заказ восстановлены с прежними ID.")
    return loaded


def _scenario_3(chain: CommandChain, system: ShopSystem) -> None:
    _title("Сценарий 3. Загрузка повреждённого файла")
    with open("shop1.sav", "r", encoding="utf-8", newline="") as file_obj:
        text = file_obj.read()
    with open("shop1.sav", "w", encoding="utf-8", newline="\n") as file_obj:
        file_obj.write(text.replace('"name":"iPhone 15"', '"name":"iPhone 16"', 1))
    before = system.create_memento()
    print("\n> load shop1.sav")
    try:
        chain.execute("load shop1.sav", system)
    except ValueError as error:
        print(f"Ожидаемая ошибка валидации: {error}")
    else:
        raise AssertionError("Повреждённый файл не должен загружаться")
    assert system.create_memento() == before
    print("Рабочее состояние не изменилось: частичной загрузки нет.")


def _scenario_4(chain: CommandChain, system: ShopSystem, product_id: str) -> None:
    _title("Сценарий 4. Сохранение во время работы и продолжение без перезапуска")
    _run(chain, system, "save mid.sav")
    _run(chain, system, f"price {product_id} 90000")
    changed = system.warehouses["main"].find(product_id)
    assert changed is not None and changed.price == Price(90_000_00)
    _run(chain, system, "load mid.sav")
    restored = system.warehouses["main"].find(product_id)
    assert restored is not None and restored.price == Price(100_000_00)
    _run(chain, system, "show products")
    print("\nПроверка: цена после загрузки снова 100000 руб., работа продолжается.")


def _scenario_5(chain: CommandChain, system: ShopSystem, product_id: str) -> None:
    _title("Сценарий 5. Сохранение и восстановление активных скидок")
    _run(chain, system, "activate discount percent 10")
    _run(
        chain, system,
        f'create order "Промо" {product_id}:1 pickup --discount sale10',
    )
    assert "sale10" in system.mediator.active_discount_names
    order_id = system.manager.all_orders[-1].order_id
    _run(chain, system, f"pay order {order_id}")
    _run(chain, system, "save promo.sav")
    _run(chain, system, "load promo.sav")
    statistics = _run(chain, system, "show statistics")
    restored_order = system.manager.find(order_id)
    assert restored_order is not None
    assert "sale10" in system.mediator.active_discount_names
    assert len(restored_order.discounts) == 1
    print("\nПроверка: активная акция sale10 и применённая скидка заказа сохранены.")
    print("Заказ после загрузки:", system.format_order(restored_order).splitlines()[0])
    print("Статистика после загрузки:", statistics)


def main() -> None:
    chain = CommandChain()
    with tempfile.TemporaryDirectory(prefix="shop_lab4_") as temp_dir:
        previous = os.getcwd()
        os.chdir(temp_dir)
        try:
            system = ShopSystem.default(log_sink=_log)
            product_id = _scenario_1(system, chain)
            loaded = _scenario_2(chain)
            _scenario_3(chain, loaded)
            _scenario_4(chain, loaded, product_id)
            _scenario_5(chain, loaded, product_id)
            print("\nВсе пять сценариев лабораторной №4 завершены.")
        finally:
            os.chdir(previous)


if __name__ == "__main__":
    main()
