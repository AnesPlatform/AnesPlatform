from __future__ import annotations

from datetime import datetime
from typing import Any

from config.settings import PRESCRIPTION_LINK_FALLBACK
from core.errors import PermissionDenied, ValidationError
from core.utils import fmt_datetime, new_id
from database.base import Repository
from services.auth_service import UserContext
from services.patient_service import PatientService
from services.whatsapp_service import WhatsAppService


class PrescriptionService:
    def __init__(self, repo: Repository, whatsapp: WhatsAppService | None = None):
        self.repo = repo
        self.whatsapp = whatsapp

    def prescriptions(self) -> list[dict[str, Any]]:
        rows = self.repo.rows("وصفات العلاج الشرعي")
        for row in rows:
            link = str(row.get("File_Link", "")).strip()
            if not link.startswith("http"):
                row["File_Link"] = PRESCRIPTION_LINK_FALLBACK.get(str(row.get("Prescription_ID")), link)
        return rows

    def recommend(self, patient_id: str, prescription_id: str, user: UserContext, send_now: bool = True) -> str:
        from services.patient_rules import PatientRules
        from services.permission_service import can_manage_patient
        patient = PatientRules(self.repo).require_active(patient_id)
        if not can_manage_patient(user, patient):
            raise PermissionDenied("التوصية بالوصفة متاحة للمرشد الأساسي أو الآدمن")
        rx = next((r for r in self.prescriptions() if str(r.get("Prescription_ID")) == prescription_id), None)
        if not rx:
            raise ValidationError("الوصفة غير موجودة")
        recommendation_id = new_id()
        now = fmt_datetime(datetime.now())
        self.repo.append("توصيات الوصفات", {
            "Recommendation_ID": recommendation_id,
            "Patient_ID": patient_id,
            "Mentor_ID": user.mentor_id,
            "Prescription_ID": prescription_id,
            "Recommended_At": now,
            "Send_Status": "بانتظار الإرسال",
            "Sent_At": "",
        })
        if send_now and self.whatsapp:
            patient = self.repo.get("Patients", patient_id)
            mobile = str(patient.get("الجوال", "")) if patient else ""
            text = (
                "معك أنيس من منصة لطيف\n\n"
                f"أوصى لك المرشد بالمادة التالية:\n{rx.get('Prescription_Title','')}\n\n"
                f"للاطلاع:\n{rx.get('File_Link','')}"
            )
            result = self.whatsapp.send_text(mobile, text, {"type": "religious_prescription", "recommendation_id": recommendation_id})
            if result.ok:
                self.repo.update("توصيات الوصفات", recommendation_id, {"Send_Status": "تم الإرسال", "Sent_At": fmt_datetime(datetime.now())})
        return recommendation_id
