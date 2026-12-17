"""Проверка сигнатуры, версии, структуры и SHA-256 файла сохранения."""
from __future__ import annotations

import hmac
import json
import string
from typing import TextIO

from .save_format import (
    CHECKSUM_ALGORITHM, FILE_ENCODING, FORMAT_SIGNATURE, FORMAT_VERSION,
    VERSION_PREFIX, compute_checksum, split_save_text,
)


class FileValidationError(ValueError):
    """Файл сохранения не прошёл проверку и не может быть загружен."""


class FileValidator:
    @staticmethod
    def checksum(data: str) -> str:
        return compute_checksum(data)

    @staticmethod
    def _read_text(file_obj: TextIO) -> str:
        position = file_obj.tell()
        try:
            file_obj.seek(0)
            content = file_obj.read()
        finally:
            file_obj.seek(position)
        if isinstance(content, bytes):
            return content.decode(FILE_ENCODING)
        if not isinstance(content, str):
            raise ValueError("Файловый объект должен читать текст")
        return content

    @staticmethod
    def validate_signature(file_obj: TextIO) -> bool:
        try:
            lines = FileValidator._read_text(file_obj).split("\n")
            return bool(lines) and lines[0].rstrip("\r") == FORMAT_SIGNATURE
        except (OSError, UnicodeError, ValueError, TypeError, AttributeError):
            return False

    @staticmethod
    def validate_version(file_obj: TextIO) -> bool:
        try:
            lines = FileValidator._read_text(file_obj).split("\n")
            if len(lines) < 2:
                return False
            line = lines[1].rstrip("\r")
            return line.startswith(VERSION_PREFIX) and int(line[len(VERSION_PREFIX):]) == FORMAT_VERSION
        except (OSError, UnicodeError, ValueError, TypeError, AttributeError):
            return False

    @staticmethod
    def validate_structure(file_obj: TextIO) -> bool:
        try:
            parts = split_save_text(FileValidator._read_text(file_obj))
            if parts.algorithm != CHECKSUM_ALGORITHM or len(parts.checksum) != 64:
                return False
            if any(symbol not in string.hexdigits for symbol in parts.checksum):
                return False
            parsed = json.loads(parts.body)
            if not isinstance(parsed, dict) or type(parsed.get("version")) is not int:
                return False
            required = ("products_data", "warehouse_stock", "orders_data", "active_discounts")
            if not all(isinstance(parsed.get(key), list) for key in required):
                return False
            return isinstance(parsed.get("shop_settings"), dict)
        except (OSError, UnicodeError, ValueError, TypeError, AttributeError):
            return False

    @staticmethod
    def validate_checksum(file_obj: TextIO) -> bool:
        try:
            parts = split_save_text(FileValidator._read_text(file_obj))
            if parts.algorithm != CHECKSUM_ALGORITHM:
                return False
            return hmac.compare_digest(parts.checksum.lower(), compute_checksum(parts.body))
        except (OSError, UnicodeError, ValueError, TypeError, AttributeError):
            return False

    @staticmethod
    def validation_error(filename: str) -> str | None:
        try:
            with open(filename, "r", encoding=FILE_ENCODING, newline="") as file_obj:
                if not FileValidator.validate_signature(file_obj):
                    return f"{filename}: неверная сигнатура {FORMAT_SIGNATURE}"
                if not FileValidator.validate_version(file_obj):
                    return f"{filename}: неподдерживаемая версия формата"
                if not FileValidator.validate_structure(file_obj):
                    return f"{filename}: повреждена структура заголовка или JSON"
                if not FileValidator.validate_checksum(file_obj):
                    return f"{filename}: контрольная сумма SHA-256 не совпадает"
            return None
        except FileNotFoundError:
            return f"{filename}: файл не найден"
        except UnicodeError:
            return f"{filename}: файл не является текстом UTF-8"
        except OSError as error:
            return f"{filename}: ошибка чтения файла ({error})"

    @staticmethod
    def validate(filename: str) -> bool:
        return FileValidator.validation_error(filename) is None

    @staticmethod
    def validate_or_raise(filename: str) -> None:
        error = FileValidator.validation_error(filename)
        if error is not None:
            raise FileValidationError(f"Ошибка валидации: {error}")
