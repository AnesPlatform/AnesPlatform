from __future__ import annotations

from datetime import datetime
from typing import Any

from datetime import date

from config.settings import (
    ACTIVE_ASSIGNMENT, DEATH_CLOSURE_REASON, DECEASED_REQUIRES_CLOSED_FILE, FILE_ACTIVE, FILE_CLOSED,
    FILE_STATUS_OPTIONS, LIFE_ALIVE, LIFE_DECEASED, LIFE_STATUS_OPTIONS,
)
from core.errors import PermissionDenied, ValidationError
from core.utils import fmt_date, fmt_datetime, new_id, parse_date, truthy
from database.base import Repository
from services.audit_service import AuditService
from services.auth_service import UserContext
from services.patient_rules import PatientRules
from services.permission_service import can_manage_patient, can_update_patient_status, can_view_patient


STATUS_FIELDS = ("الاسم", "Patient_Location_Type", "File_Status", "Life_Status", "Closure_Reason", "Death_Date")


def validate_patient_status_update(current: dict[str, Any], new: dict[str, Any], *, today: date | None = None,
                                   confirm_reopen: bool = False, confirm_death_correction: bool = False) -> dict[str, Any]:
    """يتحقق من تحديث حالة المريض ويعيد التغييرات النهائية القابلة للكتابة.

    القواعد:
    - الملف «مغلق» ⇒ سبب الإغلاق إلزامي.
    - الحالة «متوفى» ⇒ تاريخ الوفاة إلزامي ولا يكون مستقبليًا.
    - المتوفى لا يبقى ملفه نشطًا (DECEASED_REQUIRES_CLOSED_FILE).
    - إعادة فتح ملف مغلق تمسح سبب الإغلاق فقط بعد تأكيد صريح.
    - تصحيح حالة «متوفى» إلى غيرها يمسح تاريخ الوفاة فقط بعد تأكيد صريح.
    """
    today = today or date.today()
    errors: list[str] = []
    name = str(new.get("الاسم", current.get("الاسم", "")) or "").strip()
    file_status = str(new.get("File_Status", current.get("File_Status", "")) or "").strip()
    life_status = str(new.get("Life_Status", current.get("Life_Status", "")) or "").strip()
    closure = str(new.get("Closure_Reason", "") or "").strip()
    death_raw = new.get("Death_Date", "")
    death = death_raw if isinstance(death_raw, date) else parse_date(death_raw)

    if not name:
        errors.append("اسم المريض مطلوب")
    if file_status not in FILE_STATUS_OPTIONS:
        errors.append("حالة الملف غير معروفة")
    if life_status not in LIFE_STATUS_OPTIONS and life_status not in {"حي", "على قيد الحياة"}:
        errors.append("الحالة الحياتية غير معروفة")
    if file_status == FILE_CLOSED and not closure:
        errors.append("سبب الإغلاق إلزامي عند إغلاق الملف")
    if life_status == LIFE_DECEASED:
        if not death:
            errors.append("تاريخ الوفاة إلزامي عند تسجيل الوفاة")
        elif death > today:
            errors.append("لا يجوز أن يكون تاريخ الوفاة في المستقبل")
        if DECEASED_REQUIRES_CLOSED_FILE and file_status != FILE_CLOSED:
            errors.append("ملف المريض المتوفى يجب أن يكون مغلقًا")
    was_closed = str(current.get("File_Status", "")).strip() == FILE_CLOSED
    was_deceased = str(current.get("Life_Status", "")).strip() == LIFE_DECEASED
    if was_closed and file_status != FILE_CLOSED and str(current.get("Closure_Reason", "")).strip() and not confirm_reopen:
        errors.append("إعادة فتح الملف تتطلب تأكيد مسح سبب الإغلاق السابق")
    if was_deceased and life_status != LIFE_DECEASED and not confirm_death_correction:
        errors.append("تصحيح حالة الوفاة يتطلب تأكيدًا صريحًا ومسح تاريخ الوفاة")
    if errors:
        raise ValidationError("؛ ".join(errors))

    changes: dict[str, Any] = {
        "الاسم": name,
        "Patient_Location_Type": new.get("Patient_Location_Type", current.get("Patient_Location_Type", "")),
        "File_Status": file_status,
        "Life_Status": life_status,
        "Closure_Reason": closure if file_status == FILE_CLOSED else "",
        "Death_Date": fmt_date(death) if life_status == LIFE_DECEASED and death else "",
    }
    return changes


class PatientService:
    def __init__(self, repo: Repository):
        self.repo = repo

    def visible_patients(self, user: UserContext) -> list[dict[str, Any]]:
        patients = self.repo.rows("Patients")
        if user.is_admin:
            return patients
        if not user.is_mentor:
            return []
        assignments = self.repo.rows("إسناد المرشد")
        allowed = {
            str(a.get("Patient_ID", ""))
            for a in assignments
            if str(a.get("Mentor_ID", "")) == user.mentor_id
            and str(a.get("Status", "")) == ACTIVE_ASSIGNMENT
            and truthy(a.get("Is_Primary"))
        }
        return [p for p in patients if str(p.get("Patient_ID", "")) in allowed]

    def get_patient(self, patient_id: str, user: UserContext | None = None) -> dict[str, Any] | None:
        patient = self.repo.get("Patients", patient_id)
        if patient and user and not can_view_patient(user, patient, self.repo):
            raise PermissionDenied("لا تملك صلاحية الوصول إلى ملف هذا المريض")
        return patient

    def create_patient(self, data: dict[str, Any], created_by: str = "") -> str:
        if not str(data.get("الاسم", "")).strip():
            raise ValidationError("اسم المريض مطلوب")
        patient_id = str(data.get("Patient_ID") or new_id())
        now = fmt_datetime(datetime.now())
        row = {
            "Patient_ID": patient_id,
            "الاسم": data.get("الاسم", ""),
            "الجوال": data.get("الجوال", ""),
            "الجنس": data.get("الجنس", ""),
            "Facility_ID": data.get("Facility_ID", ""),
            "Patient_Location_Type": data.get("Patient_Location_Type", ""),
            "المدينة/المنطقة": data.get("المدينة/المنطقة", ""),
            "Registration_Source": data.get("Registration_Source", "Streamlit"),
            "Contact_Channel": data.get("Contact_Channel", "WhatsApp"),
            "File_Status": data.get("File_Status", FILE_ACTIVE),
            "Registered_At": data.get("Registered_At", now),
            "Last_Updated_At": now,
            "Primary_Mentor_ID": data.get("Primary_Mentor_ID", ""),
            "Primary_Mentor_Assignment_ID": data.get("Primary_Mentor_Assignment_ID", ""),
            "Mentor_Assigned_At": data.get("Mentor_Assigned_At", ""),
            "Mentor_Assignment_Status": data.get("Mentor_Assignment_Status", ""),
            "Life_Status": data.get("Life_Status", LIFE_ALIVE),
            "Closure_Reason": "",
            "Death_Date": "",
            "Death_Recorded_At": "",
            "Death_Recorded_By": "",
        }
        self.repo.append("Patients", row)
        AuditService(self.repo).log("تسجيل مريض", "مريض", patient_id, patient_id=patient_id,
                                    new_status=row["File_Status"], details={"بواسطة": created_by})
        return patient_id

    def closure_reason_values(self) -> list[str]:
        """القيم المستخدمة فعليًا في Closure_Reason (لا نخترع قيمًا جديدة)."""
        return sorted({str(p.get("Closure_Reason", "")).strip() for p in self.repo.rows("Patients")
                       if str(p.get("Closure_Reason", "")).strip()})

    def default_death_closure_reason(self) -> str:
        return DEATH_CLOSURE_REASON if DEATH_CLOSURE_REASON in self.closure_reason_values() else ""

    def update_status(self, patient_id: str, user: UserContext, form: dict[str, Any], *,
                      confirm_reopen: bool = False, confirm_death_correction: bool = False) -> dict[str, Any]:
        current = self.repo.get("Patients", patient_id)
        if not current:
            raise ValidationError("المريض غير موجود")
        if not can_update_patient_status(user, current):
            raise PermissionDenied("تحديث حالة المريض متاح للآدمن أو المرشد الأساسي فقط")
        changes = validate_patient_status_update(current, form, confirm_reopen=confirm_reopen,
                                                 confirm_death_correction=confirm_death_correction)
        now = fmt_datetime(datetime.now())
        if changes["Life_Status"] == LIFE_DECEASED and str(current.get("Life_Status")) != LIFE_DECEASED:
            changes["Death_Recorded_At"] = now
            changes["Death_Recorded_By"] = user.mentor_id or user.email
        if changes["Life_Status"] != LIFE_DECEASED and str(current.get("Life_Status")) == LIFE_DECEASED:
            changes["Death_Recorded_At"] = ""
            changes["Death_Recorded_By"] = ""
        diff = {k: (current.get(k, ""), v) for k, v in changes.items() if str(current.get(k, "")) != str(v)}
        if not diff:
            return {}
        changes["Last_Updated_At"] = now
        self.repo.update("Patients", patient_id, changes)
        AuditService(self.repo).log(
            "تحديث حالة المريض", "مريض", patient_id, user=user, patient_id=patient_id,
            old_status=f"{current.get('File_Status', '')} / {current.get('Life_Status', '')}",
            new_status=f"{changes['File_Status']} / {changes['Life_Status']}",
            details={k: {"قبل": a, "بعد": b} for k, (a, b) in diff.items()})
        return diff

    def add_visit(self, patient_id: str, user: UserContext, condition: str, response: str, summary: str) -> str:
        patient = PatientRules(self.repo).require_active(patient_id)
        if not can_manage_patient(user, patient) or not user.mentor_id:
            raise PermissionDenied("تسجيل الزيارة متاح للمرشد الأساسي للمريض")
        now = fmt_datetime(datetime.now())
        vid = new_id()
        self.repo.append("الزيارات", {"Visit_ID": vid, "Patient_ID": patient_id, "Mentor_ID": user.mentor_id,
                                      "Visit_Start_At": now, "Visit_End_At": now, "Visit_Status": "مكتملة",
                                      "Patient_Condition": condition, "Patient_Response": response,
                                      "Visit_Summary": summary, "Created_At": now, "Updated_At": now})
        AuditService(self.repo).log("تسجيل زيارة", "زيارة", vid, user=user, patient_id=patient_id, new_status="مكتملة")
        return vid

    def update_patient(self, patient_id: str, changes: dict[str, Any]) -> None:
        changes = dict(changes)
        changes["Last_Updated_At"] = fmt_datetime(datetime.now())
        self.repo.update("Patients", patient_id, changes)
