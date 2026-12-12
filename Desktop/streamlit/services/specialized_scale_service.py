from __future__ import annotations

from datetime import datetime
from typing import Any

from core.errors import ValidationError
from core.utils import fmt_datetime, new_id, safe_float
from database.base import Repository
from services.audit_service import AuditService
from services.patient_rules import PatientRules
from services.permission_service import can_manage_patient


def reverse_item(item: dict[str, Any]) -> bool:
    t = str(item.get("التصحيح أو اتجاه القراءة", "")).strip()
    return "عكس" in t


def answer_options(scale_code: str, item: dict[str, Any]) -> list[int]:
    """خيارات الإجابة من «طريقة الإجابة» إن أمكن، وإلا الافتراضي المعتمد (SPA-04: 0/1، غيره 1–3)."""
    import re
    method = str(item.get("طريقة الإجابة", ""))
    nums = [int(n) for n in re.findall(r"\d+", method)]
    if "نعم" in method and "لا" in method:
        return [0, 1]
    if len(nums) >= 2 and nums[0] < nums[-1] <= 10:
        return list(range(nums[0], nums[-1] + 1))
    return [0, 1] if scale_code == "SPA-04" else [1, 2, 3]


class SpecializedScaleService:
    def __init__(self, repo: Repository):
        self.repo = repo

    def scales(self) -> list[dict[str, Any]]:
        return self.repo.rows("المقاييس التخصصية")

    def items(self, scale_code: str) -> list[dict[str, Any]]:
        rows = [r for r in self.repo.rows("أسئلة المقاييس التخصصية") if str(r.get("Special_Scale_Code")) == scale_code]
        return sorted(rows, key=lambda r: int(float(r.get("رقم البند") or 999)))

    def request(self, patient_id: str, mentor_id: Any, scale_code: str, consent_checked: bool = False, related_plan_assignment_id: str = "", related_session_record_id: str = "") -> str:
        # البوابة المركزية: لا مقياس تخصصي قبل المقياس القبلي والجلسة الأولى
        patient = PatientRules(self.repo).require_journey_open(patient_id)
        user = mentor_id if hasattr(mentor_id, "is_admin") else None
        if user is not None:
            if not can_manage_patient(user, patient):
                from core.errors import PermissionDenied
                raise PermissionDenied("طلب المقياس متاح للمرشد الأساسي أو الآدمن")
            mentor_id = user.mentor_id or str(patient.get("Primary_Mentor_ID", ""))
        if not consent_checked:
            raise ValidationError("يلزم التحقق من موافقة المريض قبل المقياس التخصصي")
        if not self.items(scale_code):
            raise ValidationError("لا توجد بنود مفعلة لهذا المقياس")
        request_id = new_id()
        self.repo.append("طلبات المقاييس التخصصية", {
            "Special_Request_ID": request_id,
            "Batch_ID": "",
            "Patient_ID": patient_id,
            "Mentor_ID": mentor_id,
            "Special_Scale_Code": scale_code,
            "Related_Plan_Assignment_ID": related_plan_assignment_id,
            "Related_Session_Record_ID": related_session_record_id,
            "Requested_At": fmt_datetime(datetime.now()),
            "Sent_At": "",
            "Completed_At": "",
            "Status": "قيد التنفيذ",
            "Consent_Checked": consent_checked,
            "Channel": "Streamlit",
            "Trigger_ID": "",
            "Notes": "",
            "Scale_Gate_Passed": True,
            "Gate_Checked_At": fmt_datetime(datetime.now()),
            "Gate_Failure_Reason": "",
        })
        AuditService(self.repo).log("طلب مقياس تخصصي", "طلب مقياس", request_id, user=user, patient_id=patient_id,
                                    new_status="قيد التنفيذ", details={"المقياس": scale_code})
        return request_id

    def save_answer(self, request_id: str, item_id: str, value: float | int | None, text: str = "") -> None:
        req = self.repo.get("طلبات المقاييس التخصصية", request_id)
        if not req:
            raise ValidationError("طلب المقياس غير موجود")
        existing = next((r for r in self.repo.rows("إجابات المقاييس التخصصية")
                         if str(r.get("Special_Request_ID")) == request_id and str(r.get("Special_Item_ID")) == item_id), None)
        payload = {
            "Special_Request_ID": request_id,
            "Patient_ID": req.get("Patient_ID", ""),
            "Special_Scale_Code": req.get("Special_Scale_Code", ""),
            "Special_Item_ID": item_id,
            "Answer_Value": "" if value is None else value,
            "Answer_Text": text,
            "Answered_At": fmt_datetime(datetime.now()),
            "Response_Version": 1,
        }
        if existing:
            self.repo.update("إجابات المقاييس التخصصية", existing.get("Special_Answer_ID"), payload)
        else:
            payload["Special_Answer_ID"] = new_id()
            self.repo.append("إجابات المقاييس التخصصية", payload)

    def calculate(self, request_id: str) -> dict[str, Any]:
        req = self.repo.get("طلبات المقاييس التخصصية", request_id)
        if not req:
            raise ValidationError("طلب المقياس غير موجود")
        code = str(req.get("Special_Scale_Code", ""))
        items = self.items(code)
        answers = [r for r in self.repo.rows("إجابات المقاييس التخصصية") if str(r.get("Special_Request_ID")) == request_id]
        by_item = {str(a.get("Special_Item_ID")): a for a in answers}
        missing = [str(i.get("Special_Item_ID")) for i in items if str(i.get("Special_Item_ID")) not in by_item]
        if missing:
            raise ValidationError(f"المقياس غير مكتمل، عدد البنود الناقصة: {len(missing)}")
        vals = []
        for i in items:
            v = safe_float(by_item[str(i.get("Special_Item_ID"))].get("Answer_Value"))
            if v is None:
                continue
            if reverse_item(i):  # اتجاه التصحيح من الشيت؛ لا عكس تلقائي دون نص صريح
                opts = answer_options(code, i)
                v = max(opts) + min(opts) - v
            vals.append(v)
        if not vals:
            raise ValidationError("لا توجد درجات قابلة للحساب")
        max_total = sum(max(answer_options(code, i)) for i in items) or 1
        if code == "SPA-04":
            total = sum(vals); score = round(total / max_total, 4)
            summary = f"المجموع: {int(total)} من {int(max_total)} | النسبة: {round(score*100)}%"
            note = "ارتفاع النسبة يعني وجود مثيرات أكثر؛ لا تمثل شدة العرض."
        elif code == "SPA-05":
            total = sum(vals); score = round(total / max_total, 4)
            summary = f"المجموع: {int(total)} من {int(max_total)} | النسبة: {round(score*100)}% | المتوسط: {round(total/len(vals),2)} من 3"
            note = "ارتفاع المجموع أو المتوسط يعني مشقة أكبر."
        elif code in {"SPA-03", "SPA-08"}:
            mean = sum(vals) / len(vals); score = round(mean / 3.0, 4)
            direction = "معاناة/تكرار أكبر" if code == "SPA-03" else "سكينة وطمأنينة أعلى"
            summary = f"المتوسط العام: {round(mean,2)} من 3 | النسبة: {round(score*100)}%"
            note = f"ارتفاع المتوسط يعني {direction}."
        else:
            mean = sum(vals) / len(vals); score = round(mean, 4)
            summary = f"المتوسط: {round(mean,2)}"
            note = "تفسير مهني سياقي؛ لا ينشئ خطة تلقائيًا إلا إذا نصت الأداة المعتمدة على ذلك."
        result = {
            "Special_Result_ID": new_id(),
            "Special_Request_ID": request_id,
            "Patient_ID": req.get("Patient_ID", ""),
            "Mentor_ID": req.get("Mentor_ID", ""),
            "Special_Scale_Code": code,
            "Score": score,
            "Subscale_Summary": summary,
            "Completed_At": fmt_datetime(datetime.now()),
            "Interpretation_Note": note,
            "Mentor_Review_Status": "بانتظار مراجعة المرشد",
            "Mentor_Decision_Note": "",
            "Plan_Auto_Action": "لا",
        }
        existing = next((r for r in self.repo.rows("نتائج المقاييس التخصصية") if str(r.get("Special_Request_ID")) == request_id), None)
        if existing:
            result["Special_Result_ID"] = existing.get("Special_Result_ID")
            self.repo.update("نتائج المقاييس التخصصية", existing.get("Special_Result_ID"), result)
        else:
            self.repo.append("نتائج المقاييس التخصصية", result)
        self.repo.update("طلبات المقاييس التخصصية", request_id, {
            "Status": "مكتمل",
            "Completed_At": result["Completed_At"],
        })
        return result
