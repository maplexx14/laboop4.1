import io
import json
import os
import re
import tempfile
import unittest
from unittest.mock import patch

from shop.attributes import Quantity
from shop.error_handler import ErrorHandler
from shop.facade import ShopFacade
from shop.formatters import (
    CsvFormatter,
    JsonFormatter,
    TextFormatter,
    create_formatter,
)
from shop.handlers import CommandChain, InvalidCommandArguments
from shop.log_event import LogEvent
from shop.loggers import ConsoleLogger, FileLogger, ILogger, NullLogger
from shop.logging_proxy import LoggingProxy


class RecordingLogger(ILogger):
    def __init__(self):
        self.entries = []
        self._formatter = TextFormatter()

    @property
    def formatter(self):
        return self._formatter

    def set_formatter(self, formatter):
        self._formatter = formatter

    def log(self, event):
        if isinstance(event, LogEvent):
            event = self._formatter.format(event)
        self.entries.append(event)


class Lab4LoggingTests(unittest.TestCase):
    def test_log_event_fields_and_current_timestamp(self):
        event = LogEvent(level="INFO", source="USER", message="add product")
        self.assertRegex(
            event.timestamp,
            r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}$",
        )
        self.assertEqual((event.level, event.source, event.message),
                         ("INFO", "USER", "add product"))
        fixed = LogEvent("2025-04-07T14:23:01", "warning", "PRICE", "old -> new")
        self.assertEqual(fixed.timestamp, "2025-04-07T14:23:01")
        self.assertEqual(fixed.level, "WARNING")
        positional = LogEvent("USER", "hello", "world")
        self.assertEqual((positional.level, positional.source, positional.message),
                         ("USER", "hello", "world"))
        self.assertTrue(positional.timestamp)

    def test_text_json_csv_formatters_and_factory(self):
        event = LogEvent(
            timestamp="2025-04-07T14:23:01",
            level="INFO",
            source='SO"URCE\\',
            message='a;b\n"c"\\d',
        )
        self.assertEqual(
            TextFormatter().format(event),
            '[2025-04-07 14:23:01] [INFO] [SO"URCE\\] a;b\n"c"\\d',
        )

        json_text = JsonFormatter().format(event)
        parsed = json.loads(json_text)
        self.assertEqual(parsed["source"], 'SO"URCE\\')
        self.assertEqual(parsed["message"], 'a;b\n"c"\\d')
        self.assertEqual(parsed["timestamp"], "2025-04-07T14:23:01")

        csv_text = CsvFormatter().format(event)
        fields = csv_text.split(";")
        self.assertEqual(len(fields), 4)
        self.assertNotIn("\n", csv_text)
        self.assertNotIn("\r", csv_text)
        self.assertEqual(fields[0], "2025-04-07 14:23:01")
        self.assertEqual(fields[1], "INFO")
        self.assertEqual(fields[2], 'SO"URCE\\')
        self.assertEqual(fields[3], 'a b "c"\\d')

        self.assertIsInstance(create_formatter("text"), TextFormatter)
        self.assertIsInstance(create_formatter("json"), JsonFormatter)
        self.assertIsInstance(create_formatter("csv"), CsvFormatter)
        with self.assertRaises(ValueError):
            create_formatter("xml")

    def test_null_console_and_file_loggers(self):
        event = LogEvent(timestamp="2025-04-07T14:23:01", level="INFO",
                         source="USER", message="привет")
        NullLogger().log(event)

        stream = io.StringIO()
        console = ConsoleLogger(TextFormatter(), stream=stream)
        console.log(event)
        self.assertEqual(stream.getvalue().strip(),
                         "[2025-04-07 14:23:01] [INFO] [USER] привет")

        with tempfile.TemporaryDirectory() as temp_dir:
            filename = os.path.join(temp_dir, "app.log")
            with FileLogger(filename, TextFormatter()) as logger:
                logger.log(event)
            with open(filename, encoding="utf-8") as file_obj:
                content = file_obj.read()
            self.assertIn("[USER] привет", content)
            self.assertTrue(logger.closed)

    def test_file_logger_closes_file_on_write_exception(self):
        class ExplodingHandle:
            def __init__(self):
                self.closed = False

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, traceback):
                self.closed = True
                return False

            def write(self, text):
                raise OSError("disk full")

        handle = ExplodingHandle()
        logger = FileLogger("broken.log")
        event = LogEvent(timestamp="2025-04-07T14:23:01", level="INFO",
                         source="USER", message="x")
        with patch("builtins.open", return_value=handle):
            with self.assertRaises(OSError):
                logger.log(event)
        self.assertTrue(handle.closed)

    def test_logging_proxy_switches_logger_and_format_and_closes_old_file(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            filename = os.path.join(temp_dir, "proxy.log")
            file_logger = FileLogger(filename)
            proxy = LoggingProxy(NullLogger(), TextFormatter())
            proxy.set_logger(file_logger)
            proxy.set_formatter(JsonFormatter())
            proxy.log(LogEvent(timestamp="2025-04-07T14:23:01", level="INFO",
                               source="USER", message="one"))
            with open(filename, encoding="utf-8") as file_obj:
                record = json.loads(file_obj.readline())
            self.assertEqual(record["source"], "USER")
            self.assertFalse(file_logger.closed)

            proxy.set_logger(ConsoleLogger(stream=io.StringIO()))
            self.assertTrue(file_logger.closed)
            with self.assertRaises(RuntimeError):
                file_logger.log("должно быть закрыто")

    def test_logging_proxy_from_strings_and_nested_proxies_write_once(self):
        recorder = RecordingLogger()
        inner = LoggingProxy(recorder, JsonFormatter())
        outer = LoggingProxy(inner, JsonFormatter())
        event = LogEvent(timestamp="2025-04-07T14:23:01", level="INFO",
                         source="USER", message="nested")
        outer.log(event)
        self.assertEqual(len(recorder.entries), 1)
        self.assertEqual(json.loads(recorder.entries[0])["message"], "nested")

        proxy = LoggingProxy(ConsoleLogger(stream=io.StringIO()), TextFormatter())
        proxy.set_formatter_from_string("csv")
        proxy.set_logger_from_string("null")
        proxy.log(event)
        self.assertIsInstance(proxy.current_logger, NullLogger)
        self.assertIsInstance(proxy.formatter, CsvFormatter)

    def test_error_handler_uses_error_source_and_level(self):
        recorder = RecordingLogger()
        handler = ErrorHandler(recorder)
        message = handler.report_error(ValueError("boom"), "command")
        self.assertIn("boom", message)
        self.assertIn("[ERROR] [ERROR] command: boom", recorder.entries[-1])

    def test_string_representations_and_five_log_categories(self):
        recorder = RecordingLogger()
        facade = ShopFacade.default(logger=recorder)
        chain = CommandChain()

        chain.execute('add product smartphone "Phone" 100 2 100', facade)
        product = next(iter(facade.warehouses["main"]))
        product_text = str(product)
        self.assertIn("Phone", str(product))
        self.assertIn(str(product.price), str(product))

        order = facade.create_order(
            "Client", ((product.product_id, Quantity(1)),), "pickup"
        )
        order_text = str(order)
        self.assertIn(order.order_id, str(order))
        self.assertIn("PENDING", str(order))
        warehouse_text = str(facade.warehouses["main"])
        self.assertIn("main", warehouse_text)
        self.assertIn("1/20", warehouse_text)
        self.assertIn("2 шт.", warehouse_text)

        chain.execute(f"change price {product.product_id} 90", facade)
        with self.assertRaises(KeyError):
            chain.execute("ship order missing", facade)

        text = "\n".join(recorder.entries)
        for source in ("USER", "ORDER", "PRICE", "WAREHOUSE", "ERROR"):
            self.assertIn(f"[{source}]", text)
        self.assertTrue(any(product_text in entry and "[WAREHOUSE]" in entry
                            for entry in recorder.entries))
        self.assertTrue(any(order_text in entry and "[ORDER]" in entry
                            for entry in recorder.entries))

    def test_compact_commands_and_set_logger_file_format(self):
        recorder = RecordingLogger()
        facade = ShopFacade.default(logger=recorder)
        chain = CommandChain()
        chain.execute("set_format text", facade)
        chain.execute("add product Smartphone 100 2", facade)
        chain.execute("create order 1", facade)
        self.assertEqual(len(facade.manager.all_orders), 1)

        with tempfile.TemporaryDirectory() as temp_dir:
            filename = os.path.join(temp_dir, "logs.json")
            chain.execute("set_logger null", facade)
            chain.execute('add product laptop "Laptop" 999.99 5 1400', facade)
            chain.execute(f"set_logger file {filename}", facade)
            chain.execute("set_format json", facade)
            chain.execute("change price Laptop 850", facade)
            file_logger = facade.logger.current_logger
            self.assertIsInstance(file_logger, FileLogger)
            with open(filename, encoding="utf-8") as file_obj:
                lines = [json.loads(line) for line in file_obj if line.strip()]
            self.assertEqual([line["source"] for line in lines], ["USER", "PRICE"])
            self.assertIn("850", lines[1]["message"])
            chain.execute("set_logger null", facade)
            self.assertTrue(file_logger.closed)

    def test_invalid_logging_commands_are_rejected(self):
        facade = ShopFacade.default(logger=RecordingLogger())
        chain = CommandChain()
        for command in ("set_logger file", "set_format xml", "set_logger unknown"):
            with self.assertRaises(InvalidCommandArguments):
                chain.execute(command, facade)


if __name__ == "__main__":
    unittest.main()
