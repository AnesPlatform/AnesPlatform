from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from typing import Any

from core.errors import ValidationError
from core.utils import fmt_date, fmt_datetime, new_id, safe_float
from database.base import Repository
from services.audit_service import AuditService
from services.patient_rules import PatientRules
from services.permission_service import can_manage_patient


class ProfessionalAssessmentService:
    def __init__(self, repo: Repository):
        self.repo = repo

    def tools(self) -> list[dict[str, Any]]:
        return [r for r in self.repo.rows("تعريف التقييمات المهنية") if str(r.get("Is_Active", "")).strip() in {"نعم", "TRUE", "True", "1"}]

    def questions(self, tool_id: str) -> list[dict[str, Any]]:
        rows = [r for r in self.repo.rows("أسئلة التقييمات المهنية") if str(r.get("Tool_ID")) == tool_id and str(r.get("Is_Active", "")).strip() in {"نعم", "TRUE", "True", "1"}]
        return sorted(rows, key=lambda r: int(float(r.get("Question_Order") or 999)))

    def start(self, patient_id: str, mentor_id: Any, tool_id: str, session_id: str = "", consent_verified: bool = False) -> str:
        patient = PatientRules(self.repo).require_journey_open(patient_id)
        user = mentor_id if hasattr(mentor_id, "is_admin") else None
        if user is not None:
            if not can_manage_patient(user, patient):
                from core.errors import PermissionDenied
                raise PermissionDenied("التقييم المهني متاح للمرشد الأساسي أو الآدمن")
            mentor_id = user.mentor_id or str(patient.get("Primary_Mentor_ID", ""))
        if not consent_verified:
            raise ValidationError("يلزم التحقق من موافقة المريض قبل التقييم المهني")
        assessment_id = new_id()
        self.repo.append("تطبيقات التقييم المهني", {
            "Assessment_ID": assessment_id,
            "Patient_ID": patient_id,
            "Session_ID": session_id,
            "Tool_ID": tool_id,
            "Assigned_Mentor_ID": mentor_id,
            "Assessment_Date": fmt_date(datetime.now()),
            "Assessment_Status": "قيد التنفيذ",
            "Consent_Verified": consent_verified,
            "Started_At": fmt_datetime(datetime.now()),
            "Completed_At": "",
            "Created_By": mentor_id,
            "Notes": "",
        })
        AuditService(self.repo).log("بدء تقييم مهني", "تقييم مهني", assessment_id, user=user,
                                    patient_id=patient_id, new_status="قيد التنفيذ", details={"الأداة": tool_id})
        return assessment_id

    def save_answer(self, assessment_id: str, question_id: str, number: float | int | None = None, text: str = "") -> None:
        existing = next((r for r in self.repo.rows("إجابات التقييم المهني") if str(r.get("Assessment_ID")) == assessment_id and str(r.get("Question_ID")) == question_id), None)
        payload = {
            "Assessment_ID": assessment_id,
            "Question_ID": question_id,
            "Answer_Number": "" if number is None else number,
            "Answer_Text": text,
            "Recorded_At": fmt_datetime(datetime.now()),
        }
        if existing:
            self.repo.update("إجابات التقييم المهني", existing.get("Answer_ID"), payload)
        else:
            payload["Answer_ID"] = new_id()
            self.repo.append("إجابات التقييم المهني", payload)

    def calculate(self, assessment_id: str) -> list[dict[str, Any]]:
        assessment = self.repo.get("تطبيقات التقييم المهني", assessment_id)
        if not assessment:
            raise ValidationError("التقييم غير موجود")
        tool_id = str(assessment.get("Tool_ID"))
        questions = self.questions(tool_id)
        answers = [r for r in self.repo.rows("إجابات التقييم المهني") if str(r.get("Assessment_ID")) == assessment_id]
        by_q = {str(a.get("Question_ID")): a for a in answers}
        required = [q for q in questions if str(q.get("Is_Required", "")).strip() in {"نعم", "TRUE", "True", "1"}]
        missing = [q.get("Question_ID") for q in required if str(q.get("Question_ID")) not in by_q]
        if missing:
            raise ValidationError(f"التقييم غير مكتمل؛ البنود الناقصة: {len(missing)}")
        results: list[dict[str, Any]] = []
        has_direction = any(str(q.get("Scoring_Direction", "")).strip() for q in questions)
        if tool_id == "FACIT-SP12":
            nums = {}
            for q in questions:
                qid = str(q.get("Question_ID")); val = safe_float(by_q.get(qid, {}).get("Answer_Number"))
                if val is None: continue
                # Current source notes identify reverse items in text; historical rule specifically says items 4 and 8.
                order = int(float(q.get("Question_Order") or 0))
                direction = str(q.get("Scoring_Direction", "")).strip()
                # اتجاه التصحيح من الشيت أولًا؛ القاعدة التاريخية (4 و8) فقط إن غاب الاتجاه كليًا
                rev = ("عكس" in direction or "reverse" in direction.lower()) if has_direction else order in {4, 8}
                nums[qid] = 4 - val if rev else val
            total = round(sum(nums.values()), 2)
            results.append(self._result_row(assessment, "الكلي", total, total, total / max(1, len(nums)), "الأعلى يشير إلى رفاه روحي أكبر"))
        else:
            domains: dict[str, list[float]] = defaultdict(list)
            for q in questions:
                val = safe_float(by_q.get(str(q.get("Question_ID")), {}).get("Answer_Number"))
                if val is not None:
                    domains[str(q.get("Domain") or "عام")].append(val)
            if domains:
                for domain, vals in domains.items():
                    raw = sum(vals); mean = raw / len(vals)
                    results.append(self._result_row(assessment, domain, raw, raw, mean, "تفسير مهني سياقي"))
            else:
                results.append(self._result_row(assessment, "مقابلة مهنية", "", "", "", "تحفظ الإجابات منفردة؛ لا مجموع كلي"))
        for result in results:
            self.repo.append("نتائج التقييم المهني", result)
        self.repo.update("تطبيقات التقييم المهني", assessment_id, {
            "Assessment_Status": "مكتمل",
            "Completed_At": fmt_datetime(datetime.now()),
        })
        return results

    def _result_row(self, assessment: dict[str, Any], domain: str, raw: Any, adjusted: Any, mean: Any, interpretation: str) -> dict[str, Any]:
        return {
            "Result_ID": new_id(),
            "Assessment_ID": assessment.get("Assessment_ID", ""),
            "Patient_ID": assessment.get("Patient_ID", ""),
            "Tool_ID": assessment.get("Tool_ID", ""),
            "Domain": domain,
            "Raw_Score": raw,
            "Adjusted_Score": adjusted,
            "Mean_Score": mean,
            "Interpretation": interpretation,
            "Scoring_Status": "محسوب",
            "Calculated_At": fmt_datetime(datetime.now()),
            "Reviewed_By": "",
            "Review_Notes": "",
        }
