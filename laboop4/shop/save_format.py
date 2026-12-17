"""Константы формата файла сохранения и детерминированная контрольная сумма."""
from __future__ import annotations

import hashlib
from dataclasses import dataclass


FORMAT_SIGNATURE = "SHOP_SAVE_V1"
FORMAT_VERSION = 1
CHECKSUM_ALGORITHM = "sha256"
FILE_ENCODING = "utf-8"
VERSION_PREFIX = "version="
ALGORITHM_PREFIX = "algorithm="
CHECKSUM_PREFIX = "checksum="
BODY_SEPARATOR = "---BODY---"


def compute_checksum(data: str) -> str:
    """Возвращает SHA-256 от UTF-8 байтов строки в шестнадцатеричном виде."""
    if not isinstance(data, str):
        raise TypeError("Контрольная сумма вычисляется только для строки")
    return hashlib.sha256(data.encode(FILE_ENCODING)).hexdigest()


@dataclass(frozen=True)
class SaveFileParts:
    signature: str
    version: int
    algorithm: str
    checksum: str
    body: str


def split_save_text(text: str) -> SaveFileParts:
    """Разбирает заголовок и тело файла, не изменяя тело для проверки SHA-256."""
    if not isinstance(text, str):
        raise TypeError("Содержимое файла должно быть строкой")
    lines = text.split("\n")
    if len(lines) < 6:
        raise ValueError("Файл слишком короткий: отсутствует заголовок или тело")

    signature = lines[0].rstrip("\r")
    version_line = lines[1].rstrip("\r")
    algorithm_line = lines[2].rstrip("\r")
    checksum_line = lines[3].rstrip("\r")
    separator = lines[4].rstrip("\r")

    if separator != BODY_SEPARATOR:
        raise ValueError("Нарушена структура заголовка: нет разделителя ---BODY---")
    if not version_line.startswith(VERSION_PREFIX):
        raise ValueError("Нарушена структура заголовка: нет строки version=")
    if not algorithm_line.startswith(ALGORITHM_PREFIX):
        raise ValueError("Нарушена структура заголовка: нет строки algorithm=")
    if not checksum_line.startswith(CHECKSUM_PREFIX):
        raise ValueError("Нарушена структура заголовка: нет строки checksum=")

    try:
        version = int(version_line[len(VERSION_PREFIX):])
    except ValueError as error:
        raise ValueError("Версия формата должна быть целым числом") from error

    body = "\n".join(lines[5:])
    return SaveFileParts(
        signature=signature,
        version=version,
        algorithm=algorithm_line[len(ALGORITHM_PREFIX):],
        checksum=checksum_line[len(CHECKSUM_PREFIX):],
        body=body,
    )
