from __future__ import annotations

from typing import Any

from database.schema_registry import SCHEMAS
from ui.labels import col


def validate_repository(repo, *, force_refresh: bool = False) -> list[dict[str, Any]]:
    issues=[]
    for sheet, schema in SCHEMAS.items():
        try:
            rows=repo.rows(sheet, refresh=force_refresh)
        except Exception as exc:
            issues.append({"sheet":sheet,"level":"error","issue":f"تعذر قراءة الورقة: {exc}"})
            continue
        if rows:
            actual={k for k in rows[0].keys() if not k.startswith("__")}
            expected=set(schema.get("logical_headers",[]))
            missing=expected-actual
            extra=actual-expected
            if missing:
                issues.append({"sheet":sheet,"level":"warning","issue":f"أعمدة متوقعة غير ظاهرة: {'، '.join(col(c) for c in sorted(missing))}"})
            if extra:
                issues.append({"sheet":sheet,"level":"info","issue":f"أعمدة جديدة غير موجودة في المخطط المعتمد: {'، '.join(col(c) for c in sorted(extra))}"})
    # Known integrity checks from the recovered production model.
    try:
        mentors={str(r.get("Mentor_ID")) for r in repo.rows("Mentors") if str(r.get("Mentor_ID",""))}
        patients={str(r.get("Patient_ID")) for r in repo.rows("Patients") if str(r.get("Patient_ID",""))}
        for a in repo.rows("إسناد المرشد"):
            if str(a.get("Patient_ID","")) and str(a.get("Patient_ID")) not in patients:
                issues.append({"sheet":"إسناد المرشد","level":"warning","issue":f"مريض غير موجود في جدول المرضى: {a.get('Patient_ID')}"})
            if str(a.get("Mentor_ID","")) and str(a.get("Mentor_ID")) not in mentors:
                issues.append({"sheet":"إسناد المرشد","level":"warning","issue":f"مرشد غير موجود في جدول مقدمي الخدمة: {a.get('Mentor_ID')}"})
    except Exception:
        pass
    return issues
