"""سجل التدقيق للإجراءات المهمة.

يكتب في ورقة «سجل التدقيق» (الترحيل 001). إن لم تكن الورقة موجودة بعد،
لا يفشل الإجراء الأصلي: يُسجّل الحدث في سجل التطبيق (logging) ويُحتفظ به في الذاكرة
ليظهر في صفحة الإدارة مع تنبيه بتطبيق الترحيل.
"""
from __future__ import annotations

import json
import logging
from datetime import datetime
from typing import Any

from core.utils import fmt_datetime, new_id
from database.migrations import AUDIT_SHEET

log = logging.getLogger("anes.audit")
_PENDING: list[dict[str, Any]] = []


class AuditService:
    def __init__(self, repo):
        self.repo = repo

    def log(self, action: str, entity_type: str, entity_id: Any, *, user=None, patient_id: Any = "",
            old_status: Any = "", new_status: Any = "", details: dict[str, Any] | str | None = None) -> dict[str, Any]:
        performer = ""
        if user is not None:
            performer = getattr(user, "mentor_id", "") or getattr(user, "email", "")
            email = getattr(user, "email", "")
            if email and email != performer:
                performer = f"{performer} ({email})" if performer else email
        if isinstance(details, dict):
            details = json.dumps(details, ensure_ascii=False, default=str)
        row = {
            "Audit_ID": new_id(),
            "Performed_At": fmt_datetime(datetime.now()),
            "Performed_By": performer,
            "Action": action,
            "Entity_Type": entity_type,
            "Entity_ID": str(entity_id or ""),
            "Patient_ID": str(patient_id or ""),
            "Old_Status": str(old_status or ""),
            "New_Status": str(new_status or ""),
            "Details": details or "",
        }
        try:
            if self.repo.has_sheet(AUDIT_SHEET):
                self.repo.append(AUDIT_SHEET, row)
                return row
        except Exception as exc:  # لا نُفشل الإجراء التشغيلي بسبب التدقيق
            log.warning("تعذر كتابة سجل التدقيق: %s", exc)
        log.info("AUDIT %s", row)
        _PENDING.append(row)
        del _PENDING[:-500]
        return row

    @staticmethod
    def pending_in_memory() -> list[dict[str, Any]]:
        return list(_PENDING)

    def entries(self, *, entity_id: str = "", patient_id: str = "") -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        try:
            if self.repo.has_sheet(AUDIT_SHEET):
                rows = self.repo.rows(AUDIT_SHEET)
        except Exception:
            rows = []
        rows = rows + [r for r in _PENDING if r not in rows]
        if entity_id:
            rows = [r for r in rows if str(r.get("Entity_ID")) == str(entity_id)]
        if patient_id:
            rows = [r for r in rows if str(r.get("Patient_ID")) == str(patient_id)]
        return rows
