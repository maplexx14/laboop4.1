# Магазин и склад — лабораторная работа №4

**Тема:** полиморфизм и подсистема логирования интернет-магазина.
**Паттерны:** «Адаптер» (`TextFormatter`, `JsonFormatter`, `CsvFormatter`) и
«Прокси» (`LoggingProxy`).
**Язык:** Python 3.10+ (проверено на Python 3.11.6), только стандартная библиотека.

Работа развивает проект лабораторных №1–3: сохранены `Product` с иерархией видов,
`Price`/`Quantity`/`Weight`, `Warehouse`, `Order`/`OrderLine`, `OrderManager`,
акции, `DeliveryProxy`, `ShopFacade`, `ShopMediator`, Command и Chain of
Responsibility. Все прежние тесты №1–3 продолжают проходить.

## Запуск и проверка

Из папки `laboop4`:

```powershell
python --version
python -X utf8 -m shop.logging_demo
python -X utf8 -m shop.cli
python -X utf8 -m shop.main
python -X utf8 -m shop.lab1_demo
python -X utf8 -m shop.lab2_demo
python -X utf8 -m shop.integration_demo
python -X utf8 -m unittest discover -s tests -v
```

Ожидаемый результат тестов: `Ran 27 tests ... OK` (17 тестов №1–3 и 10 тестов
подсистемы логирования). Демонстрация `shop.logging_demo` выполняет четыре
сценария и завершается сообщением
`Все четыре сценария лабораторной №4 завершены.`

## Что реализовано

- `LogEvent` с полями `timestamp`, `level`, `source`, `message` и статическим
  методом `get_current_timestamp()`.
- Интерфейсы `ILogger` и `ILogFormatter` на базе `abc.ABC`/`@abstractmethod`.
- Приёмники:
  - `ConsoleLogger` — вывод в стандартный поток;
  - `FileLogger` — запись в файл с заданным именем;
  - `NullLogger` — пустая реализация для отключения логирования.
- Форматтеры-адаптеры:
  - `TextFormatter`: `[2025-04-07 14:23:01] [INFO] [USER] сообщение`;
  - `JsonFormatter`: JSON через `json.dumps`, поэтому кавычки, обратные слэши и
    переводы строк в `source`/`message` корректно экранируются;
  - `CsvFormatter`: `timestamp;level;source;message`, символы `;`, `\r`, `\n`
    заменяются пробелами, строка всегда содержит ровно четыре поля.
- Фабрика `create_formatter("text" | "json" | "csv")` и `FormatterFactory`.
- `LoggingProxy` — реализует `ILogger`, хранит текущий логгер и форматтер,
  переключает их методами `set_logger`, `set_formatter`,
  `set_logger_from_string`, `set_formatter_from_string`.
- Команды цепочки обязанностей `set_logger <console|file <filename>|null>` и
  `set_format <text|json|csv>`.
- Логируются все пять требуемых категорий с источниками:
  - `USER` — команды пользователя;
  - `ORDER` — создание заказов и смена статусов;
  - `PRICE` — изменение цены со старой и новой ценой;
  - `ERROR` — ошибки в `ErrorHandler.report_error`;
  - `WAREHOUSE` — приём, удаление, перемещение, резерв, списание и изменение
    остатка.
- Единое строковое представление `__str__` у `Product`, `Order` и `Warehouse`;
  сообщения журнала используют именно его.

## Безопасная работа с файлами

`FileLogger.log` открывает файл только на время записи:

```python
with open(self._filename, "a", encoding="utf-8", newline="\n") as file_obj:
    file_obj.write(text + "\n")
```

Контекстный менеджер гарантированно закрывает файл и при успешной записи, и при
исключении внутри `write`. `__del__` для закрытия не используется. У
`FileLogger` также есть идемпотентный `close()` и контекстный менеджер
`__enter__`/`__exit__`.

При смене приёмника `LoggingProxy.set_logger` вызывает `close()` у старого
логгера до установки нового. Поэтому при переходе с файла на консоль, `null`
или другой файл прежний `FileLogger` закрывается. `LoggingProxy` форматирует
событие один раз и передаёт готовую строку текущему логгеру; вложенные прокси
не создают вторую запись на одно событие.

## Команды магазина

| Команда | Назначение |
| --- | --- |
| `set_logger console` | Включить вывод в консоль |
| `set_logger file logs.json` | Писать журнал в файл |
| `set_logger null` | Отключить логирование |
| `set_format text\|json\|csv` | Переключить формат на лету |
| `add product <название> <цена> <количество> [масса]` | Добавить товар в компактной форме |
| `add product <вид> \"<название>\" <цена> <количество> <масса> [склад]` | Полная форма №1–3 |
| `change price <id\|название> <цена>` / `price <id> <цена>` | Изменить цену |
| `stock <id> <дельта>` | Изменить остаток |
| `transfer <id> <main\|reserve>` | Переместить товар |
| `remove product <id>` | Удалить товар |
| `create order \"<клиент>\" <id>:<кол-во> ... <courier\|pickup\|postal>` | Полная форма заказа |
| `create order <id\|номер> [количество]` | Компактная форма заказа |
| `pay/cancel/ship/deliver order <id>` | Операции с заказом |
| `show warehouse` / `show products` | Показать склад |
| `show orders` / `status` | Показать заказы и статистику |
| `activate discount percent <0..100>` | Активировать процентную акцию |
| `help`, `exit` | Справка и выход |

## Демонстрационные сценарии

1. Консоль + текст: `set_logger console`, `set_format text`,
   `add product Smartphone 100 2`, `create order 1`.
2. Файл + JSON: `set_logger file logs.json`, `set_format json`,
   `change price Laptop 850`; в файле остаются две JSON-записи с источниками
   `USER` и `PRICE`.
3. Ошибка и отключение: `ship order <id>` для неоплаченного заказа пишет
   `ERROR/ERROR`, затем `set_logger null`, `cancel order <id>` не пишет журнал,
   после `set_logger console` и `status` логирование возобновляется.
4. Переключение форматов: `set_format csv`, `show warehouse`,
   `set_format text`, `show warehouse`.

## Архитектура модулей

| Файл | Ответственность |
| --- | --- |
| `shop/log_event.py` | `LogEvent`, метка времени ISO |
| `shop/formatters.py` | `ILogFormatter`, `TextFormatter`, `JsonFormatter`, `CsvFormatter`, фабрика |
| `shop/loggers.py` | `ILogger`, `ConsoleLogger`, `FileLogger`, `NullLogger` |
| `shop/logging_proxy.py` | `LoggingProxy` и удобный реэкспорт компонентов логирования |
| `shop/error_handler.py` | `ErrorHandler.report_error`, источник `ERROR` |
| `shop/pricing.py` | `PriceManager.change_price`, источник `PRICE` |
| `shop/warehouse.py` | Операции склада и источник `WAREHOUSE` |
| `shop/manager.py` | Заказы, статусы и источник `ORDER` |
| `shop/facade.py` | Интеграция логирования в `ShopFacade` |
| `shop/handlers.py` | Цепочка разбора команд, включая `set_logger`/`set_format` |
| `shop/commands.py` | Объекты команд, включая управление логированием |
| `shop/logging_demo.py` | Четыре демонстрационных сценария |

## Тесты

`tests/test_lab4.py` проверяет:

- структуру `LogEvent` и формат ISO-метки времени;
- экранирование JSON, замену `;` и переводов строк в CSV, ровно четыре поля;
- `TextFormatter`, `JsonFormatter`, `CsvFormatter` и `create_formatter`;
- `ConsoleLogger`, `NullLogger`, `FileLogger` и закрытие файла при исключении;
- переключение логгеров/форматов и закрытие старого файлового логгера;
- отсутствие дублирования через вложенные `LoggingProxy`;
- `ErrorHandler` с уровнем и источником `ERROR`;
- `__str__` у `Product`, `Order`, `Warehouse` и его использование в логах;
- наличие всех пяти категорий источников;
- команды `set_logger`, `set_format` и четыре сценария в компактной форме.
