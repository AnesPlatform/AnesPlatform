from __future__ import annotations

from datetime import datetime
from typing import Any

from config.settings import ACTIVE_ASSIGNMENT, PENDING_ASSIGNMENT, PRIMARY_SCOPE, TRANSFER_REJECTED
from core.errors import PermissionDenied, ValidationError
from core.utils import fmt_datetime, new_id, truthy
from database.base import Repository
from services.audit_service import AuditService
from services.auth_service import UserContext
from services.patient_rules import PatientRules
from services.permission_service import can_decide_transfer, can_request_transfer


class MentorService:
    def __init__(self, repo: Repository):
        self.repo = repo
        self.audit = AuditService(repo)

    def mentors(self, active_only: bool = False) -> list[dict[str, Any]]:
        rows = self.repo.rows("Mentors")
        if active_only:
            rows = [r for r in rows if str(r.get("Account_Status", "")).strip() in {"نشط", "", "Active"}]
        return rows

    def register_provider(self, email: str, data: dict[str, Any]) -> str:
        if any(str(m.get("Official_Email", "")).strip().lower() == email.lower() for m in self.repo.rows("Mentors")):
            raise ValidationError("يوجد سجل مقدم خدمة لهذا البريد بالفعل")
        mentor_id = new_id()
        row = {h: "" for h in self._headers("Mentors")}
        row.update(data)
        row.update({
            "Mentor_ID": mentor_id,
            "Official_Email": email,
            "Start_Date": row.get("Start_Date") or datetime.now().strftime("%m/%d/%Y"),
            "Provider_Agreement_Status": "",
            "Provider_Agreement_At": "",
            "Provider_Agreement_Version": "",
        })
        self.repo.append("Mentors", row)
        return mentor_id

    def accept_provider_agreement(self, mentor_id: str) -> None:
        agreement_rows = self.repo.rows("فتح اتفاقية مقدم الخدمة")
        version = str(agreement_rows[0].get("النسخة", "V1")) if agreement_rows else "V1"
        self.repo.update("Mentors", mentor_id, {
            "Provider_Agreement_Status": "موافق",
            "Provider_Agreement_At": fmt_datetime(datetime.now()),
            "Provider_Agreement_Version": version,
            "Confidentiality_Agreement": "موافق",
            "Data_Protection_Consent": "موافق",
            "Scope_Commitment": "موافق",
        })

    def active_primary_assignment(self, patient_id: str) -> dict[str, Any] | None:
        return next((a for a in self.repo.rows("إسناد المرشد")
                     if str(a.get("Patient_ID")) == patient_id
                     and str(a.get("Status")) == ACTIVE_ASSIGNMENT
                     and truthy(a.get("Is_Primary"))), None)

    def assign_primary(self, patient_id: str, mentor_id: str, assigned_by: str, source: str = "إسناد المرشد تلقائيا") -> str:
        existing = self.active_primary_assignment(patient_id)
        if existing:
            raise ValidationError("يوجد مرشد أساسي نشط لهذا المريض")
        assignment_id = new_id()
        now = fmt_datetime(datetime.now())
        self.repo.append("إسناد المرشد", {
            "Mentor_Assignment_ID": assignment_id,
            "Patient_ID": patient_id,
            "Mentor_ID": mentor_id,
            "Is_Primary": True,
            "Status": ACTIVE_ASSIGNMENT,
            "Assigned_At": now,
            "Assigned_By": assigned_by,
            "Ended_At": "",
            "Change_Reason": "",
            "Source": source,
            "Assignment_Scope": PRIMARY_SCOPE,
        })
        self.repo.update("Patients", patient_id, {
            "Primary_Mentor_ID": mentor_id,
            "Primary_Mentor_Assignment_ID": assignment_id,
            "Mentor_Assigned_At": now,
            "Mentor_Assignment_Status": ACTIVE_ASSIGNMENT,
        })
        self.audit.log("إسناد مرشد أساسي", "إسناد مرشد", assignment_id, patient_id=patient_id,
                       new_status=ACTIVE_ASSIGNMENT, details={"المرشد": mentor_id, "بواسطة": assigned_by})
        return assignment_id

    def request_transfer(self, patient_id: str, to_mentor_id: str, requested_by: UserContext, reason: str = "") -> str:
        rules = PatientRules(self.repo)
        patient = rules.require_active(patient_id)
        if not can_request_transfer(requested_by, patient):
            raise PermissionDenied("طلب النقل متاح للمرشد الأساسي أو الآدمن فقط")
        if not rules.patient_journey_open(patient_id):
            raise ValidationError("لا يمكن نقل المريض قبل إكمال الجلسة الأولى والمقياس القبلي")
        if any(str(a.get("Patient_ID")) == patient_id and str(a.get("Status")) == PENDING_ASSIGNMENT
               for a in self.repo.rows("إسناد المرشد")):
            raise ValidationError("يوجد طلب نقل قيد الانتظار لهذا المريض")
        if not self.repo.get("Mentors", to_mentor_id):
            raise ValidationError("المرشد الجديد غير موجود")
        current = self.active_primary_assignment(patient_id)
        if not current:
            raise ValidationError("لا يوجد إسناد أساسي نشط للمريض")
        if not requested_by.is_admin and str(current.get("Mentor_ID")) != requested_by.mentor_id:
            raise PermissionDenied("طلب النقل متاح للمرشد الأساسي أو الآدمن فقط")
        if str(current.get("Mentor_ID")) == to_mentor_id:
            raise ValidationError("لا يمكن نقل المريض إلى نفس المرشد")
        assignment_id = new_id()
        self.repo.append("إسناد المرشد", {
            "Mentor_Assignment_ID": assignment_id,
            "Patient_ID": patient_id,
            "Mentor_ID": to_mentor_id,
            "Is_Primary": False,
            "Status": PENDING_ASSIGNMENT,
            "Assigned_At": fmt_datetime(datetime.now()),
            "Assigned_By": requested_by.email,
            "Ended_At": "",
            "Change_Reason": reason,
            "Source": "احالة المريض لمرشد اخر",
            "Assignment_Scope": PRIMARY_SCOPE,
        })
        self.audit.log("طلب نقل مريض", "طلب نقل", assignment_id, user=requested_by, patient_id=patient_id,
                       new_status=PENDING_ASSIGNMENT,
                       details={"من": current.get("Mentor_ID"), "إلى": to_mentor_id, "السبب": reason})
        return assignment_id

    def pending_transfers(self, user: UserContext) -> list[dict[str, Any]]:
        rows = [r for r in self.repo.rows("إسناد المرشد") if str(r.get("Status")) == PENDING_ASSIGNMENT]
        if user.is_admin:
            return rows
        return [r for r in rows if str(r.get("Mentor_ID")) == user.mentor_id]

    def accept_transfer(self, assignment_id: str, user: UserContext) -> None:
        pending = self.repo.get("إسناد المرشد", assignment_id)
        if not pending or str(pending.get("Status")) != PENDING_ASSIGNMENT:
            raise ValidationError("طلب النقل غير موجود أو لم يعد قيد الانتظار")
        if not can_decide_transfer(user, pending):
            raise PermissionDenied("هذا الطلب غير موجه لك")
        patient_id = str(pending.get("Patient_ID"))
        old = self.active_primary_assignment(patient_id)
        now = fmt_datetime(datetime.now())
        # Preserve source state for a best-effort rollback if a later write fails.
        old_snapshot = dict(old) if old else None
        patient_snapshot = self.repo.get("Patients", patient_id)
        try:
            if old and str(old.get("Mentor_Assignment_ID")) != assignment_id:
                self.repo.update("إسناد المرشد", old["Mentor_Assignment_ID"], {
                    "Is_Primary": False,
                    "Status": "منتهي",
                    "Ended_At": now,
                })
            self.repo.update("إسناد المرشد", assignment_id, {
                "Is_Primary": True,
                "Status": ACTIVE_ASSIGNMENT,
                "Assigned_At": now,
            })
            self.repo.update("Patients", patient_id, {
                "Primary_Mentor_ID": pending.get("Mentor_ID", ""),
                "Primary_Mentor_Assignment_ID": assignment_id,
                "Mentor_Assigned_At": now,
                "Mentor_Assignment_Status": ACTIVE_ASSIGNMENT,
            })
        except Exception:
            if old_snapshot:
                self.repo.update("إسناد المرشد", old_snapshot["Mentor_Assignment_ID"], {
                    "Is_Primary": old_snapshot.get("Is_Primary", True),
                    "Status": old_snapshot.get("Status", ACTIVE_ASSIGNMENT),
                    "Ended_At": old_snapshot.get("Ended_At", ""),
                })
            if patient_snapshot:
                self.repo.update("Patients", patient_id, {
                    "Primary_Mentor_ID": patient_snapshot.get("Primary_Mentor_ID", ""),
                    "Primary_Mentor_Assignment_ID": patient_snapshot.get("Primary_Mentor_Assignment_ID", ""),
                    "Mentor_Assigned_At": patient_snapshot.get("Mentor_Assigned_At", ""),
                    "Mentor_Assignment_Status": patient_snapshot.get("Mentor_Assignment_Status", ""),
                })
            raise
        self.audit.log("قبول نقل مريض", "طلب نقل", assignment_id, user=user, patient_id=patient_id,
                       old_status=PENDING_ASSIGNMENT, new_status=ACTIVE_ASSIGNMENT,
                       details={"المرشد السابق": old.get("Mentor_ID") if old else "", "المرشد الجديد": pending.get("Mentor_ID")})

    def reject_transfer(self, assignment_id: str, user: UserContext, reason: str = "") -> None:
        """رفض النقل: لا يتغير المرشد الأساسي، ويُغلق الطلب بحالة «مرفوض»."""
        pending = self.repo.get("إسناد المرشد", assignment_id)
        if not pending or str(pending.get("Status")) != PENDING_ASSIGNMENT:
            raise ValidationError("طلب النقل غير موجود أو لم يعد قيد الانتظار")
        if not can_decide_transfer(user, pending):
            raise PermissionDenied("هذا الطلب غير موجه لك")
        now = fmt_datetime(datetime.now())
        cols = set(self.repo.columns("إسناد المرشد"))
        changes = {"Status": TRANSFER_REJECTED, "Is_Primary": False, "Ended_At": now}
        for col, val in (("Rejected_At", now), ("Rejected_By", user.mentor_id or user.email), ("Rejection_Reason", reason)):
            if col in cols:
                changes[col] = val
        self.repo.update("إسناد المرشد", assignment_id, changes)
        self.audit.log("رفض نقل مريض", "طلب نقل", assignment_id, user=user, patient_id=pending.get("Patient_ID"),
                       old_status=PENDING_ASSIGNMENT, new_status=TRANSFER_REJECTED,
                       details={"Rejected_At": now, "Rejected_By": user.mentor_id or user.email, "السبب": reason})

    def transfer_requests(self, user: UserContext, status: str | None = PENDING_ASSIGNMENT) -> list[dict[str, Any]]:
        rows = [r for r in self.repo.rows("إسناد المرشد") if str(r.get("Source", "")).startswith("احالة")
                or str(r.get("Status")) in {PENDING_ASSIGNMENT, TRANSFER_REJECTED}]
        if status:
            rows = [r for r in rows if str(r.get("Status")) == status]
        if user.is_admin:
            return rows
        return [r for r in rows if str(r.get("Mentor_ID")) == user.mentor_id]

    def _headers(self, sheet: str) -> list[str]:
        from database.schema_registry import SCHEMAS
        return list(SCHEMAS[sheet]["logical_headers"])
