from __future__ import annotations

from copy import deepcopy
import re
from typing import Any

import gspread
from gspread.cell import Cell
from google.oauth2.service_account import Credentials
from tenacity import retry, stop_after_attempt, wait_random_exponential, retry_if_exception_type

from config.settings import SPREADSHEET_URL
from core.errors import ConfigurationError, NotFoundError, ValidationError
from database.schema_registry import SCHEMAS
from ui.labels import col as _col, sheet as _sl

SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive",
]

# One Google service account is treated as one user by Sheets quota accounting.
# Keep retries sparse so a transient 429 does not create a retry storm.
_GOOGLE_RETRY = dict(
    stop=stop_after_attempt(5),
    wait=wait_random_exponential(multiplier=1, max=30),
    retry=retry_if_exception_type((gspread.exceptions.APIError, ConnectionError, TimeoutError)),
    reraise=True,
)


class GoogleSheetsRepository:
    """Google Sheets CRUD optimized for the Sheets API per-user quota.

    Design goals:
    - one read per worksheet only when data is actually needed;
    - no full-sheet read before append/update;
    - no per-cell read before an update;
    - keep an in-process cache and update it after writes;
    - preserve the physical Google Sheet structure unchanged.
    """

    def __init__(self, credentials_info: dict[str, Any], spreadsheet_url: str = SPREADSHEET_URL):
        if not credentials_info:
            raise ConfigurationError("بيانات حساب خدمة جوجل غير موجودة في ملف الإعدادات السرية")
        credentials_info = dict(credentials_info)
        if "private_key" in credentials_info:
            credentials_info["private_key"] = str(credentials_info["private_key"]).replace("\\n", "\n")
        creds = Credentials.from_service_account_info(credentials_info, scopes=SCOPES)
        self.client = gspread.authorize(creds)
        self.spreadsheet = self.client.open_by_url(spreadsheet_url)
        self._ws: dict[str, gspread.Worksheet] = {}
        self._cache: dict[str, list[dict[str, Any]]] = {}
        self._logical_header_cache: dict[str, list[str]] = {}

    def _worksheet(self, sheet: str) -> gspread.Worksheet:
        if sheet not in self._ws:
            self._ws[sheet] = self.spreadsheet.worksheet(sheet)
        return self._ws[sheet]

    def _headers(self, sheet: str, values: list[list[Any]]) -> tuple[list[str], list[str]]:
        physical = [str(x).strip() for x in (values[0] if values else [])]
        configured = SCHEMAS.get(sheet, {})
        cfg_phys = configured.get("physical_headers") or []
        cfg_logical = configured.get("logical_headers") or []
        if physical and len(physical) == len(cfg_phys):
            return physical, list(cfg_logical)
        # أعمدة أضيفت لاحقًا عبر ترحيل معتمد: نحافظ على معالجة الرأس المكرر ونضيف الجديد بعده
        if cfg_phys and len(physical) > len(cfg_phys) and physical[:len(cfg_phys)] == cfg_phys:
            return physical, list(cfg_logical) + physical[len(cfg_phys):]
        seen: dict[str, int] = {}
        logical: list[str] = []
        for i, header in enumerate(physical):
            name = header or f"Column_{i+1}"
            count = seen.get(name, 0) + 1
            seen[name] = count
            logical.append(name if count == 1 else f"{name}__{count}")
        return physical, logical

    @retry(**_GOOGLE_RETRY)
    def _read_header_row(self, sheet: str) -> list[str]:
        return [str(x).strip() for x in self._worksheet(sheet).row_values(1)]

    def _logical_headers(self, sheet: str) -> list[str]:
        """Return logical headers without reading the sheet when schema is known."""
        if sheet in self._logical_header_cache:
            return list(self._logical_header_cache[sheet])

        # قراءة صف العناوين مرة واحدة لكل ورقة في عمر العملية (لاكتشاف أعمدة الترحيل)،
        # ثم تبقى في الذاكرة. لا تُقرأ قبل كل إضافة.
        physical = self._read_header_row(sheet)
        _physical, logical = self._headers(sheet, [physical])
        if not logical:
            raise ValidationError(f"الجدول «{_sl(sheet)}» لا يحتوي صف عناوين")
        self._logical_header_cache[sheet] = logical
        return list(logical)

    @retry(**_GOOGLE_RETRY)
    def rows(self, sheet: str, *, refresh: bool = False) -> list[dict[str, Any]]:
        if not refresh and sheet in self._cache:
            return deepcopy(self._cache[sheet])

        ws = self._worksheet(sheet)
        values = ws.get_all_values()
        if not values:
            self._cache[sheet] = []
            return []

        _physical, logical = self._headers(sheet, values)
        self._logical_header_cache[sheet] = list(logical)
        records: list[dict[str, Any]] = []
        for row_number, row in enumerate(values[1:], start=2):
            padded = list(row) + [""] * max(0, len(logical) - len(row))
            if not any(str(v).strip() for v in padded):
                continue
            rec = {logical[i]: padded[i] if i < len(padded) else "" for i in range(len(logical))}
            rec["__row_number"] = row_number
            records.append(rec)
        self._cache[sheet] = records
        return deepcopy(records)

    def _key_column(self, sheet: str, key_column: str | None = None) -> str:
        if key_column:
            return key_column
        configured = SCHEMAS.get(sheet, {}).get("key")
        if not configured or str(configured).startswith("(") or "/" in str(configured):
            raise ValidationError(f"يلزم تحديد عمود المفتاح صراحة لجدول «{_sl(sheet)}»")
        return str(configured)

    def get(self, sheet: str, key_value: Any, *, key_column: str | None = None) -> dict[str, Any] | None:
        key = self._key_column(sheet, key_column)
        wanted = str(key_value)
        for row in self.rows(sheet):
            if str(row.get(key, "")) == wanted:
                return row
        return None

    def _column_map(self, sheet: str) -> dict[str, int]:
        return {name: i + 1 for i, name in enumerate(self._logical_headers(sheet))}

    @staticmethod
    def _row_from_append_response(response: Any) -> int:
        """Extract appended row number from Sheets ValuesAppendResponse when available."""
        if not isinstance(response, dict):
            return -1
        updated_range = str((response.get("updates") or {}).get("updatedRange") or "")
        # Examples: 'Sheet 1'!A12:Z12  or  Sheet1!A12:Z12
        m = re.search(r"![A-Z]+(\d+)(?::[A-Z]+\d+)?$", updated_range)
        return int(m.group(1)) if m else -1

    def _cache_append(self, sheet: str, data: dict[str, Any], row_number: int) -> None:
        if sheet not in self._cache:
            return
        logical = self._logical_headers(sheet)
        if row_number <= 0:
            existing = self._cache[sheet]
            row_number = max((int(r.get("__row_number", 1)) for r in existing), default=1) + 1
        rec = {name: data.get(name, "") for name in logical}
        rec["__row_number"] = row_number
        self._cache[sheet].append(rec)

    def _cache_update(self, sheet: str, row_number: int, changes: dict[str, Any]) -> None:
        if sheet not in self._cache:
            return
        for rec in self._cache[sheet]:
            if int(rec.get("__row_number", -1)) == int(row_number):
                for name, value in changes.items():
                    if not name.startswith("__"):
                        rec[name] = "" if value is None else value
                return

    @retry(**_GOOGLE_RETRY)
    def append(self, sheet: str, data: dict[str, Any]) -> int:
        """Append with one write request and zero prerequisite read requests."""
        ws = self._worksheet(sheet)
        logical = self._logical_headers(sheet)
        row = [data.get(name, "") for name in logical]
        response = ws.append_row(
            row,
            value_input_option="USER_ENTERED",
            include_values_in_response=False,
        )
        row_number = self._row_from_append_response(response)
        self._cache_append(sheet, data, row_number)
        return row_number

    @retry(**_GOOGLE_RETRY)
    def update(self, sheet: str, key_value: Any, changes: dict[str, Any], *, key_column: str | None = None) -> None:
        """Update many cells in one write request, with no full-sheet/per-cell rereads."""
        row = self.get(sheet, key_value, key_column=key_column)
        if not row:
            raise NotFoundError(f"لم يتم العثور على السجل {key_value} في «{_sl(sheet)}»")
        row_number = int(row["__row_number"])
        ws = self._worksheet(sheet)
        cmap = self._column_map(sheet)
        cells: list[Cell] = []
        for name, value in changes.items():
            if name.startswith("__"):
                continue
            if name not in cmap:
                raise ValidationError(f"العمود «{_col(name)}» غير موجود في «{_sl(sheet)}»")
            cells.append(Cell(row_number, cmap[name], value if value is not None else ""))
        if cells:
            ws.update_cells(cells, value_input_option="USER_ENTERED")
            self._cache_update(sheet, row_number, changes)

    @retry(**_GOOGLE_RETRY)
    def delete(self, sheet: str, key_value: Any, *, key_column: str | None = None) -> None:
        row = self.get(sheet, key_value, key_column=key_column)
        if not row:
            raise NotFoundError(f"لم يتم العثور على السجل {key_value} في «{_sl(sheet)}»")
        row_number = int(row["__row_number"])
        self._worksheet(sheet).delete_rows(row_number)
        if sheet in self._cache:
            kept = []
            for rec in self._cache[sheet]:
                rn = int(rec.get("__row_number", -1))
                if rn == row_number:
                    continue
                if rn > row_number:
                    rec["__row_number"] = rn - 1
                kept.append(rec)
            self._cache[sheet] = kept

    @retry(**_GOOGLE_RETRY)
    def update_row_number(self, sheet: str, row_number: int, changes: dict[str, Any]) -> None:
        ws = self._worksheet(sheet)
        cmap = self._column_map(sheet)
        cells: list[Cell] = []
        for name, value in changes.items():
            if name.startswith("__"):
                continue
            if name not in cmap:
                raise ValidationError(f"العمود «{_col(name)}» غير موجود في «{_sl(sheet)}»")
            cells.append(Cell(int(row_number), cmap[name], value if value is not None else ""))
        if cells:
            ws.update_cells(cells, value_input_option="USER_ENTERED")
            self._cache_update(sheet, int(row_number), changes)

    # ------------------------------------------------------------------
    # اكتشاف الأوراق والأعمدة + القراءة المجمعة
    # ------------------------------------------------------------------
    def _sheet_titles(self) -> set[str]:
        if not hasattr(self, "_titles_cache"):
            self._titles_cache = {ws.title for ws in self.spreadsheet.worksheets()}
        return self._titles_cache

    def has_sheet(self, sheet: str) -> bool:
        return sheet in self._sheet_titles()

    def columns(self, sheet: str) -> list[str]:
        if not self.has_sheet(sheet):
            return []
        return self._logical_headers(sheet)

    @retry(**_GOOGLE_RETRY)
    def prefetch(self, sheets: list[str]) -> None:
        """قراءة عدة أوراق غير مخزنة بطلب واحد (values:batchGet) بدل طلب لكل ورقة."""
        titles = self._sheet_titles()
        wanted = [s for s in dict.fromkeys(sheets) if s not in self._cache and s in titles]
        if not wanted:
            return
        resp = self.spreadsheet.values_batch_get(
            [f"'{s}'" for s in wanted],
            params={"valueRenderOption": "FORMATTED_VALUE"},
        )
        for sheet, vr in zip(wanted, resp.get("valueRanges", [])):
            values = vr.get("values", [])
            if not values:
                self._cache[sheet] = []
                continue
            _physical, logical = self._headers(sheet, values)
            self._logical_header_cache[sheet] = list(logical)
            records = []
            for row_number, row in enumerate(values[1:], start=2):
                padded = list(row) + [""] * max(0, len(logical) - len(row))
                if not any(str(v).strip() for v in padded):
                    continue
                rec = {logical[i]: padded[i] if i < len(padded) else "" for i in range(len(logical))}
                rec["__row_number"] = row_number
                records.append(rec)
            self._cache[sheet] = records

    def clear_cache(self, sheet: str | None = None) -> None:
        if sheet:
            self._cache.pop(sheet, None)
        else:
            self._cache.clear()

    def find(self, sheet: str, **criteria: Any) -> list[dict[str, Any]]:
        result = []
        for row in self.rows(sheet):
            if all(str(row.get(k, "")) == str(v) for k, v in criteria.items()):
                result.append(row)
        return result
