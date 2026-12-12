"""بيانات وصفية للجلسة (نوع الجلسة، موافقة المريض، المقياس القبلي المرتبط).

تُكتب في أعمدة الترحيل 001 إن كانت موجودة في الورقة، وإلا تُحفظ كوسوم داخل Notes
بصيغة [[الحقل=القيمة]] حتى لا نضيف أعمدة إلى Google Sheet دون مراجعة.
القراءة تفضّل العمود ثم الوسم.
"""
from __future__ import annotations

import re
from typing import Any

from config.settings import FIRST_SESSION_TYPE

SHEET = "سجل جلسات الدعم"
META_FIELDS = ("Session_Type", "Patient_Consent", "Patient_Consent_At", "Baseline_Assessment_ID")
_TAG = re.compile(r"\[\[(\w+)=([^\]]*)\]\]")


def _tags(notes: Any) -> dict[str, str]:
    return {k: v for k, v in _TAG.findall(str(notes or ""))}


def read_meta(row: dict[str, Any]) -> dict[str, str]:
    tags = _tags(row.get("Notes"))
    out: dict[str, str] = {}
    for f in META_FIELDS:
        v = str(row.get(f, "") or "").strip()
        out[f] = v or tags.get(f, "")
    return out


def meta_changes(repo, row: dict[str, Any], **fields: Any) -> dict[str, Any]:
    """يحوّل الحقول المطلوبة إلى تغييرات قابلة للكتابة في الصف (أعمدة أو وسوم Notes)."""
    cols = set(repo.columns(SHEET))
    changes: dict[str, Any] = {}
    notes = str(row.get("Notes", "") or "")
    notes_changed = False
    for f, v in fields.items():
        v = "" if v is None else str(v)
        if f in cols:
            changes[f] = v
        else:
            tag = f"[[{f}={v}]]"
            if re.search(rf"\[\[{f}=[^\]]*\]\]", notes):
                notes = re.sub(rf"\[\[{f}=[^\]]*\]\]", tag, notes)
            else:
                notes = (notes + " " + tag).strip()
            notes_changed = True
    if notes_changed:
        changes["Notes"] = notes
    return changes


def visible_notes(row: dict[str, Any]) -> str:
    """نص الملاحظات بعد إزالة الوسوم الداخلية (للعرض)."""
    return _TAG.sub("", str(row.get("Notes", "") or "")).strip()


def is_first_session(row: dict[str, Any]) -> bool:
    return read_meta(row).get("Session_Type") == FIRST_SESSION_TYPE
