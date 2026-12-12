"""تقرير سلامة البيانات (data_integrity_report).

يعرض المشكلات فقط ولا يعدل ولا يحذف أي سجل تاريخي تلقائيًا.
"""
from __future__ import annotations

from collections import Counter
from typing import Any

from config.settings import FILE_CLOSED, LIFE_ALIVE_ALIASES, LIFE_DECEASED
from core.utils import safe_float
from database.schema_registry import SCHEMAS
from services.patient_rules import PatientRules

SEVERITY_ORDER = {"حرج": 0, "عالي": 1, "متوسط": 2, "منخفض": 3}


def _issue(severity: str, sheet: str, record: Any, issue: str, suggestion: str = "") -> dict[str, Any]:
    return {"الخطورة": severity, "الجدول": sheet, "السجل": str(record or "—"), "المشكلة": issue, "المقترح": suggestion}


def data_integrity_report(repo) -> list[dict[str, Any]]:
    issues: list[dict[str, Any]] = []

    def rows(sheet: str) -> list[dict[str, Any]]:
        try:
            return repo.rows(sheet)
        except Exception as exc:
            issues.append(_issue("عالي", sheet, "", f"تعذر قراءة الورقة: {exc}"))
            return []

    patients = rows("Patients")
    mentors = rows("Mentors")
    sessions = rows("سجل جلسات الدعم")
    slots = rows("المواعيد المتاحة")
    patient_ids = {str(p.get("Patient_ID")) for p in patients if str(p.get("Patient_ID", "")).strip()}
    mentor_ids = {str(m.get("Mentor_ID")) for m in mentors if str(m.get("Mentor_ID", "")).strip()}
    session_ids = {str(s.get("Support_Session_Record_ID")) for s in sessions}

    # 1) مفاتيح مكررة في الجداول ذات المفتاح المنفرد
    for sheet, spec in SCHEMAS.items():
        key = str(spec.get("key") or "")
        if not key or key.startswith("(") or "/" in key or " " in key:
            continue
        data = rows(sheet) if sheet not in {"Patients", "Mentors", "سجل جلسات الدعم", "المواعيد المتاحة"} else {
            "Patients": patients, "Mentors": mentors, "سجل جلسات الدعم": sessions, "المواعيد المتاحة": slots}[sheet]
        counts = Counter(str(r.get(key, "")).strip() for r in data if str(r.get(key, "")).strip())
        for value, n in counts.items():
            if n > 1:
                issues.append(_issue("عالي", sheet, value, f"المفتاح مكرر {n} مرات", "مراجعة يدوية واختيار السجل الصحيح"))
        blanks = sum(1 for r in data if not str(r.get(key, "")).strip())
        if blanks:
            issues.append(_issue("متوسط", sheet, "", f"{blanks} سجل بدون مفتاح"))

    # 2) مراجع يتيمة وحقول مفقودة
    def orphan(sheet: str, data: list[dict[str, Any]], key: str, col: str, valid: set[str], label: str, sev: str = "عالي"):
        for r in data:
            v = str(r.get(col, "")).strip()
            if v and v not in valid:
                issues.append(_issue(sev, sheet, r.get(key), f"{label} غير موجود: {v}", "لا يُحذف تلقائيًا"))

    orphan("Patients", patients, "Patient_ID", "Primary_Mentor_ID", mentor_ids, "المرشد الأساسي")
    orphan("سجل جلسات الدعم", sessions, "Support_Session_Record_ID", "Patient_ID", patient_ids, "المريض")
    orphan("سجل جلسات الدعم", sessions, "Support_Session_Record_ID", "Mentor_ID", mentor_ids, "المرشد")
    orphan("سجل جلسات الدعم", sessions, "Support_Session_Record_ID", "Delegated_To_Mentor_ID", mentor_ids, "المرشد المحال إليه")
    assigns = rows("إسناد المرشد")
    orphan("إسناد المرشد", assigns, "Mentor_Assignment_ID", "Patient_ID", patient_ids, "المريض")
    orphan("إسناد المرشد", assigns, "Mentor_Assignment_ID", "Mentor_ID", mentor_ids, "المرشد")
    assign_ids = {str(a.get("Mentor_Assignment_ID")) for a in assigns}
    orphan("Patients", patients, "Patient_ID", "Primary_Mentor_Assignment_ID", assign_ids, "إسناد المرشد الأساسي", "متوسط")
    plan_assigns = rows("إسناد الخطط")
    orphan("إسناد الخطط", plan_assigns, "Assignment_ID", "Patient_ID", patient_ids, "المريض")
    for s in sessions:
        if not str(s.get("Patient_ID", "")).strip():
            issues.append(_issue("حرج", "سجل جلسات الدعم", s.get("Support_Session_Record_ID"), "جلسة بدون مريض"))

    # 3) مدة الجلسة
    for s in sessions:
        raw = str(s.get("Duration_Minutes", "")).strip()
        if not raw:
            continue
        v = safe_float(raw.replace(",", ""))
        if v is None or v < 0 or v > 600:
            issues.append(_issue("متوسط", "سجل جلسات الدعم", s.get("Support_Session_Record_ID"),
                                 f"مدة غير صالحة: {raw}", "تُحسب المدة الصحيحة للجلسات الجديدة فقط"))

    # 4) المواعيد والحجز
    for slot in slots:
        b = str(slot.get("Booking_Record_ID", "")).strip()
        if b and b not in session_ids:
            issues.append(_issue("متوسط", "المواعيد المتاحة", slot.get("Slot_ID"), f"الموعد محجوز لجلسة غير موجودة: {b}"))
    slot_by_id = {str(x.get("Slot_ID")): x for x in slots}
    for s in sessions:
        sid = str(s.get("Slot_ID", "")).strip()
        if sid and sid in slot_by_id and str(slot_by_id[sid].get("Booking_Record_ID", "")).strip() not in {"", str(s.get("Support_Session_Record_ID"))}:
            issues.append(_issue("عالي", "سجل جلسات الدعم", s.get("Support_Session_Record_ID"), "الموعد المرتبط محجوز لجلسة أخرى"))

    # 5) حالة المريض
    for p in patients:
        life = str(p.get("Life_Status", "")).strip()
        if life == LIFE_DECEASED and not str(p.get("Death_Date", "")).strip():
            issues.append(_issue("عالي", "Patients", p.get("Patient_ID"), "مريض متوفى بدون تاريخ وفاة"))
        if life == LIFE_DECEASED and str(p.get("File_Status", "")).strip() != FILE_CLOSED:
            issues.append(_issue("متوسط", "Patients", p.get("Patient_ID"), "مريض متوفى وملفه غير مغلق"))
        if str(p.get("File_Status", "")).strip() == FILE_CLOSED and not str(p.get("Closure_Reason", "")).strip():
            issues.append(_issue("متوسط", "Patients", p.get("Patient_ID"), "ملف مغلق بدون سبب إغلاق"))
        if life in LIFE_ALIVE_ALIASES and str(p.get("Death_Recorded_At", "")).strip():
            issues.append(_issue("عالي", "Patients", p.get("Patient_ID"), "تاريخ تسجيل وفاة مع أن المريض حي (تعبئة خاطئة)"))

    # 6) إجابات المؤشرات المكررة
    counts = Counter((str(a.get("Assessment_ID")), str(a.get("Question_Code"))) for a in rows("إجابات المؤشرات"))
    for (aid, q), n in counts.items():
        if n > 1:
            issues.append(_issue("متوسط", "إجابات المؤشرات", aid, f"السؤال {q} مُجاب {n} مرات", "يُعتمد آخر إجابة في الحساب"))

    # 7) مرضى لديهم خطط دون مقياس قبلي (ستُمنع إجراءاتهم حتى إكمال القبلي)
    rules = PatientRules(repo)
    for pid in sorted({str(a.get("Patient_ID")) for a in plan_assigns}):
        if pid in patient_ids and not rules.patient_has_completed_baseline(pid):
            issues.append(_issue("عالي", "إسناد الخطط", pid, "مريض لديه خطة دون مقياس قبلي محسوب",
                                 "يلزم إجراء الجلسة الأولى والمقياس القبلي قبل متابعة الخطة"))

    return sorted(issues, key=lambda i: SEVERITY_ORDER.get(i["الخطورة"], 9))
