import copy
import hashlib
import json
import os
import tempfile
import unittest
from dataclasses import FrozenInstanceError

from shop.attributes import Price, Quantity, Weight
from shop.delivery import CourierDelivery, DeliveryProxy, PickupDelivery, PostalDelivery
from shop.discounts import Cashback, PercentageDiscount
from shop.facade import ShopFacade
from shop.file_validator import FileValidationError, FileValidator
from shop.handlers import CommandChain, InvalidCommandArguments
from shop.logging_proxy import CsvFormatter, JsonFormatter, LogRecord, LoggingProxy
from shop.manager import OrderManager
from shop.mediator import ShopMediator
from shop.memento import ShopMemento
from shop.orders import OrderStatus
from shop.save_format import compute_checksum, split_save_text
from shop.serialization import memento_to_dict
from shop.shop_loader import ShopLoader
from shop.shop_saver import ShopSaver
from shop.shop_system import ShopSystem
from shop.warehouse import Warehouse


class Lab4Tests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = os.path.join(self.temp.name, "shop.sav")
        self.system = ShopSystem.default()
        self.chain = CommandChain()

    def add_phone(self, system=None, **kwargs):
        system = system or self.system
        return system.add_product(
            "smartphone", "iPhone 15", Price(100_000_00), Quantity(5), Weight(200),
            manufacturer="Apple", base_characteristics=(("Экран", "6.1"), ("Память", "128 ГБ")),
            **kwargs,
        )

    def write_raw(self, name, text):
        path = os.path.join(self.temp.name, name)
        with open(path, "w", encoding="utf-8", newline="\n") as file_obj:
            file_obj.write(text)
        return path

    def test_memento_contains_all_categories_and_is_independent(self):
        phone = self.add_phone()
        laptop = self.system.add_product(
            "laptop", "Ноутбук", Price(200_000_00), Quantity(1), Weight(1_400),
            warehouse_name="reserve",
        )
        paid = self.system.create_order(
            "Иван", ((phone.product_id, Quantity(2)),), "courier",
            discounts=("sale10", "cashback5"),
        )
        self.system.pay_order(paid.order_id)
        pending = self.system.create_order(
            "Анна", ((laptop.product_id, Quantity(1)),), "pickup"
        )
        self.system.manager.set_limit(3)

        memento = self.system.create_memento()
        self.assertIsInstance(memento, ShopMemento)
        self.assertEqual(len(memento.products_data), 2)
        self.assertEqual(len(memento.warehouse_stock), 2)
        self.assertEqual(len(memento.orders_data), 2)
        self.assertEqual(len(memento.active_discounts), 4)
        self.assertEqual(memento.get_version(), 1)
        self.assertTrue(memento.get_checksum())

        product_data = next(item for item in memento.products_data if item.id == phone.product_id)
        self.assertEqual(product_data.manufacturer, "Apple")
        self.assertEqual(product_data.base_characteristics,
                         (("Экран", "6.1"), ("Память", "128 ГБ")))
        self.assertEqual(product_data.category, "ELECTRONICS")

        stock = {item.product_id: item for item in memento.warehouse_stock}
        self.assertEqual(stock[phone.product_id].warehouse_id, "main")
        self.assertEqual(stock[phone.product_id].quantity, 5)
        self.assertEqual(stock[phone.product_id].reserved_quantity, 2)
        self.assertEqual(stock[laptop.product_id].warehouse_id, "reserve")

        settings = memento.get_shop_settings()
        self.assertEqual(settings.max_active_orders, 3)
        self.assertEqual(settings.default_delivery_type, "courier")
        self.assertEqual(dict(settings.warehouse_capacities)["main"], 20)

        # Изменения живого магазина не меняют уже созданный неизменяемый снимок.
        self.system.change_price(phone.product_id, Price(90_000_00))
        self.system.adjust_quantity(phone.product_id, 1)
        self.system.cancel_order(pending.order_id)
        self.system.manager.set_limit(5)
        self.assertEqual(product_data.price, 100_000_00)
        self.assertEqual(stock[phone.product_id].reserved_quantity, 2)
        self.assertEqual(settings.max_active_orders, 3)

        with self.assertRaises(FrozenInstanceError):
            product_data.name = "Изменено"

        # Глубокая копия вложенного словаря независима от оригинала и снимка.
        body = memento_to_dict(memento)
        body_copy = copy.deepcopy(body)
        original_name = body["products_data"][0]["name"]
        body_copy["products_data"][0]["name"] = "Копия"
        body_copy["shop_settings"]["deliveries"][0]["regions"].append("Копия")
        self.assertEqual(body["products_data"][0]["name"], original_name)
        self.assertEqual(memento.products_data[0].name, original_name)
        self.assertNotIn("Копия", body["shop_settings"]["deliveries"][0]["regions"])

    def test_save_load_commands_restore_full_state_and_ids(self):
        phone = self.add_phone()
        laptop = self.system.add_product(
            "laptop", "Ноутбук", Price(200_000_00), Quantity(1), Weight(1_400),
            warehouse_name="reserve",
        )
        paid = self.system.create_order(
            "Иван", ((phone.product_id, Quantity(2)),), "courier",
            discounts=("sale10", "cashback5"),
        )
        self.system.pay_order(paid.order_id)
        paid_total = paid.payment.total
        pending = self.system.create_order(
            "Анна", ((laptop.product_id, Quantity(1)),), "pickup"
        )
        cancelled = self.system.create_order(
            "Пётр", ((phone.product_id, Quantity(1)),), "postal"
        )
        self.system.cancel_order(cancelled.order_id)
        self.system.change_price(phone.product_id, Price(90_000_00))

        expected_stats = self.system.manager.statistics
        expected_bonus = self.system.manager.bonus_balance("Иван")
        expected_memento = self.system.create_memento()

        save_message = self.chain.execute(f'save "{self.path}"', self.system)
        self.assertIn("сохранено", save_message.lower())
        self.assertTrue(FileValidator.validate(self.path))
        self.assertEqual(self.system.operation_log[-1].source, "SAVE")

        restored_system = ShopSystem.default()
        restored_system.add_product(
            "bread", "Лишний товар", Price(1_00), Quantity(1), Weight(10)
        )
        load_message = self.chain.execute(f'load "{self.path}"', restored_system)
        self.assertIn("загружено", load_message.lower())
        self.assertEqual(restored_system.operation_log[-1].source, "LOAD")
        self.assertEqual(restored_system.create_memento(), expected_memento)

        restored_phone = restored_system.warehouses["main"].find(phone.product_id)
        restored_laptop = restored_system.warehouses["reserve"].find(laptop.product_id)
        self.assertIsNotNone(restored_phone)
        self.assertIsNotNone(restored_laptop)
        self.assertEqual(restored_phone.manufacturer, "Apple")
        self.assertEqual(restored_phone.base_characteristics,
                         (("Экран", "6.1"), ("Память", "128 ГБ")))
        self.assertEqual(restored_phone.price, Price(90_000_00))
        self.assertEqual(restored_system.available_quantity(phone.product_id), Quantity(3))
        self.assertIsNone(restored_system.warehouses["main"].find("F0000"))

        restored_paid = restored_system.manager.find(paid.order_id)
        restored_pending = restored_system.manager.find(pending.order_id)
        self.assertEqual(restored_paid.status, OrderStatus.PAID)
        self.assertEqual(restored_paid.payment.total, paid_total)
        self.assertTrue(restored_paid.reservation_active)
        self.assertIsInstance(restored_paid.delivery, DeliveryProxy)
        self.assertEqual(restored_paid.discounts, (PercentageDiscount(10), Cashback(5)))
        self.assertEqual(restored_paid.created_at, paid.created_at)
        self.assertEqual(restored_pending.status, OrderStatus.PENDING)
        self.assertEqual(restored_pending.client_id, "Анна")
        self.assertEqual(restored_system.manager.find(cancelled.order_id).status,
                         OrderStatus.CANCELLED)
        self.assertEqual(restored_system.manager.statistics, expected_stats)
        self.assertEqual(restored_system.manager.bonus_balance("Иван"), expected_bonus)

        # После восстановления подписка Manager на Order работает: отмена оплаченного заказа
        # возвращает деньги в статистике ровно один раз.
        restored_system.cancel_order(paid.order_id)
        restored_system.cancel_order(paid.order_id)
        stats = restored_system.manager.statistics
        self.assertEqual(stats.refunds, paid_total)
        self.assertEqual(
            stats.turnover,
            Price(expected_stats.turnover.kopecks - paid_total.kopecks),
        )
        self.assertEqual(restored_system.available_quantity(phone.product_id), Quantity(5))

        # Активная акция после загрузки снова доступна для новых заказов.
        new_order = restored_system.create_order(
            "Новый", ((phone.product_id, Quantity(1)),), "courier", discounts=("sale10",)
        )
        self.assertEqual(new_order.calculate().goods, Price(81_000_00))

    def test_load_replaces_current_state_completely(self):
        phone = self.add_phone()
        self.chain.execute(f'save "{self.path}"', self.system)
        self.system.change_price(phone.product_id, Price(1_00))
        self.system.adjust_quantity(phone.product_id, 2)
        extra = self.system.add_product(
            "milk", "Лишнее молоко", Price(80_00), Quantity(1), Weight(900)
        )
        order = self.system.create_order(
            "Временный", ((phone.product_id, Quantity(1)),), "pickup"
        )
        self.system.pay_order(order.order_id)

        self.system.load_shop(self.path)
        self.assertEqual(len(self.system.manager.all_orders), 0)
        self.assertIsNone(self.system.mediator.find_product_location(extra.product_id))
        restored = self.system.warehouses["main"].find(phone.product_id)
        self.assertEqual(restored.price, Price(100_000_00))
        self.assertEqual(restored.quantity, Quantity(5))
        self.assertEqual(self.system.available_quantity(phone.product_id), Quantity(5))

    def test_corrupted_files_are_rejected_and_state_is_unchanged(self):
        phone = self.add_phone()
        order = self.system.create_order(
            "Иван", ((phone.product_id, Quantity(1)),), "courier"
        )
        self.system.save_shop(self.path)
        with open(self.path, "r", encoding="utf-8", newline="") as file_obj:
            valid_text = file_obj.read()
        before = self.system.create_memento()
        notified = []
        self.system.subscribe_state_observer(lambda: notified.append(True))

        body_corrupted = self.write_raw(
            "body.sav", valid_text.replace('"name":"iPhone 15"', '"name":"iPhone 16"', 1)
        )
        version_corrupted = self.write_raw(
            "version.sav", valid_text.replace("version=1", "version=2", 1)
        )
        signature_corrupted = self.write_raw(
            "signature.sav", valid_text.replace("SHOP_SAVE_V1", "SHOP_SAVE_V2", 1)
        )
        truncated = self.write_raw("truncated.sav", valid_text[:120])

        for path in (body_corrupted, version_corrupted, signature_corrupted, truncated):
            self.assertFalse(FileValidator.validate(path), path)
            with self.assertRaises(FileValidationError):
                self.system.load_shop(path)
            self.assertEqual(self.system.create_memento(), before)
        self.assertEqual(notified, [])

        # Даже при корректной SHA-256 неверный тип поля отвергается до замены модели.
        parts = split_save_text(valid_text)
        raw = json.loads(parts.body)
        raw["products_data"][0]["price"] = "не число"
        bad_body = json.dumps(raw, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        bad_but_signed = self.write_raw(
            "bad_type.sav",
            "\n".join((
                "SHOP_SAVE_V1", "version=1", "algorithm=sha256",
                f"checksum={compute_checksum(bad_body)}", "---BODY---", bad_body,
            )),
        )
        self.assertTrue(FileValidator.validate(bad_but_signed))
        with self.assertRaises(ValueError):
            self.system.load_shop(bad_but_signed)
        self.assertEqual(self.system.create_memento(), before)
        self.assertEqual(notified, [])

        # После ошибки загрузки файловые дескрипторы закрыты: файл можно удалить в Windows.
        for path in (body_corrupted, version_corrupted, bad_but_signed, self.path):
            os.remove(path)
        self.assertEqual(order.order_id, self.system.manager.all_orders[0].order_id)

    def test_validator_checks_header_signature_version_structure_and_sha256(self):
        self.add_phone()
        self.system.save_shop(self.path)
        with open(self.path, "r", encoding="utf-8", newline="") as file_obj:
            lines = file_obj.read().split("\n")
            self.assertTrue(FileValidator.validate_signature(file_obj))
            self.assertTrue(FileValidator.validate_version(file_obj))
            self.assertTrue(FileValidator.validate_structure(file_obj))
            self.assertTrue(FileValidator.validate_checksum(file_obj))
        self.assertEqual(lines[0], "SHOP_SAVE_V1")
        self.assertEqual(lines[1], "version=1")
        self.assertEqual(lines[2], "algorithm=sha256")
        self.assertEqual(lines[4], "---BODY---")
        self.assertEqual(FileValidator.checksum("abc"), hashlib.sha256(b"abc").hexdigest())

    def test_observer_and_order_links_are_restored_once(self):
        phone = self.add_phone()
        paid = self.system.create_order(
            "Оплата", ((phone.product_id, Quantity(2)),), "courier"
        )
        self.system.pay_order(paid.order_id)
        paid_total = paid.payment.total
        memento = self.system.create_memento()
        self.assertTrue(memento.checksum)

        restored = ShopSystem.default()
        calls = []
        restored.subscribe_state_observer(lambda: calls.append("restored"))
        restored.restore(memento)
        restored.restore(memento)
        self.assertEqual(calls, ["restored", "restored"])

        restored_order = restored.manager.find(paid.order_id)
        self.assertEqual(len(restored_order._observers), 1)
        restored.cancel_order(paid.order_id)
        restored.cancel_order(paid.order_id)
        stats = restored.manager.statistics
        self.assertEqual(stats.gross, paid_total)
        self.assertEqual(stats.refunds, paid_total)
        self.assertEqual(stats.turnover, Price(0))
        self.assertEqual(restored.available_quantity(phone.product_id), Quantity(5))

    def test_settings_delivery_and_active_discounts_roundtrip(self):
        deliveries = {
            "courier": CourierDelivery(),
            "pickup": PickupDelivery(),
            "postal": PostalDelivery(),
        }
        discounts = {
            "sale10": PercentageDiscount(10),
            "cashback5": Cashback(5),
        }
        mediator = ShopMediator(
            {"main": Warehouse(7), "reserve": Warehouse(4)},
            OrderManager(3),
            deliveries,
            discounts,
            default_delivery_type="postal",
            region="Москва",
            vat_rate=10,
            active_discounts=("sale10",),
        )
        system = ShopSystem(mediator)
        phone = self.add_phone(system)
        system.save_shop(self.path)
        loaded = ShopSystem.default()
        loaded.load_shop(self.path)

        self.assertEqual(loaded.warehouses["main"].capacity, 7)
        self.assertEqual(loaded.warehouses["reserve"].capacity, 4)
        self.assertEqual(loaded.manager.max_active_per_client, 3)
        self.assertEqual(loaded.mediator.default_delivery_type, "postal")
        self.assertEqual(loaded.mediator.region, "Москва")
        self.assertEqual(loaded.mediator.vat_rate, 10)
        self.assertEqual(loaded.mediator.active_discount_names, ("sale10",))
        with self.assertRaises(ValueError):
            loaded.create_order("Неактивная", ((phone.product_id, Quantity(1)),),
                                "courier", discounts=("cashback5",))
        order = loaded.create_order(
            "Активная", ((phone.product_id, Quantity(1)),), "courier",
            discounts=("sale10",),
        )
        self.assertEqual(order.calculate().goods, Price(90_000_00))

    def test_activate_discount_command_and_command_errors(self):
        result = self.chain.execute("activate discount percent 10", self.system)
        self.assertIn("sale10", result)
        self.assertIn("sale10", self.system.mediator.active_discount_names)
        self.chain.execute("activate discount percent 15", self.system)
        self.assertIn("percent15", self.system.mediator.active_discount_names)

        for bad in ("save", "load", "activate discount percent 101",
                    "activate discount fixed 10"):
            with self.assertRaises(InvalidCommandArguments):
                self.chain.execute(bad, self.system)

    def test_failed_validation_never_partially_replaces_live_model(self):
        phone = self.add_phone()
        self.system.create_order("Иван", ((phone.product_id, Quantity(1)),), "courier")
        self.system.save_shop(self.path)
        before = self.system.create_memento()
        with open(self.path, "r", encoding="utf-8", newline="") as file_obj:
            text = file_obj.read()
        broken = self.write_raw("broken.sav", text.replace('"orders_data":[', '"orders_data":["x"', 1))
        with self.assertRaises(ValueError):
            ShopLoader().load(broken)
        with self.assertRaises(ValueError):
            self.system.load_shop(broken)
        self.assertEqual(self.system.create_memento(), before)

    def test_save_and_load_operation_log_has_one_record_per_call(self):
        self.add_phone()
        before = len(self.system.operation_log)
        self.system.save_shop(self.path)
        save_records = self.system.operation_log[before:]
        self.assertEqual(len(save_records), 1)
        self.assertEqual(len(self.system.operation_log), before + 1)
        self.assertEqual(sum(r.source == "SAVE" for r in save_records), 1)

        restored = ShopSystem.default()
        restored.load_shop(self.path)
        load_records = restored.operation_log
        self.assertEqual(len(load_records), 1)
        self.assertEqual(sum(r.source == "LOAD" for r in load_records), 1)

        # Вложенные прокси не должны дублировать одно логическое событие.
        records = []
        inner = LoggingProxy(ShopSaver(), "SAVE", records.append)
        outer = LoggingProxy(inner, "SAVE", records.append)
        outer.save(restored, self.path)
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0].source, "SAVE")

    def test_json_and_csv_formatters_escape_special_characters(self):
        record = LogRecord(
            source='src;"\\',
            operation="save",
            outcome="ok",
            message='a;b\n"c"',
        )
        payload = json.loads(JsonFormatter().format(record))
        self.assertEqual(payload["source"], record.source)
        self.assertEqual(payload["message"], 'a;b\n"c"')

        csv_line = CsvFormatter().format(record)
        fields = csv_line.split(";")
        self.assertEqual(len(fields), 4)
        self.assertNotIn("\n", csv_line)
        self.assertNotIn("\r", csv_line)
        self.assertEqual(fields[3], 'a b "c"')

    def test_product_order_warehouse_string_representations_and_logging(self):
        product = self.add_phone()
        warehouse = self.system.warehouses["main"]
        order = self.system.create_order(
            "Иван", ((product.product_id, Quantity(1)),), "courier"
        )
        self.assertIn(product.name, str(product))
        self.assertIn(str(product.price), str(product))
        self.assertIn(order.order_id, str(order))
        self.assertIn(order.status.value, str(order))
        self.assertIn("main", str(warehouse))
        self.assertIn(str(len(warehouse)), str(warehouse))

        class Target:
            def echo(self, value):
                return value

        records = []
        proxy = LoggingProxy(Target(), "CHECK", records.append)
        for value in (product, order, warehouse):
            proxy.echo(value)
            self.assertIn(str(value), records[-1].message)


if __name__ == "__main__":
    unittest.main()
