"""ShopLoader: проверка файла, чтение снимка и отмена загрузки при любой ошибке."""
from __future__ import annotations

import hmac

from .file_validator import FileValidationError, FileValidator
from .memento import ShopMemento
from .save_format import FILE_ENCODING, compute_checksum, split_save_text
from .serialization import deserialize_memento


class ShopLoader:
    def load(self, filename: str) -> ShopMemento:
        if not isinstance(filename, str) or not filename.strip():
            raise ValueError("Имя файла сохранения должно быть непустой строкой")
        if not FileValidator.validate(filename):
            FileValidator.validate_or_raise(filename)
        with open(filename, "r", encoding=FILE_ENCODING, newline="") as file_obj:
            text = file_obj.read()
        parts = split_save_text(text)
        if not hmac.compare_digest(parts.checksum.lower(), compute_checksum(parts.body)):
            raise FileValidationError("Ошибка валидации: контрольная сумма изменилась при чтении")
        return deserialize_memento(
            parts.body,
            checksum=parts.checksum,
            header_version=parts.version,
        )
