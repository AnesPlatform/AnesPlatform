from __future__ import annotations

from typing import Any

from core.errors import ValidationError
from database.base import Repository
from database.schema_registry import SCHEMAS


class GenericDataService:
    def __init__(self, repo: Repository):
        self.repo = repo

    def sheets(self) -> list[str]:
        return list(SCHEMAS.keys())

    def rows(self, sheet: str) -> list[dict[str, Any]]:
        return self.repo.rows(sheet)

    def update(self, sheet: str, key_value: Any, changes: dict[str, Any]) -> None:
        key = SCHEMAS.get(sheet, {}).get("key")
        if not key or str(key).startswith("(") or "/" in str(key):
            raise ValidationError("هذا الجدول لا يملك مفتاحًا منفردًا مؤكدا؛ التعديل العام معطل لحماية البيانات")
        self.repo.update(sheet, key_value, changes)
