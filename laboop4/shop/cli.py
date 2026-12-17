"""Интерактивный цикл: ввод → цепочка → команда → фасад."""
from __future__ import annotations

import sys

from .facade import ShopFacade
from .formatters import TextFormatter
from .handlers import (
    CommandChain,
    CommandSyntaxError,
    InvalidCommandArguments,
    UnknownCommandError,
)
from .loggers import ConsoleLogger
from .logging_proxy import LoggingProxy


def execute_line(raw: str, facade: ShopFacade, chain: CommandChain) -> str | None:
    stripped = raw.strip()
    if stripped.lower() in {"exit", "quit"}:
        return None
    return chain.execute(stripped, facade)


def repl(facade: ShopFacade | None = None, chain: CommandChain | None = None) -> None:
    if facade is None:
        logger = LoggingProxy(ConsoleLogger(TextFormatter()), TextFormatter())
        facade = ShopFacade.default(logger=logger)
    chain = chain or CommandChain()
    interactive = sys.stdin.isatty()
    print("Магазин и склад — лабораторная №4 (полиморфизм и логирование). Введите help.")
    while True:
        try:
            raw = input("shop> " if interactive else "")
        except EOFError:
            if interactive:
                print()
            break
        try:
            result = execute_line(raw, facade, chain)
        except UnknownCommandError as error:
            print(str(error))
        except InvalidCommandArguments as error:
            print(f"Неверные аргументы: {error}")
        except (CommandSyntaxError, KeyError, ValueError, TypeError, OSError) as error:
            print(f"Ошибка: {error}")
        else:
            if result is None:
                break
            if result:
                print(result)


def main() -> None:
    repl()


if __name__ == "__main__":
    main()
