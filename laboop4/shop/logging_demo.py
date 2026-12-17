"""Четыре демонстрационных сценария лабораторной работы №4."""
from __future__ import annotations

import json
import os
import tempfile

from .facade import ShopFacade
from .formatters import TextFormatter
from .handlers import CommandChain
from .loggers import ConsoleLogger
from .logging_proxy import LoggingProxy


def _title(text: str) -> None:
    print("\n" + "=" * 72)
    print(text)
    print("=" * 72)


def _run(
    chain: CommandChain,
    facade: ShopFacade,
    line: str,
    *,
    show_result: bool = True,
) -> str | None:
    print(f"\n> {line}")
    try:
        result = chain.execute(line, facade)
    except (KeyError, ValueError, TypeError, OSError) as error:
        print(f"Ожидаемая ошибка: {error}")
        return None
    if show_result and result:
        print(result)
    return result


def _scenario_1(chain: CommandChain, facade: ShopFacade) -> None:
    _title("Сценарий 1. Логирование в консоль в текстовом формате")
    _run(chain, facade, "set_logger console", show_result=False)
    _run(chain, facade, "set_format text", show_result=False)
    _run(chain, facade, "add product Smartphone 100 2")
    _run(chain, facade, "create order 1")
    assert facade.manager.all_orders


def _scenario_2(chain: CommandChain, facade: ShopFacade) -> None:
    _title("Сценарий 2. Логирование в файл в формате JSON")
    _run(chain, facade, "set_logger null", show_result=False)
    _run(chain, facade, 'add product laptop "Laptop" 999.99 5 1400', show_result=False)
    _run(chain, facade, "set_logger file logs.json", show_result=False)
    _run(chain, facade, "set_format json", show_result=False)
    _run(chain, facade, "change price Laptop 850", show_result=False)
    _run(chain, facade, "set_logger console", show_result=False)
    with open("logs.json", encoding="utf-8") as file_obj:
        lines = [line.strip() for line in file_obj if line.strip()]
    print("\nСодержимое logs.json:")
    for line in lines:
        print(line)
    assert len(lines) == 2
    events = [json.loads(line) for line in lines]
    assert [event["source"] for event in events] == ["USER", "PRICE"]


def _scenario_3(chain: CommandChain, facade: ShopFacade) -> None:
    _title("Сценарий 3. Логирование ошибки и отключение логирования")
    order = facade.manager.all_orders[0]
    _run(chain, facade, f"ship order {order.order_id}")
    _run(chain, facade, "set_logger null", show_result=False)
    _run(chain, facade, f"cancel order {order.order_id}", show_result=False)
    _run(chain, facade, "set_logger console", show_result=False)
    _run(chain, facade, "set_format text", show_result=False)
    _run(chain, facade, "status")


def _scenario_4(chain: CommandChain, facade: ShopFacade) -> None:
    _title("Сценарий 4. Переключение форматов на лету")
    _run(chain, facade, "set_format csv", show_result=False)
    _run(chain, facade, "show warehouse", show_result=False)
    _run(chain, facade, "set_format text", show_result=False)
    _run(chain, facade, "show warehouse", show_result=False)


def main() -> None:
    chain = CommandChain()
    with tempfile.TemporaryDirectory(prefix="shop_lab4_") as temp_dir:
        previous = os.getcwd()
        os.chdir(temp_dir)
        try:
            logger = LoggingProxy(ConsoleLogger(TextFormatter()), TextFormatter())
            facade = ShopFacade.default(logger=logger)
            _scenario_1(chain, facade)
            _scenario_2(chain, facade)
            _scenario_3(chain, facade)
            _scenario_4(chain, facade)
            print("\nВсе четыре сценария лабораторной №4 завершены.")
        finally:
            os.chdir(previous)


if __name__ == "__main__":
    main()
