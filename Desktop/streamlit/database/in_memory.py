from __future__ import annotations

from copy import deepcopy
from typing import Any

from core.errors import NotFoundError, ValidationError
from database.schema_registry import SCHEMAS
from ui.labels import col as _col, sheet as _sl


class InMemoryRepository:
    def __init__(self, data: dict[str, list[dict[str, Any]]] | None = None,
                 extra_columns: dict[str, list[str]] | None = None, missing_sheets: set[str] | None = None):
        self.data = deepcopy(data or {})
        # أعمدة الترحيل المتاحة (لمحاكاة ورقة بعد تطبيق الترحيل)
        self.extra_columns = {k: list(v) for k, v in (extra_columns or {}).items()}
        self.missing_sheets = set(missing_sheets or ())
        self.read_count = 0

    def has_sheet(self, sheet: str) -> bool:
        return sheet not in self.missing_sheets

    def columns(self, sheet: str) -> list[str]:
        if not self.has_sheet(sheet):
            return []
        cols = list(SCHEMAS.get(sheet, {}).get("logical_headers") or [])
        for c in self.extra_columns.get(sheet, []):
            if c not in cols:
                cols.append(c)
        if not SCHEMAS.get(sheet):
            for r in self.data.get(sheet, []):
                for k in r:
                    if k not in cols and not k.startswith("__"):
                        cols.append(k)
        return cols

    def prefetch(self, sheets: list[str]) -> None:
        return None

    def rows(self, sheet: str, *, refresh: bool = False) -> list[dict[str, Any]]:
        self.read_count += 1
        rows = deepcopy(self.data.get(sheet, []))
        for i, row in enumerate(rows, start=2):
            row.setdefault("__row_number", i)
        return rows

    def _key(self, sheet: str, key_column: str | None) -> str:
        if key_column:
            return key_column
        key = SCHEMAS.get(sheet, {}).get("key")
        if not key or str(key).startswith("(") or "/" in str(key):
            raise ValidationError(f"يلزم تحديد عمود المفتاح لجدول «{_sl(sheet)}»")
        return str(key)

    def get(self, sheet: str, key_value: Any, *, key_column: str | None = None) -> dict[str, Any] | None:
        key = self._key(sheet, key_column)
        return next((r for r in self.rows(sheet) if str(r.get(key, "")) == str(key_value)), None)

    def _allowed(self, sheet: str) -> set[str] | None:
        return set(self.columns(sheet)) if SCHEMAS.get(sheet) else None

    def append(self, sheet: str, data: dict[str, Any]) -> int:
        # مثل Google Sheets: الأعمدة غير الموجودة في الورقة لا تُكتب
        allowed = self._allowed(sheet)
        if allowed is not None:
            data = {k: v for k, v in data.items() if k in allowed}
        self.data.setdefault(sheet, []).append(deepcopy(data))
        return len(self.data[sheet]) + 1

    def update(self, sheet: str, key_value: Any, changes: dict[str, Any], *, key_column: str | None = None) -> None:
        key = self._key(sheet, key_column)
        allowed = self._allowed(sheet)
        if allowed is not None:
            unknown = [k for k in changes if k not in allowed and not k.startswith("__")]
            if unknown:
                raise ValidationError(f"العمود «{unknown[0]}» غير موجود في «{_sl(sheet)}»")
        for row in self.data.setdefault(sheet, []):
            if str(row.get(key, "")) == str(key_value):
                row.update(deepcopy(changes))
                return
        raise NotFoundError(f"لم يتم العثور على {key_value} في «{_sl(sheet)}»")

    def delete(self, sheet: str, key_value: Any, *, key_column: str | None = None) -> None:
        key = self._key(sheet, key_column)
        rows = self.data.setdefault(sheet, [])
        for i, row in enumerate(rows):
            if str(row.get(key, "")) == str(key_value):
                rows.pop(i)
                return
        raise NotFoundError(f"لم يتم العثور على {key_value} في «{_sl(sheet)}»")


    def update_row_number(self, sheet: str, row_number: int, changes: dict[str, Any]) -> None:
        idx = int(row_number) - 2
        rows = self.data.setdefault(sheet, [])
        if idx < 0 or idx >= len(rows):
            raise NotFoundError(f"الصف {row_number} غير موجود في «{_sl(sheet)}»")
        rows[idx].update(deepcopy(changes))

    def clear_cache(self, sheet: str | None = None) -> None:
        return None
